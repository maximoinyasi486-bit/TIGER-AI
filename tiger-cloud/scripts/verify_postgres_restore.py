#!/usr/bin/env python3
"""Restore a PostgreSQL backup into a disposable database and verify its schema."""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

from alembic.config import Config
from alembic.script import ScriptDirectory

from postgres_client_env import postgres_client_environment

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REQUIRED_TABLES = {
    "cloud_services", "cloud_deployments", "cloud_audit_events", "alembic_version", "cloud_users",
    "cloud_workspaces", "cloud_tasks", "cloud_task_events", "cloud_checkpoints",
    "cloud_approvals", "cloud_models", "cloud_model_hosts", "cloud_model_reservations",
    "cloud_storage_usage", "cloud_deployment_jobs", "cloud_deployment_attestations",
}


def expected_schema_revision() -> str:
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))
    heads = ScriptDirectory.from_config(config).get_heads()
    if len(heads) != 1:
        raise RuntimeError(f"expected one Alembic head, found {heads}")
    return heads[0]


def verify_restore(backup_path: Path) -> None:
    os.umask(0o077)
    if not backup_path.is_file():
        raise FileNotFoundError(f"backup file not found: {backup_path}")
    env = postgres_client_environment()
    database_name = f"tiger_cloud_restore_verify_{uuid4().hex[:16]}"
    maintenance_env = env.copy()
    maintenance_env["PGDATABASE"] = "postgres"
    created = False
    try:
        subprocess.run(
            ["createdb", "--maintenance-db=postgres", "--owner", env["PGUSER"], database_name],
            env=maintenance_env,
            check=True,
        )
        created = True
        restore_env = env.copy()
        restore_env["PGDATABASE"] = database_name
        restore_sql = backup_path.with_name(f".{backup_path.name}.{database_name}.restore.sql")
        try:
            subprocess.run(
                ["pg_restore", "--no-owner", "--no-acl", "--file", str(restore_sql), str(backup_path)],
                env=restore_env,
                check=True,
            )
            # Newer PostgreSQL clients emit a session setting unsupported by older
            # servers. It has no bearing on dump contents or restore correctness.
            sql_text = restore_sql.read_text(encoding="utf-8")
            sql_text = re.sub(
                r"(?im)^\s*SET\s+transaction_timeout\s*=\s*0\s*;\s*$\n?",
                "",
                sql_text,
            )
            restore_sql.write_text(sql_text, encoding="utf-8")
            subprocess.run(
                ["psql", "--no-psqlrc", "--set=ON_ERROR_STOP=1", "--dbname", database_name,
                 "--file", str(restore_sql)],
                env=restore_env,
                check=True,
            )
        finally:
            restore_sql.unlink(missing_ok=True)
        revision = subprocess.run(
            ["psql", "--no-psqlrc", "--tuples-only", "--no-align", "--dbname", database_name,
             "-c", "SELECT version_num FROM alembic_version"],
            env=restore_env,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        expected_revision = expected_schema_revision()
        if revision != expected_revision:
            raise RuntimeError(f"restored schema revision {revision!r}; expected {expected_revision!r}")
        tables_output = subprocess.run(
            ["psql", "--no-psqlrc", "--tuples-only", "--no-align", "--dbname", database_name,
             "-c", "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"],
            env=restore_env,
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        restored_tables = {line.strip() for line in tables_output.splitlines() if line.strip()}
        missing = REQUIRED_TABLES - restored_tables
        if missing:
            raise RuntimeError(f"restored database is missing required tables: {sorted(missing)}")
    finally:
        if created:
            subprocess.run(
                ["dropdb", "--if-exists", "--maintenance-db=postgres", database_name],
                env=maintenance_env,
                check=True,
            )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backup", type=Path)
    args = parser.parse_args()
    try:
        verify_restore(args.backup)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"restore verification failed: {exc}", file=sys.stderr)
        return 1
    print("PostgreSQL backup restored successfully; schema revision and required tables verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
