#!/usr/bin/env python3
"""Create consistent, checksummed SQLite backups for TIGER AI/TIGER CLOUD.

This is a local-disk backup utility. It does not upload backups off-host.
Run it only when the backup destination is on a persistent mounted volume.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path

def configured_sources() -> list[tuple[str, Path]]:
    task_db = Path(os.getenv("TIGER_AI_DATABASE_PATH", "data/tiger_ai.sqlite3"))
    cloud_db = Path(os.getenv("TIGER_CLOUD_CONTROL_DB", str(task_db.with_name("tiger_cloud_control.sqlite3"))))
    sources = [("tiger_ai", task_db), ("tiger_cloud_control", cloud_db)]
    unique: dict[str, tuple[str, Path]] = {}
    for label, path in sources:
        unique[str(path.resolve())] = (label, path)
    return list(unique.values())

def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def backup_one(label: str, source: Path, destination: Path, stamp: str) -> dict:
    if not source.is_file():
        return {"database": label, "status": "skipped", "reason": "source database does not exist"}
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / f"{label}-{stamp}.sqlite3"
    fd, temporary_name = tempfile.mkstemp(prefix=f".{label}-", suffix=".tmp", dir=destination)
    os.close(fd)
    temporary = Path(temporary_name)
    try:
        with sqlite3.connect(f"file:{source.resolve()}?mode=ro", uri=True, timeout=30) as src:
            with sqlite3.connect(temporary, timeout=30) as dst:
                src.backup(dst)
                result = dst.execute("PRAGMA integrity_check").fetchone()
                if not result or result[0] != "ok":
                    raise RuntimeError(f"SQLite integrity check failed for {label}: {result}")
        with temporary.open("rb") as handle:
            os.fsync(handle.fileno())
        os.replace(temporary, target)
        return {
            "database": label,
            "status": "backed_up",
            "file": target.name,
            "bytes": target.stat().st_size,
            "sha256": sha256_file(target),
            "integrity_check": "ok",
        }
    finally:
        temporary.unlink(missing_ok=True)

def prune(destination: Path, label: str, keep: int) -> int:
    files = sorted(destination.glob(f"{label}-*.sqlite3"), key=lambda item: item.stat().st_mtime, reverse=True)
    removed = 0
    for old in files[keep:]:
        old.unlink()
        removed += 1
    return removed

def main() -> int:
    backup_root = Path(os.getenv("TIGER_CLOUD_BACKUP_DIR", "backups")).resolve()
    keep = int(os.getenv("TIGER_CLOUD_BACKUP_RETENTION", "14"))
    if keep < 1 or keep > 365:
        raise SystemExit("TIGER_CLOUD_BACKUP_RETENTION must be between 1 and 365")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    results = []
    for label, source in configured_sources():
        results.append(backup_one(label, source, backup_root, stamp))
    if not any(item["status"] == "backed_up" for item in results):
        raise SystemExit("No SQLite database was backed up; check configured database paths")
    for item in results:
        if item["status"] == "backed_up":
            item["pruned_old_backups"] = prune(backup_root, item["database"], keep)
    manifest = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "backup_location": str(backup_root),
        "off_host_copy": False,
        "results": results,
    }
    manifest_path = backup_root / f"manifest-{stamp}.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
