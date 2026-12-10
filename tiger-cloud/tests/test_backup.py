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


def test_backup_uploads_custom_dump_with_checksum_and_server_side_encryption(tmp_path):
    from tiger_cloud.backup import create_postgres_backup

    class BackupS3:
        def __init__(self):
            self.objects = {}

        def upload_file(self, filename, bucket, key, ExtraArgs):
            self.objects[(bucket, key)] = {
                "body": open(filename, "rb").read(),
                "metadata": ExtraArgs["Metadata"],
                "encryption": ExtraArgs["ServerSideEncryption"],
            }

        def head_object(self, *, Bucket, Key):
            return {"Metadata": self.objects[(Bucket, Key)]["metadata"]}

    def fake_pg_dump(args, *, check, env, capture_output, text):
        output = args[args.index("--file") + 1]
        with open(output, "wb") as handle:
            handle.write(b"postgres custom dump")

    s3 = BackupS3()
    result = create_postgres_backup(
        database_url="postgresql://backup:secret@db.example/tiger",
        s3_client=s3, bucket="tiger-backups", tenant_id="tenant-a",
        runner=fake_pg_dump,
    )
    stored = s3.objects[("tiger-backups", result["key"])]
    assert stored["body"] == b"postgres custom dump"
    assert stored["encryption"] == "AES256"
    assert stored["metadata"]["sha256"] == hashlib.sha256(b"postgres custom dump").hexdigest()
    assert result["sha256"] == stored["metadata"]["sha256"]


def test_restore_invokes_pg_restore_only_after_checksum_verification():
    body = b"verified custom dump"
    digest = hashlib.sha256(body).hexdigest()
    called = []
    restore_postgres_backup(
        database_url="postgresql://restore:secret@db.example/tiger",
        s3_client=FakeS3(body, digest), bucket="tiger-backups",
        key="database-backups/tenant-a/backup.dump", expected_sha256=digest,
        confirm_destructive_restore=True,
        runner=lambda args, **kwargs: called.append((args, kwargs)),
    )
    assert len(called) == 1
    args, kwargs = called[0]
    assert args[0] == "pg_restore"
    assert "--clean" in args
    assert kwargs["env"]["PGPASSWORD"] == "secret"
    assert "secret" not in " ".join(args)
