from tiger_cloud.maintenance import build_parser


def test_backup_maintenance_cli_requires_tenant_and_bucket():
    args = build_parser().parse_args([
        "backup", "--tenant-id", "tenant-a", "--bucket", "tiger-backups"
    ])
    assert args.command == "backup"
    assert args.tenant_id == "tenant-a"
    assert args.bucket == "tiger-backups"


def test_backup_retention_cli_defaults_to_dry_run():
    args = build_parser().parse_args([
        "prune-backups", "--tenant-id", "tenant-a",
        "--bucket", "tiger-backups", "--retention-days", "30",
    ])
    assert args.confirm_delete is False


def test_backup_retention_cli_requires_explicit_delete_confirmation():
    args = build_parser().parse_args([
        "prune-backups", "--tenant-id", "tenant-a",
        "--bucket", "tiger-backups", "--retention-days", "30",
        "--confirm-delete",
    ])
    assert args.confirm_delete is True


def test_restore_drill_cli_requires_explicit_tenant_key_and_checksum():
    args = build_parser().parse_args([
        "restore-drill", "--tenant-id", "tenant-a",
        "--key", "database-backups/tenant-a/backup.dump",
        "--sha256", "a" * 64, "--bucket", "tiger-backups",
    ])
    assert args.command == "restore-drill"
    assert args.tenant_id == "tenant-a"
    assert args.key.startswith("database-backups/tenant-a/")
    assert args.sha256 == "a" * 64
