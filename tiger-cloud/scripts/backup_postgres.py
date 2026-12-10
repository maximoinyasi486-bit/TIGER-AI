#!/usr/bin/env python3
"""Create and verify an encrypted-transport PostgreSQL custom-format backup.

Database credentials are read from TIGER_CLOUD_DATABASE_URL and passed to
PostgreSQL client tools through environment variables, never command arguments.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from postgres_client_env import postgres_client_environment
from tiger_cloud.backup_storage import upload_backup_to_s3, prune_s3_backups


def create_backup(directory: Path, retention_days: int) -> Path:
    if retention_days < 1:
        raise ValueError("retention-days must be at least 1")
    os.umask(0o077)
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    directory.chmod(0o700)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    final_path = directory / f"tiger-cloud-{stamp}.dump"
    temporary_path = directory / f".{final_path.name}.{os.getpid()}.tmp"
    env = postgres_client_environment()
    try:
        subprocess.run(
            ["pg_dump", "--format=custom", "--no-owner", "--no-acl", "--file", str(temporary_path)],
            env=env,
            check=True,
        )
        subprocess.run(
            ["pg_restore", "--list", str(temporary_path)],
            env=env,
            stdout=subprocess.DEVNULL,
            check=True,
        )
        os.chmod(temporary_path, 0o600)
        os.replace(temporary_path, final_path)
        bucket = os.getenv("TIGER_CLOUD_BACKUP_S3_BUCKET")
        require_offsite = os.getenv("TIGER_CLOUD_BACKUP_REQUIRE_OFFSITE", "false").lower() == "true"
        if require_offsite and not bucket:
            raise RuntimeError("off-site backup is required but TIGER_CLOUD_BACKUP_S3_BUCKET is not configured")
        if bucket:
            remote_key = upload_backup_to_s3(final_path, bucket=bucket)
            prune_s3_backups(bucket=bucket, retention_days=retention_days)
            print(f"off-site backup verified: s3://{bucket}/{remote_key}", file=sys.stderr)
        cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
        for old_backup in directory.glob("tiger-cloud-*.dump"):
            if old_backup == final_path or not old_backup.is_file():
                continue
            modified = datetime.fromtimestamp(old_backup.stat().st_mtime, timezone.utc)
            if modified < cutoff:
                old_backup.unlink()
        return final_path
    finally:
        temporary_path.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path(os.getenv("TIGER_CLOUD_BACKUP_DIR", "./backups")))
    parser.add_argument("--retention-days", type=int, default=int(os.getenv("TIGER_CLOUD_BACKUP_RETENTION_DAYS", "7")))
    args = parser.parse_args()
    try:
        backup_path = create_backup(args.directory, args.retention_days)
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"backup failed: {exc}", file=sys.stderr)
        return 1
    print(backup_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
