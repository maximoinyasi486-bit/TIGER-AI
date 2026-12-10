#!/usr/bin/env python3
"""Restore one off-site PostgreSQL archive into an empty disposable database."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from backend.scripts.backup_postgres_to_s3 import _s3_client, database_arguments


def _restore_arguments(database_url: str, dump_path: Path) -> tuple[list[str], dict[str, str]]:
    dump_args, environment = database_arguments(database_url)
    args = [
        "pg_restore", "--exit-on-error", "--no-owner", "--no-privileges",
        "--host", dump_args[dump_args.index("--host") + 1],
        "--port", dump_args[dump_args.index("--port") + 1],
        "--username", dump_args[dump_args.index("--username") + 1],
        "--dbname", dump_args[dump_args.index("--dbname") + 1],
        str(dump_path),
    ]
    return args, environment


def _assert_empty_target(database_url: str) -> None:
    import psycopg

    args, environment = database_arguments(database_url)
    parsed = urlsplit(database_url)
    with psycopg.connect(
        database_url.replace("postgresql+psycopg://", "postgresql://", 1),
        connect_timeout=5,
    ) as connection:
        count = connection.execute(
            "SELECT count(*) FROM information_schema.tables "
            "WHERE table_schema NOT IN ('pg_catalog','information_schema') "
            "AND table_type='BASE TABLE'"
        ).fetchone()[0]
    if count:
        raise RuntimeError("Restore target is not empty; use a new disposable database")


def _expected_tables(database: str) -> set[str]:
    return {"users", "workspaces", "tasks"} if database == "tiger_ai" else {"gpu_workers", "model_deployments"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", choices=("tiger_ai", "tiger_cloud"), required=True)
    parser.add_argument("--object-key", help="Exact .dump object key; defaults to newest available")
    args = parser.parse_args()
    try:
        bucket = os.environ["TIGER_CLOUD_BACKUP_BUCKET"].strip()
        prefix = os.getenv("TIGER_CLOUD_BACKUP_PREFIX", "tiger-cloud/postgres").strip("/")
        target_name = "TIGER_AI_RESTORE_TEST_URL" if args.database == "tiger_ai" else "TIGER_CLOUD_RESTORE_TEST_URL"
        target_url = os.environ[target_name].strip()
        if not target_url.startswith(("postgres://", "postgresql://", "postgresql+psycopg://")):
            raise ValueError("Restore target must be a PostgreSQL URL")
        client = _s3_client()
        if args.object_key:
            object_key = args.object_key
        else:
            response = client.list_objects_v2(
                Bucket=bucket, Prefix=f"{prefix}/{args.database}/"
            )
            dumps = [item for item in response.get("Contents", []) if item["Key"].endswith(".dump")]
            if not dumps:
                raise FileNotFoundError("No off-site backup archive found")
            object_key = max(dumps, key=lambda item: item["LastModified"])["Key"]
        manifest_key = object_key + ".manifest.json"
        manifest = json.loads(client.get_object(Bucket=bucket, Key=manifest_key)["Body"].read())
        if manifest.get("database") != args.database or manifest.get("object_key") != object_key:
            raise ValueError("Backup manifest does not match the requested database/object")
        _assert_empty_target(target_url)
        with tempfile.TemporaryDirectory(prefix="tiger-pg-restore-drill-") as directory:
            dump_path = Path(directory) / "restore.dump"
            client.download_file(bucket, object_key, str(dump_path))
            digest = hashlib.sha256(dump_path.read_bytes()).hexdigest()
            if digest != manifest.get("sha256") or dump_path.stat().st_size != manifest.get("bytes"):
                raise ValueError("Downloaded backup checksum or size does not match its manifest")
            subprocess.run(["pg_restore", "--list", str(dump_path)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=120)
            restore_args, environment = _restore_arguments(target_url, dump_path)
            subprocess.run(restore_args, env=environment, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=3600)
        import psycopg
        normalized = target_url.replace("postgresql+psycopg://", "postgresql://", 1)
        with psycopg.connect(normalized, connect_timeout=5) as connection:
            rows = connection.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema=current_schema() AND table_type='BASE TABLE'"
            ).fetchall()
        restored_tables = {row[0] for row in rows}
        missing = _expected_tables(args.database) - restored_tables
        if missing:
            raise RuntimeError("Restore completed but required application tables are missing")
        print(json.dumps({
            "status": "restore_verified",
            "database": args.database,
            "object_key": object_key,
            "sha256": digest,
            "restored_table_count": len(restored_tables),
            "required_tables_present": True,
        }, indent=2))
        return 0
    except subprocess.TimeoutExpired:
        print("PostgreSQL restore drill timed out.", file=sys.stderr)
        return 1
    except Exception as error:
        print(f"PostgreSQL restore drill failed ({type(error).__name__}).", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
