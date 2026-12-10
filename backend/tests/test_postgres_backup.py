from pathlib import Path

import pytest

from backend.scripts.backup_postgres_to_s3 import database_arguments, sha256_file


def test_database_arguments_keep_password_out_of_process_arguments():
    args, environment = database_arguments(
        "postgresql://backup-user:p%40ssword@db.example.test:5433/tiger_ai?sslmode=require"
    )
    assert args[0] == "pg_dump"
    assert "--format=custom" in args
    assert "backup-user" in args
    assert "p@ssword" not in " ".join(args)
    assert environment["PGPASSWORD"] == "p@ssword"
    assert environment["PGSSLMODE"] == "require"


@pytest.mark.parametrize("url", ["", "sqlite:///tmp/test.db", "postgresql:///"])
def test_database_arguments_reject_invalid_urls(url):
    with pytest.raises(ValueError):
        database_arguments(url)


def test_sha256_file_reads_complete_file(tmp_path):
    path = tmp_path / "archive.dump"
    path.write_bytes(b"tiger-cloud-backup")
    assert sha256_file(path) == "bf875080cc3a877fbbc78a41e7b910df5d99a3a60cb9bc06fec6d361edb7c62b"
