import hashlib
import io

import pytest

from tiger_cloud.backup import (
    BackupIntegrityError, RestoreNotAuthorizedError, postgres_client_environment,
    restore_postgres_backup,
    prune_postgres_backups,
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
            stored = self.objects[(Bucket, Key)]
            return {"Metadata": stored["metadata"], "ServerSideEncryption": stored["encryption"]}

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


def test_backup_retention_is_tenant_scoped_and_dry_run_by_default():
    from datetime import datetime, timedelta, timezone

    now = datetime(2026, 12, 10, tzinfo=timezone.utc)

    class RetentionS3:
        def __init__(self):
            self.deleted = []

        def list_objects_v2(self, **kwargs):
            assert kwargs["Prefix"] == "database-backups/tenant-a/"
            return {
                "IsTruncated": False,
                "Contents": [
                    {"Key": "database-backups/tenant-a/old.dump", "LastModified": now - timedelta(days=40)},
                    {"Key": "database-backups/tenant-a/new.dump", "LastModified": now - timedelta(days=2)},
                    {"Key": "database-backups/tenant-b/old.dump", "LastModified": now - timedelta(days=90)},
                ],
            }

        def delete_object(self, **kwargs):
            self.deleted.append(kwargs["Key"])

    s3 = RetentionS3()
    expired = prune_postgres_backups(
        s3_client=s3, bucket="backups", tenant_id="tenant-a",
        retention_days=30, now=now,
    )
    assert expired == ["database-backups/tenant-a/old.dump"]
    assert s3.deleted == []


def test_backup_retention_requires_explicit_delete_confirmation():
    from datetime import datetime, timedelta, timezone

    now = datetime(2026, 12, 10, tzinfo=timezone.utc)

    class RetentionS3:
        def __init__(self):
            self.deleted = []

        def list_objects_v2(self, **kwargs):
            return {
                "IsTruncated": False,
                "Contents": [{"Key": "database-backups/tenant-a/old.dump",
                              "LastModified": now - timedelta(days=45)}],
            }

        def delete_object(self, **kwargs):
            self.deleted.append(kwargs["Key"])

    s3 = RetentionS3()
    prune_postgres_backups(
        s3_client=s3, bucket="backups", tenant_id="tenant-a",
        retention_days=30, now=now, confirm_delete=True,
    )
    assert s3.deleted == ["database-backups/tenant-a/old.dump"]


def test_backup_retention_is_tenant_scoped_and_dry_run_by_default():
    from datetime import datetime, timedelta, timezone

    now = datetime(2026, 12, 10, tzinfo=timezone.utc)

    class RetentionS3:
        def __init__(self):
            self.deleted = []
            self.prefixes = []

        def list_objects_v2(self, **kwargs):
            self.prefixes.append(kwargs["Prefix"])
            return {
                "IsTruncated": False,
                "Contents": [
                    {"Key": "database-backups/tenant-a/old.dump", "LastModified": now - timedelta(days=40)},
                    {"Key": "database-backups/tenant-a/recent.dump", "LastModified": now - timedelta(days=2)},
                    {"Key": "database-backups/tenant-b/other.dump", "LastModified": now - timedelta(days=90)},
                ],
            }

        def delete_object(self, **kwargs):
            self.deleted.append(kwargs["Key"])

    s3 = RetentionS3()
    expired = prune_postgres_backups(
        s3_client=s3, bucket="backups", tenant_id="tenant-a",
        retention_days=30, now=now,
    )
    assert expired == ["database-backups/tenant-a/old.dump"]
    assert s3.prefixes == ["database-backups/tenant-a/"]
    assert s3.deleted == []
    confirmed = prune_postgres_backups(
        s3_client=s3, bucket="backups", tenant_id="tenant-a",
        retention_days=30, now=now, confirm_delete=True,
    )
    assert confirmed == expired
    assert s3.deleted == expired


def test_backup_retention_rejects_invalid_retention_and_tenant():
    from datetime import datetime, timezone
    with pytest.raises(ValueError):
        prune_postgres_backups(
            s3_client=object(), bucket="backups", tenant_id="../tenant",
            retention_days=30, now=datetime.now(timezone.utc),
        )
    with pytest.raises(ValueError):
        prune_postgres_backups(
            s3_client=object(), bucket="backups", tenant_id="tenant-a",
            retention_days=0,
        )


def test_backup_ops_prune_defaults_to_dry_run(monkeypatch, capsys):
    from datetime import datetime, timedelta, timezone
    from tiger_cloud import backup_ops

    now = datetime.now(timezone.utc)

    class FakeS3:
        def __init__(self):
            self.deleted = []

        def list_objects_v2(self, **kwargs):
            return {
                "IsTruncated": False,
                "Contents": [{
                    "Key": "database-backups/tenant-a/expired.dump",
                    "LastModified": now - timedelta(days=60),
                }],
            }

        def delete_object(self, **kwargs):
            self.deleted.append(kwargs["Key"])

    fake = FakeS3()
    monkeypatch.setenv("TIGER_CLOUD_DATABASE_URL", "postgresql://u:p@localhost/tiger")
    monkeypatch.setenv("TIGER_CLOUD_BACKUP_BUCKET", "backups")
    monkeypatch.setenv("TIGER_CLOUD_BACKUP_TENANT_ID", "tenant-a")
    monkeypatch.setattr(backup_ops, "_s3_client", lambda: fake)

    assert backup_ops.main(["prune", "--retention-days", "30"]) == 0
    output = capsys.readouterr().out
    assert '"delete_enabled": false' in output
    assert '"expired_count": 1' in output
    assert fake.deleted == []


def test_backup_ops_delete_requires_explicit_cli_flag(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from tiger_cloud import backup_ops

    now = datetime.now(timezone.utc)

    class FakeS3:
        def __init__(self):
            self.deleted = []

        def list_objects_v2(self, **kwargs):
            return {
                "IsTruncated": False,
                "Contents": [{
                    "Key": "database-backups/tenant-a/expired.dump",
                    "LastModified": now - timedelta(days=60),
                }],
            }

        def delete_object(self, **kwargs):
            self.deleted.append(kwargs["Key"])

    fake = FakeS3()
    monkeypatch.setenv("TIGER_CLOUD_DATABASE_URL", "postgresql://u:p@localhost/tiger")
    monkeypatch.setenv("TIGER_CLOUD_BACKUP_BUCKET", "backups")
    monkeypatch.setenv("TIGER_CLOUD_BACKUP_TENANT_ID", "tenant-a")
    monkeypatch.setattr(backup_ops, "_s3_client", lambda: fake)

    assert backup_ops.main(["prune", "--retention-days", "30", "--delete-expired"]) == 0
    assert fake.deleted == ["database-backups/tenant-a/expired.dump"]
