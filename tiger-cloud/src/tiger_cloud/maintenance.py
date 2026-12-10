"""Operator CLI for scheduled TIGER CLOUD database backup and retention jobs."""
from __future__ import annotations

import argparse
import json
import os
import sys

import boto3

from tiger_cloud.backup import create_postgres_backup, prune_postgres_backups


def _s3_client():
    return boto3.client(
        "s3",
        endpoint_url=os.getenv("TIGER_CLOUD_OBJECT_ENDPOINT_URL"),
        region_name=os.getenv("TIGER_CLOUD_OBJECT_REGION"),
        aws_access_key_id=os.getenv("TIGER_CLOUD_OBJECT_ACCESS_KEY_ID"),
        aws_secret_access_key=os.getenv("TIGER_CLOUD_OBJECT_SECRET_ACCESS_KEY"),
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tiger-cloud-maintenance")
    commands = parser.add_subparsers(dest="command", required=True)
    backup = commands.add_parser("backup", help="Create a tenant PostgreSQL backup")
    backup.add_argument("--tenant-id", required=True)
    backup.add_argument("--bucket", default=os.getenv("TIGER_CLOUD_BACKUP_BUCKET") or os.getenv("TIGER_CLOUD_OBJECT_BUCKET"))
    prune = commands.add_parser("prune-backups", help="List expired backups; deletion is dry-run by default")
    prune.add_argument("--tenant-id", required=True)
    prune.add_argument("--bucket", default=os.getenv("TIGER_CLOUD_BACKUP_BUCKET") or os.getenv("TIGER_CLOUD_OBJECT_BUCKET"))
    prune.add_argument("--retention-days", required=True, type=int)
    prune.add_argument("--confirm-delete", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.bucket:
        print("TIGER_CLOUD_BACKUP_BUCKET or TIGER_CLOUD_OBJECT_BUCKET is required", file=sys.stderr)
        return 2
    client = _s3_client()
    if args.command == "backup":
        database_url = os.getenv("TIGER_CLOUD_DATABASE_URL", "")
        if not database_url:
            print("TIGER_CLOUD_DATABASE_URL is required", file=sys.stderr)
            return 2
        result = create_postgres_backup(
            database_url=database_url, s3_client=client,
            bucket=args.bucket, tenant_id=args.tenant_id,
        )
        print(json.dumps(result, sort_keys=True))
        return 0
    expired = prune_postgres_backups(
        s3_client=client, bucket=args.bucket, tenant_id=args.tenant_id,
        retention_days=args.retention_days, confirm_delete=args.confirm_delete,
    )
    print(json.dumps({
        "tenant_id": args.tenant_id,
        "expired": expired,
        "deleted": bool(args.confirm_delete),
        "count": len(expired),
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
