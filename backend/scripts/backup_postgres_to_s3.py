#!/usr/bin/env python3
"""Create verified PostgreSQL custom-format dumps and upload them to off-site S3."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit
from uuid import uuid4


def database_arguments(database_url: str) -> tuple[list[str], dict[str, str]]:
    parsed = urlsplit(database_url)
    if parsed.scheme not in {"postgres", "postgresql"} or not parsed.hostname or not parsed.path.strip("/"):
        raise ValueError("A valid PostgreSQL URL is required")
    query = parse_qs(parsed.query)
    args = [
        "pg_dump", "--format=custom", "--no-owner", "--no-privileges",
        "--host", parsed.hostname,
        "--port", str(parsed.port or 5432),
        "--username", unquote(parsed.username or ""),
        "--dbname", unquote(parsed.path.lstrip("/")),
    ]
    environment = os.environ.copy()
    environment["PGPASSWORD"] = unquote(parsed.password or "")
    if query.get("sslmode"):
        environment["PGSSLMODE"] = query["sslmode"][0]
    return args, environment


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ValueError(f"Missing required environment variable: {name}")
    return value


def _s3_client():
    import boto3
    from botocore.config import Config

    endpoint = os.getenv("TIGER_CLOUD_BACKUP_ENDPOINT_URL", "").strip() or None
    region = os.getenv("TIGER_CLOUD_BACKUP_REGION", "us-east-1").strip()
    access = os.getenv("TIGER_CLOUD_BACKUP_ACCESS_KEY_ID", "").strip() or None
    secret = os.getenv("TIGER_CLOUD_BACKUP_SECRET_ACCESS_KEY", "").strip() or None
    return boto3.client(
        "s3", endpoint_url=endpoint, region_name=region,
        aws_access_key_id=access, aws_secret_access_key=secret,
        config=Config(
            connect_timeout=5, read_timeout=60,
            retries={"max_attempts": 3, "mode": "standard"},
        ),
    )


def backup_one(name: str, database_url: str, client, bucket: str, prefix: str, retention: int) -> dict:
    arguments, environment = database_arguments(database_url)
    backup_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8]
    object_key = f"{prefix.rstrip('/')}/{name}/{backup_id}.dump"
    manifest_key = object_key + ".manifest.json"
    with tempfile.TemporaryDirectory(prefix="tiger-pg-backup-") as directory:
        dump_path = Path(directory) / f"{name}.dump"
        command = arguments + ["--file", str(dump_path)]
        subprocess.run(
            command, env=environment, check=True,
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            timeout=int(os.getenv("TIGER_CLOUD_BACKUP_TIMEOUT_SECONDS", "3600")),
        )
        if not dump_path.is_file() or dump_path.stat().st_size == 0:
            raise RuntimeError(f"pg_dump produced an empty {name} archive")
        # A successful archive listing catches corrupt/truncated custom-format dumps.
        subprocess.run(
            ["pg_restore", "--list", str(dump_path)], check=True,
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=120,
        )
        digest = sha256_file(dump_path)
        size = dump_path.stat().st_size
        extra = {"Metadata": {"sha256": digest, "database": name, "backup-id": backup_id}}
        sse = os.getenv("TIGER_CLOUD_BACKUP_SSE", "AES256").strip()
        if sse:
            extra["ServerSideEncryption"] = sse
        client.upload_file(str(dump_path), bucket, object_key, ExtraArgs=extra)
        head = client.head_object(Bucket=bucket, Key=object_key)
        if int(head.get("ContentLength", -1)) != size:
            raise RuntimeError(f"Off-site object size verification failed for {name}")
        if head.get("Metadata", {}).get("sha256") != digest:
            raise RuntimeError(f"Off-site object checksum metadata mismatch for {name}")
        # Read the uploaded bytes back and hash them; HEAD alone is not a restore proof.
        remote = client.get_object(Bucket=bucket, Key=object_key)["Body"]
        remote_digest = hashlib.sha256()
        remote_size = 0
        try:
            for chunk in iter(lambda: remote.read(1024 * 1024), b""):
                remote_digest.update(chunk)
                remote_size += len(chunk)
        finally:
            remote.close()
        if remote_size != size or remote_digest.hexdigest() != digest:
            raise RuntimeError(f"Off-site download verification failed for {name}")
        manifest = {
            "database": name,
            "backup_id": backup_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "object_key": object_key,
            "bytes": size,
            "sha256": digest,
            "format": "pg_dump custom",
            "archive_validation": "pg_restore --list passed",
            "upload_validation": "downloaded and SHA-256 verified",
            "server_side_encryption": sse or "bucket-default",
        }
        client.put_object(
            Bucket=bucket, Key=manifest_key,
            Body=json.dumps(manifest, sort_keys=True, indent=2).encode("utf-8"),
            ContentType="application/json",
        )
    # Retain N newest dumps per database, removing their manifests together.
    paginator = client.get_paginator("list_objects_v2")
    objects = []
    for page in paginator.paginate(Bucket=bucket, Prefix=f"{prefix.rstrip('/')}/{name}/"):
        objects.extend(item for item in page.get("Contents", []) if item["Key"].endswith(".dump"))
    objects.sort(key=lambda item: item["LastModified"], reverse=True)
    for item in objects[retention:]:
        old_key = item["Key"]
        client.delete_objects(
            Bucket=bucket,
            Delete={"Objects": [{"Key": old_key}, {"Key": old_key + ".manifest.json"}], "Quiet": True},
        )
    return manifest


def main() -> int:
    try:
        bucket = _required("TIGER_CLOUD_BACKUP_BUCKET")
        task_url = _required("TIGER_AI_POSTGRES_URL")
        cloud_url = _required("TIGER_CLOUD_POSTGRES_URL")
        prefix = os.getenv("TIGER_CLOUD_BACKUP_PREFIX", "tiger-cloud/postgres").strip("/")
        retention = int(os.getenv("TIGER_CLOUD_BACKUP_RETENTION", "14"))
        if not 1 <= retention <= 365:
            raise ValueError("TIGER_CLOUD_BACKUP_RETENTION must be between 1 and 365")
        if task_url == cloud_url:
            raise ValueError("Task and cloud control databases must have separate PostgreSQL URLs")
        client = _s3_client()
        client.head_bucket(Bucket=bucket)
        results = [
            backup_one("tiger_ai", task_url, client, bucket, prefix, retention),
            backup_one("tiger_cloud", cloud_url, client, bucket, prefix, retention),
        ]
        print(json.dumps({"status": "verified", "bucket": bucket, "results": results}, indent=2))
        return 0
    except subprocess.TimeoutExpired:
        print("PostgreSQL backup timed out; no success was reported.", file=sys.stderr)
        return 1
    except Exception as error:
        # Provider/driver messages can contain endpoints or SQL fragments; avoid dumping them.
        print(f"PostgreSQL off-site backup failed ({type(error).__name__}).", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
