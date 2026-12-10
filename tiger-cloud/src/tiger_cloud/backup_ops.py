"""Operator CLI for scheduled TIGER CLOUD PostgreSQL backups and retention.

The hosting platform (for example a protected cron service) owns the schedule.
No infrastructure is provisioned by this module.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from tiger_cloud.backup import create_postgres_backup, prune_postgres_backups


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"required environment variable {name} is not configured")
    return value


def _s3_client():
    import boto3

    return boto3.client(
        "s3",
        endpoint_url=os.getenv("TIGER_CLOUD_OBJECT_ENDPOINT_URL") or None,
        region_name=os.getenv("TIGER_CLOUD_OBJECT_REGION") or None,
        aws_access_key_id=os.getenv("TIGER_CLOUD_OBJECT_ACCESS_KEY_ID") or None,
        aws_secret_access_key=os.getenv("TIGER_CLOUD_OBJECT_SECRET_ACCESS_KEY") or None,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="TIGER CLOUD PostgreSQL backup operations")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("backup", help="create and verify an encrypted S3-compatible PostgreSQL backup")
    prune = sub.add_parser("prune", help="list expired tenant backups; deletion requires explicit flag")
    prune.add_argument("--retention-days", type=int, default=int(os.getenv("TIGER_CLOUD_BACKUP_RETENTION_DAYS", "30")))
    prune.add_argument("--delete-expired", action="store_true", help="actually delete listed expired backups")
    args = parser.parse_args(argv)

    database_url = _required("TIGER_CLOUD_DATABASE_URL")
    bucket = _required("TIGER_CLOUD_BACKUP_BUCKET")
    tenant_id = _required("TIGER_CLOUD_BACKUP_TENANT_ID")
    client = _s3_client()

    if args.command == "backup":
        result = create_postgres_backup(
            database_url=database_url, s3_client=client, bucket=bucket, tenant_id=tenant_id,
        )
        print(json.dumps({"operation": "backup", **result}, sort_keys=True))
        return 0

    expired = prune_postgres_backups(
        s3_client=client, bucket=bucket, tenant_id=tenant_id,
        retention_days=args.retention_days, confirm_delete=args.delete_expired,
    )
    print(json.dumps({
        "operation": "prune",
        "tenant_id": tenant_id,
        "retention_days": args.retention_days,
        "delete_enabled": args.delete_expired,
        "expired_count": len(expired),
        "expired_keys": expired,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"tiger-cloud-backup: {exc}", file=sys.stderr)
        raise SystemExit(1)
