"""Operator CLI for TIGER CLOUD database backup, restore drills and retention."""
from __future__ import annotations

import argparse
import json
import os
import sys

import boto3
import psycopg
from botocore.config import Config
from sqlalchemy.engine import make_url

from tiger_cloud.backup import (
    create_postgres_backup,
    prune_postgres_backups,
    restore_postgres_backup,
)


def _s3_client():
    return boto3.client(
        "s3",
        endpoint_url=os.getenv("TIGER_CLOUD_OBJECT_ENDPOINT_URL") or None,
        region_name=os.getenv("TIGER_CLOUD_OBJECT_REGION") or None,
        aws_access_key_id=os.getenv("TIGER_CLOUD_BACKUP_ACCESS_KEY_ID") or os.getenv("TIGER_CLOUD_OBJECT_ACCESS_KEY_ID") or None,
        aws_secret_access_key=os.getenv("TIGER_CLOUD_BACKUP_SECRET_ACCESS_KEY") or os.getenv("TIGER_CLOUD_OBJECT_SECRET_ACCESS_KEY") or None,
        config=Config(s3={"addressing_style": os.getenv("TIGER_CLOUD_OBJECT_ADDRESSING_STYLE", "auto")}),
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tiger-cloud-maintenance")
    commands = parser.add_subparsers(dest="command", required=True)
    backup = commands.add_parser("backup", help="Create a tenant PostgreSQL backup")
    backup.add_argument("--tenant-id", required=True)
    backup.add_argument("--bucket", default=os.getenv("TIGER_CLOUD_BACKUP_BUCKET") or os.getenv("TIGER_CLOUD_OBJECT_BUCKET"))
    restore = commands.add_parser("restore-drill", help="Restore a backup into a dedicated test database")
    restore.add_argument("--tenant-id", required=True)
    restore.add_argument("--key", required=True)
    restore.add_argument("--sha256", required=True)
    restore.add_argument("--bucket", default=os.getenv("TIGER_CLOUD_BACKUP_BUCKET") or os.getenv("TIGER_CLOUD_OBJECT_BUCKET"))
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
    if args.command == "restore-drill":
        if not args.key.startswith(f"database-backups/{args.tenant_id}/"):
            raise ValueError("backup key does not belong to the requested tenant")
        target_url = os.getenv("TIGER_CLOUD_RESTORE_TEST_DATABASE_URL", "")
        if not target_url:
            raise RuntimeError("TIGER_CLOUD_RESTORE_TEST_DATABASE_URL is required")
        target = make_url(target_url)
        if not target.database or not target.database.endswith("_restore_test"):
            raise ValueError("restore target database name must end with _restore_test")
        restore_postgres_backup(
            database_url=target_url, s3_client=client, bucket=args.bucket,
            key=args.key, expected_sha256=args.sha256,
            expected_tenant_id=args.tenant_id,
            confirm_destructive_restore=True,
        )
        psycopg_url = target.set(drivername="postgresql").render_as_string(hide_password=False)
        with psycopg.connect(psycopg_url) as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT count(*) FROM information_schema.tables "
                    "WHERE table_schema NOT IN ('pg_catalog', 'information_schema')"
                )
                table_count = cursor.fetchone()[0]
        if table_count < 1:
            raise RuntimeError("restore completed but no user tables were found")
        print(json.dumps({
            "tenant_id": args.tenant_id, "key": args.key,
            "restored_database": target.database, "user_table_count": table_count,
            "checksum": args.sha256, "status": "restore-drill-passed",
        }, sort_keys=True))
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
