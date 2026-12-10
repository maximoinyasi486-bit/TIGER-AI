"""PostgreSQL backup/restore primitives for S3-compatible durable storage.

These functions are opt-in operational commands. They never provision infrastructure.
The restore path requires an explicit destructive-operation acknowledgement.
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote

from sqlalchemy.engine import make_url


class BackupIntegrityError(RuntimeError):
    pass


class RestoreNotAuthorizedError(RuntimeError):
    pass


def postgres_client_environment(database_url: str, base_env: dict[str, str] | None = None) -> tuple[dict[str, str], str]:
    """Return libpq environment and database name without exposing password in argv."""
    url = make_url(database_url)
    if url.get_backend_name() != "postgresql":
        raise ValueError("backup/restore requires a PostgreSQL database URL")
    if not url.database:
        raise ValueError("PostgreSQL database name is required")
    env = dict(os.environ if base_env is None else base_env)
    if url.host:
        env["PGHOST"] = url.host
    if url.port:
        env["PGPORT"] = str(url.port)
    if url.username:
        env["PGUSER"] = unquote(url.username)
    if url.password:
        env["PGPASSWORD"] = unquote(url.password)
    query = dict(url.query)
    if "sslmode" in query:
        env["PGSSLMODE"] = str(query["sslmode"])
    return env, url.database


def create_postgres_backup(
    *, database_url: str, s3_client, bucket: str, tenant_id: str,
    timestamp: datetime | None = None, runner=subprocess.run,
) -> dict[str, str | int]:
    """Create a custom-format pg_dump, hash it and upload with server-side encryption."""
    if not bucket or not tenant_id or "/" in tenant_id or ".." in tenant_id:
        raise ValueError("valid bucket and tenant_id are required")
    env, database = postgres_client_environment(database_url)
    stamp = (timestamp or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    with tempfile.TemporaryDirectory(prefix="tiger-cloud-backup-") as directory:
        dump_path = Path(directory) / "database.dump"
        runner(
            ["pg_dump", "--format=custom", "--no-owner", "--file", str(dump_path), database],
            check=True, env=env, capture_output=True, text=True,
        )
        if not dump_path.is_file() or dump_path.stat().st_size == 0:
            raise BackupIntegrityError("pg_dump did not produce a non-empty backup")
        digest = hashlib.sha256(dump_path.read_bytes()).hexdigest()
        key = f"database-backups/{tenant_id}/{stamp}-{digest}.dump"
        s3_client.upload_file(
            str(dump_path), bucket, key,
            ExtraArgs={
                "ServerSideEncryption": "AES256",
                "Metadata": {"sha256": digest, "tenant-id": tenant_id},
            },
        )
        head = s3_client.head_object(Bucket=bucket, Key=key)
        metadata = head.get("Metadata", {})
        if metadata.get("sha256") != digest:
            raise BackupIntegrityError("uploaded backup checksum metadata does not match")
        if metadata.get("tenant-id") != tenant_id:
            raise BackupIntegrityError("uploaded backup tenant metadata does not match")
        if head.get("ServerSideEncryption") != "AES256":
            raise BackupIntegrityError("backup object is not confirmed as encrypted with S3 AES256")
        return {"bucket": bucket, "key": key, "sha256": digest, "size_bytes": dump_path.stat().st_size}


def restore_postgres_backup(
    *, database_url: str, s3_client, bucket: str, key: str,
    expected_sha256: str, expected_tenant_id: str | None = None,
    confirm_destructive_restore: bool = False, runner=subprocess.run,
) -> None:
    """Restore a verified backup; caller must explicitly authorize target replacement."""
    if not confirm_destructive_restore:
        raise RestoreNotAuthorizedError("set confirm_destructive_restore=True after verifying the target database")
    if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise ValueError("expected_sha256 must be a lowercase SHA-256 hex digest")
    if not key.startswith("database-backups/"):
        raise ValueError("restore key must be inside the database-backups namespace")
    env, database = postgres_client_environment(database_url)
    with tempfile.TemporaryDirectory(prefix="tiger-cloud-restore-") as directory:
        dump_path = Path(directory) / "database.dump"
        head = s3_client.head_object(Bucket=bucket, Key=key)
        metadata = head.get("Metadata", {})
        if metadata.get("sha256") != expected_sha256:
            raise BackupIntegrityError("backup metadata checksum does not match expected checksum")
        if expected_tenant_id is not None and metadata.get("tenant-id") != expected_tenant_id:
            raise BackupIntegrityError("backup metadata tenant does not match requested tenant")
        s3_client.download_file(bucket, key, str(dump_path))
        actual = hashlib.sha256(dump_path.read_bytes()).hexdigest()
        if actual != expected_sha256:
            raise BackupIntegrityError("downloaded backup checksum verification failed")
        runner(
            ["pg_restore", "--exit-on-error", "--clean", "--if-exists", "--no-owner",
             "--dbname", database, str(dump_path)],
            check=True, env=env, capture_output=True, text=True,
        )



def prune_postgres_backups(
    *, s3_client, bucket: str, tenant_id: str, retention_days: int,
    now: datetime | None = None, confirm_delete: bool = False,
) -> list[str]:
    """List expired tenant backups; deletion is dry-run unless explicitly confirmed.

    Scheduling and alerting belong to the caller (for example, a protected cron job).
    This function never scans another tenant's prefix.
    """
    if not bucket or not tenant_id or "/" in tenant_id or ".." in tenant_id:
        raise ValueError("valid bucket and tenant_id are required")
    if not isinstance(retention_days, int) or isinstance(retention_days, bool) or retention_days < 1:
        raise ValueError("retention_days must be a positive integer")
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    cutoff = current.timestamp() - retention_days * 86400
    prefix = f"database-backups/{tenant_id}/"
    expired: list[str] = []
    token = None
    while True:
        args = {"Bucket": bucket, "Prefix": prefix}
        if token:
            args["ContinuationToken"] = token
        page = s3_client.list_objects_v2(**args)
        for item in page.get("Contents", []):
            key, modified = item.get("Key", ""), item.get("LastModified")
            if key.startswith(prefix) and isinstance(modified, datetime) and modified.timestamp() < cutoff:
                expired.append(key)
        if not page.get("IsTruncated"):
            break
        token = page.get("NextContinuationToken")
        if not token:
            raise BackupIntegrityError("object-store pagination omitted continuation token")
    expired.sort()
    if confirm_delete:
        for key in expired:
            s3_client.delete_object(Bucket=bucket, Key=key)
    return expired
