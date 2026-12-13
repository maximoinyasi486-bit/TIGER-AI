from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from scripts.backup_sqlite import backup_one
from scripts.restore_sqlite_backup import restore


def make_db(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE sample (value TEXT NOT NULL)")
        db.execute("INSERT INTO sample VALUES (?)", (value,))


def make_manifest(root: Path, source: Path) -> Path:
    result = backup_one("tiger_ai", source, root, "restore-test")
    manifest = root / "manifest-restore-test.json"
    manifest.write_text(json.dumps({"results": [result]}), encoding="utf-8")
    return manifest


def test_restore_verifies_and_restores_snapshot(tmp_path: Path) -> None:
    source = tmp_path / "source.sqlite3"
    backups = tmp_path / "backups"
    destination = tmp_path / "restored" / "db.sqlite3"
    make_db(source, "recoverable")
    manifest = make_manifest(backups, source)

    result = restore(manifest, "tiger_ai", destination)

    assert result["status"] == "restored"
    assert result["integrity_check"] == "ok"
    with sqlite3.connect(destination) as db:
        assert db.execute("SELECT value FROM sample").fetchone()[0] == "recoverable"


def test_restore_refuses_to_overwrite_without_force(tmp_path: Path) -> None:
    source = tmp_path / "source.sqlite3"
    destination = tmp_path / "existing.sqlite3"
    make_db(source, "backup")
    make_db(destination, "keep")
    manifest = make_manifest(tmp_path / "backups", source)

    with pytest.raises(FileExistsError):
        restore(manifest, "tiger_ai", destination)

    with sqlite3.connect(destination) as db:
        assert db.execute("SELECT value FROM sample").fetchone()[0] == "keep"


def test_restore_rejects_checksum_tampering(tmp_path: Path) -> None:
    source = tmp_path / "source.sqlite3"
    backups = tmp_path / "backups"
    make_db(source, "backup")
    manifest = make_manifest(backups, source)
    backup_file = next(backups.glob("tiger_ai-*.sqlite3"))
    backup_file.write_bytes(backup_file.read_bytes() + b"tampered")

    with pytest.raises(ValueError, match="SHA-256"):
        restore(manifest, "tiger_ai", tmp_path / "restored.sqlite3")


def test_restore_requires_one_matching_successful_manifest_entry(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"results": []}), encoding="utf-8")

    with pytest.raises(ValueError, match="exactly one"):
        restore(manifest, "tiger_ai", tmp_path / "restored.sqlite3")
