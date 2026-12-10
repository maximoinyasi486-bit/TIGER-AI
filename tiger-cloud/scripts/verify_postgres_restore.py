#!/usr/bin/env python3
"""Restore a PostgreSQL backup into a disposable database and verify its schema."""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

from postgres_client_env import postgres_client_environment

EXPECTED_REVISION = "0003_tenant_row_level_security"
REQUIRED_TABLES = {"cloud_services", "cloud_deployments", "cloud_audit_events", "alembic_version"}


def verify_restore(backup_path: Path) -> None:
    if not backup_path.is_file():
        raise FileNotFoundError(f"backup file not found: {backup_path}")
    env = postgres_client_environment()
    database_name = f"tiger_cloud_restore_verify_{uuid4().hex[:16]}"
    maintenance_env = env.copy()
    maintenance_env["PGDATABASE"] = "postgres"
    created = False
    try:
        subprocess.run(
            ["createdb", "--maintenance-db=postgres", database_name],
            env=maintenance_env,
            check=True,
        )
        created = True
        restore_env = env.copy()
        restore_env["PGDATABASE"] = database_name
        subprocess.run(
            ["pg_restore", "--exit-on-error", "--no-owner", "--no-acl", "--dbname", database_name, str(backup_path)],
            env=restore_env,
            check=True,
        )
        revision = subprocess.run(
            ["psql", "--no-psqlrc", "--tuples-only", "--no-align", "--dbname", database_name,
             "-c", "SELECT version_num FROM alembic_version"],
            env=restore_env,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        if revision != EXPECTED_REVISION:
            raise RuntimeError(f"restored schema revision {revision!r}; expected {EXPECTED_REVISION!r}")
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
