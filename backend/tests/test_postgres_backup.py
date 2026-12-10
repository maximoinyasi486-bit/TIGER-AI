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


def test_restore_drill_targets_database_specific_tables_and_hides_password(tmp_path):
    from backend.scripts.restore_postgres_from_s3 import _expected_tables, _restore_arguments

    assert {"users", "workspaces", "tasks"} <= _expected_tables("tiger_ai")
    assert {"gpu_workers", "model_deployments"} <= _expected_tables("tiger_cloud")
    archive = tmp_path / "verified.dump"
    archive.write_bytes(b"archive")
    args, environment = _restore_arguments(
        "postgresql://restore-user:restore%40secret@localhost:5432/tiger_restore",
        archive,
    )
    assert args[0] == "pg_restore"
    assert "restore@secret" not in " ".join(args)
    assert environment["PGPASSWORD"] == "restore@secret"
