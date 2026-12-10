import hashlib
import io

import pytest

from tiger_cloud.backup import (
    BackupIntegrityError, RestoreNotAuthorizedError, postgres_client_environment,
    restore_postgres_backup,
)


def test_postgres_environment_keeps_password_out_of_command_arguments():
    env, database = postgres_client_environment(
        "postgresql+psycopg://backup-user:secret%40pass@db.example:5432/tiger?sslmode=require",
        base_env={},
    )
    assert database == "tiger"
    assert env["PGHOST"] == "db.example"
    assert env["PGPORT"] == "5432"
    assert env["PGUSER"] == "backup-user"
    assert env["PGPASSWORD"] == "secret@pass"
    assert env["PGSSLMODE"] == "require"


def test_postgres_environment_rejects_non_postgres_database():
    with pytest.raises(ValueError):
        postgres_client_environment("sqlite:///local.db", base_env={})


class FakeS3:
    def __init__(self, body, digest):
        self.body = body
        self.digest = digest

    def head_object(self, *, Bucket, Key):
        return {"Metadata": {"sha256": self.digest}}

    def download_file(self, bucket, key, destination):
        with open(destination, "wb") as handle:
            handle.write(self.body)


def test_restore_requires_explicit_destructive_confirmation():
    with pytest.raises(RestoreNotAuthorizedError):
        restore_postgres_backup(
            database_url="postgresql://u:p@localhost/db",
            s3_client=object(), bucket="backups", key="database-backups/t/a.dump",
            expected_sha256="0" * 64,
        )


def test_restore_rejects_corrupted_backup_before_invoking_pg_restore():
    body = b"tampered dump"
    digest = hashlib.sha256(b"original dump").hexdigest()
    called = []
    with pytest.raises(BackupIntegrityError):
        restore_postgres_backup(
            database_url="postgresql://u:p@localhost/db",
            s3_client=FakeS3(body, digest), bucket="backups",
            key="database-backups/tenant/a.dump", expected_sha256=digest,
            confirm_destructive_restore=True,
            runner=lambda *args, **kwargs: called.append(args),
        )
    assert called == []
