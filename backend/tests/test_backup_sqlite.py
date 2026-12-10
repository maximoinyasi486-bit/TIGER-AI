from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

from scripts.backup_sqlite import backup_one, prune, sha256_file


def make_database(path: Path, value: str = "durable") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE records (value TEXT NOT NULL)")
        connection.execute("INSERT INTO records(value) VALUES (?)", (value,))


def test_backup_one_creates_integral_checksummed_snapshot(tmp_path: Path) -> None:
    source = tmp_path / "source.sqlite3"
    destination = tmp_path / "persistent" / "backups"
    make_database(source)

    result = backup_one("tiger_ai", source, destination, "20261210T120000Z")

    snapshot = destination / result["file"]
    assert result["status"] == "backed_up"
    assert result["integrity_check"] == "ok"
    assert result["sha256"] == sha256_file(snapshot)
    assert len(result["sha256"]) == 64
    with sqlite3.connect(snapshot) as restored:
        assert restored.execute("SELECT value FROM records").fetchone()[0] == "durable"


def test_backup_one_skips_missing_source_without_creating_snapshot(tmp_path: Path) -> None:
    destination = tmp_path / "backups"

    result = backup_one("tiger_ai", tmp_path / "missing.sqlite3", destination, "stamp")

    assert result == {
        "database": "tiger_ai",
        "status": "skipped",
        "reason": "source database does not exist",
    }
    assert not destination.exists()


def test_prune_keeps_newest_requested_number(tmp_path: Path) -> None:
    files = []
    for index in range(4):
        path = tmp_path / f"tiger_ai-2026120{index}T000000Z.sqlite3"
        path.write_bytes(str(index).encode())
        files.append(path)

    # Give each file an unambiguous modification order.
    for index, path in enumerate(files):
        import os
        os.utime(path, (1_700_000_000 + index, 1_700_000_000 + index))

    removed = prune(tmp_path, "tiger_ai", keep=2)

    assert removed == 2
    remaining = sorted(path.name for path in tmp_path.glob("tiger_ai-*.sqlite3"))
    assert remaining == [files[2].name, files[3].name]


def test_backup_manifest_payload_is_json_serializable(tmp_path: Path) -> None:
    source = tmp_path / "source.sqlite3"
    make_database(source)
    result = backup_one("tiger_ai", source, tmp_path / "backups", "stamp")
    manifest = {
        "backup_location": str(tmp_path / "backups"),
        "off_host_copy": False,
        "results": [result],
    }

    encoded = json.dumps(manifest)
    assert json.loads(encoded)["results"][0]["sha256"] == hashlib.sha256(
        (tmp_path / "backups" / result["file"]).read_bytes()
    ).hexdigest()
