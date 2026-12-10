from tiger_cloud import backup_scheduler


def test_backup_job_requires_tenant_id(monkeypatch):
    monkeypatch.delenv("TIGER_CLOUD_BACKUP_TENANT_ID", raising=False)
    try:
        backup_scheduler.run_backup()
    except RuntimeError as exc:
        assert "TIGER_CLOUD_BACKUP_TENANT_ID" in str(exc)
    else:
        raise AssertionError("missing tenant id must fail closed")


def test_backup_job_invokes_maintenance_cli(monkeypatch):
    monkeypatch.setenv("TIGER_CLOUD_BACKUP_TENANT_ID", "tenant-a")
    calls = []
    monkeypatch.setattr(backup_scheduler.subprocess, "run", lambda args, check: calls.append((args, check)))
    backup_scheduler.run_backup()
    assert calls == [(["tiger-cloud-maintenance", "backup", "--tenant-id", "tenant-a"], True)]


def test_retention_does_not_delete_without_explicit_opt_in(monkeypatch):
    monkeypatch.setenv("TIGER_CLOUD_BACKUP_TENANT_ID", "tenant-a")
    monkeypatch.delenv("TIGER_CLOUD_BACKUP_CONFIRM_DELETE", raising=False)
    calls = []
    monkeypatch.setattr(backup_scheduler.subprocess, "run", lambda args, check: calls.append(args))
    backup_scheduler.run_retention()
    assert "--confirm-delete" not in calls[0]
