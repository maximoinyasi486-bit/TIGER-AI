#!/usr/bin/env python3
"""One-way, verified SQLite-to-PostgreSQL data migration.

This migrates table structures and rows. It does NOT switch the application runtime
to PostgreSQL; that requires a separate PostgreSQL TaskStore implementation.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import MetaData, create_engine, inspect, select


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
                actual = dst.execute(select(table).with_only_columns(
                    __import__("sqlalchemy").func.count()
                )).scalar_one()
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
    task_path = Path(os.getenv("TIGER_AI_DATABASE_PATH", "data/tiger_ai.sqlite3"))
    cloud_path = Path(os.getenv("TIGER_CLOUD_CONTROL_DB", str(
        task_path.with_name("tiger_cloud_control.sqlite3")
    )))
    task_url = os.getenv("TIGER_AI_POSTGRES_URL", "").strip()
    cloud_url = os.getenv("TIGER_CLOUD_POSTGRES_URL", "").strip()
    if not task_url or not cloud_url:
        print(
            "Set TIGER_AI_POSTGRES_URL and TIGER_CLOUD_POSTGRES_URL. "
            "No data was changed.",
            file=sys.stderr,
        )
        return 2

    report = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "warning": "Migration copies data only; application runtime remains SQLite.",
        "results": [
            migrate(task_path, task_url, "tiger_ai"),
            migrate(cloud_path, cloud_url, "tiger_cloud"),
        ],
    }
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
