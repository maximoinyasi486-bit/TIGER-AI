#!/usr/bin/env python3
"""Restore one verified SQLite snapshot from a TIGER CLOUD backup manifest.

The destination is replaced atomically only after checksum and SQLite integrity
validation. Existing destinations require --force. This restores a local copy;
it does not perform a PostgreSQL restore or change application configuration.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import tempfile
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def restore(manifest_path: Path, database: str, destination: Path, force: bool = False) -> dict:
    manifest_path = manifest_path.resolve(strict=True)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    matches = [
        item for item in manifest.get("results", [])
        if item.get("database") == database and item.get("status") == "backed_up"
    ]
    if len(matches) != 1:
        raise ValueError(f"Manifest must contain exactly one successful backup for {database}")
    entry = matches[0]
    filename = entry.get("file")
    if not isinstance(filename, str) or Path(filename).name != filename:
        raise ValueError("Manifest backup filename is invalid")
    snapshot = (manifest_path.parent / filename).resolve(strict=True)
    if snapshot == destination.resolve():
        raise ValueError("Restore destination must differ from the backup snapshot")
    expected = entry.get("sha256")
    if not isinstance(expected, str) or len(expected) != 64 or sha256_file(snapshot) != expected:
        raise ValueError("Backup SHA-256 verification failed")
    with sqlite3.connect(f"file:{snapshot}?mode=ro", uri=True) as source:
        integrity = source.execute("PRAGMA integrity_check").fetchone()
    if not integrity or integrity[0] != "ok":
        raise ValueError(f"Backup SQLite integrity check failed: {integrity}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and not force:
        raise FileExistsError(f"Destination exists; pass --force to replace it: {destination}")
    fd, temporary_name = tempfile.mkstemp(prefix=f".{destination.name}.restore-", dir=destination.parent)
    os.close(fd)
    temporary = Path(temporary_name)
    try:
        with sqlite3.connect(f"file:{snapshot}?mode=ro", uri=True) as source:
            with sqlite3.connect(temporary) as target:
                source.backup(target)
                result = target.execute("PRAGMA integrity_check").fetchone()
                if not result or result[0] != "ok":
                    raise RuntimeError(f"Restored database integrity check failed: {result}")
        with temporary.open("rb") as stream:
            os.fsync(stream.fileno())
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    return {"database": database, "destination": str(destination), "sha256": expected,
            "integrity_check": "ok", "status": "restored"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--database", required=True, choices=("tiger_ai", "tiger_cloud_control"))
    parser.add_argument("--destination", required=True, type=Path)
    parser.add_argument("--force", action="store_true", help="replace an existing destination atomically")
    args = parser.parse_args()
    print(json.dumps(restore(args.manifest, args.database, args.destination, args.force), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
