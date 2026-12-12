#!/usr/bin/env python3
"""One-way, verified SQLite-to-PostgreSQL data migration.

This migrates table structures and rows. It does NOT switch the application runtime
to PostgreSQL; that requires a separate PostgreSQL TaskStore implementation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import MetaData, create_engine, func, inspect, select
from sqlalchemy.engine import make_url


def sqlite_integrity(path: Path) -> None:
    if not path.is_file():
        raise FileNotFoundError(f"SQLite source does not exist: {path}")
    with sqlite3.connect(path) as connection:
        result = connection.execute("PRAGMA integrity_check").fetchone()
    if not result or result[0] != "ok":
        raise RuntimeError(f"SQLite integrity_check failed for {path}: {result}")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()



def preflight(source: Path, target_url: str, label: str) -> dict:
    """Validate one source and destination without creating or changing tables."""
    sqlite_integrity(source)
    parsed = make_url(target_url)
    if parsed.get_backend_name() != "postgresql":
        raise ValueError(f"{label} target must use a PostgreSQL SQLAlchemy URL")
    source_engine = create_engine(f"sqlite:///{source.resolve().as_posix()}")
    target_engine = create_engine(target_url, pool_pre_ping=True)
    try:
        source_meta = MetaData()
        source_meta.reflect(bind=source_engine)
        if not source_meta.tables:
            raise RuntimeError(f"No tables found in {label} SQLite database")
        with target_engine.connect() as connection:
            connection.exec_driver_sql("SELECT 1")
            existing = set(inspect(connection).get_table_names())
        collisions = existing.intersection(source_meta.tables)
        if collisions:
            raise RuntimeError(
                f"{label} PostgreSQL target is not empty for source tables: "
                + ", ".join(sorted(collisions))
            )
        row_counts = {}
        with source_engine.connect() as connection:
            for table in source_meta.sorted_tables:
                row_counts[table.name] = connection.execute(
                    select(func.count()).select_from(table)
                ).scalar_one()
        return {
            "database": label,
            "source": str(source),
            "source_sha256": sha256(source),
            "tables": row_counts,
            "total_rows": sum(row_counts.values()),
            "target_connectivity": "ok",
            "status": "preflight_ok",
        }
    finally:
        source_engine.dispose()
        target_engine.dispose()

def migrate(source: Path, target_url: str, label: str) -> dict:
    sqlite_integrity(source)
    source_engine = create_engine(f"sqlite:///{source.resolve().as_posix()}")
    target_engine = create_engine(target_url, pool_pre_ping=True)
    try:
        source_meta = MetaData()
        source_meta.reflect(bind=source_engine)
        if not source_meta.tables:
            raise RuntimeError(f"No tables found in {label} SQLite database")

        target_inspector = inspect(target_engine)
        existing = set(target_inspector.get_table_names())
        collisions = existing.intersection(source_meta.tables)
        if collisions:
            raise RuntimeError(
                f"Refusing to overwrite existing PostgreSQL tables in {label}: "
                + ", ".join(sorted(collisions))
            )

        # Create all reflected tables and constraints before copying rows so
        # foreign-key dependencies are valid. SQLAlchemy maps SQLite integer
        # primary keys and common column types to PostgreSQL equivalents.
        target_meta = MetaData()
        for table in source_meta.sorted_tables:
            table.to_metadata(target_meta)
        target_meta.create_all(target_engine)

        counts = {}
        with source_engine.connect() as src, target_engine.begin() as dst:
            for table in source_meta.sorted_tables:
                rows = src.execute(select(table)).mappings()
                batch = []
                count = 0
                for row in rows:
                    batch.append(dict(row))
                    if len(batch) >= 500:
                        dst.execute(target_meta.tables[table.name].insert(), batch)
                        count += len(batch)
                        batch.clear()
                if batch:
                    dst.execute(target_meta.tables[table.name].insert(), batch)
                    count += len(batch)
                counts[table.name] = count

        # Independent destination count verification.
        verified = {}
        with target_engine.connect() as dst:
            for table_name, expected in counts.items():
                table = target_meta.tables[table_name]
                actual = dst.execute(select(func.count()).select_from(table)).scalar_one()
                if actual != expected:
                    raise RuntimeError(
                        f"Row count mismatch for {label}.{table_name}: "
                        f"expected {expected}, got {actual}"
                    )
                verified[table_name] = actual

        return {
            "database": label,
            "source": str(source),
            "source_sha256": sha256(source),
            "tables": verified,
            "total_rows": sum(verified.values()),
            "status": "verified",
        }
    finally:
        source_engine.dispose()
        target_engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true",
                        help="validate both sources and PostgreSQL targets without writing")
    args = parser.parse_args()
    task_path = Path(os.getenv("TIGER_AI_DATABASE_PATH", "data/tiger_ai.sqlite3"))
    cloud_path = Path(os.getenv("TIGER_CLOUD_CONTROL_DB", str(
        task_path.with_name("tiger_cloud_control.sqlite3")
    )))
    task_url = os.getenv("TIGER_AI_POSTGRES_URL", "").strip()
    cloud_url = os.getenv("TIGER_CLOUD_POSTGRES_URL", "").strip()
    if not task_url or not cloud_url:
        print("Set TIGER_AI_POSTGRES_URL and TIGER_CLOUD_POSTGRES_URL. No data was changed.", file=sys.stderr)
        return 2
    if task_path.resolve() == cloud_path.resolve():
        print("Task and control-plane SQLite sources must be different files.", file=sys.stderr)
        return 2
    if task_url == cloud_url:
        print("Task and control-plane PostgreSQL targets must be different databases.", file=sys.stderr)
        return 2
    try:
        # Validate both destinations before either database is modified.
        checks = [
            preflight(task_path, task_url, "tiger_ai"),
            preflight(cloud_path, cloud_url, "tiger_cloud"),
        ]
        if args.dry_run:
            report = {"created_at": datetime.now(timezone.utc).isoformat(),
                      "mode": "dry_run", "warning": "No destination data was written.",
                      "results": checks}
        else:
            migrated = [migrate(task_path, task_url, "tiger_ai"),
                        migrate(cloud_path, cloud_url, "tiger_cloud")]
            report = {"created_at": datetime.now(timezone.utc).isoformat(),
                      "mode": "migration",
                      "warning": "Data copied only; application runtime remains SQLite.",
                      "results": migrated}
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0
    except Exception as error:
        print(f"Migration preflight/migration failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
