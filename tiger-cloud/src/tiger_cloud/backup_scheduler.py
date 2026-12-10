"""Daily UTC PostgreSQL backup and retention scheduler."""
from __future__ import annotations

import logging
import os
import subprocess
import sys

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

LOG = logging.getLogger("tiger_cloud.backup_scheduler")


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is required")
    return value


def run_backup() -> None:
    tenant = _required("TIGER_CLOUD_BACKUP_TENANT_ID")
    LOG.info("Starting scheduled PostgreSQL backup for tenant=%s", tenant)
    subprocess.run(
        ["tiger-cloud-maintenance", "backup", "--tenant-id", tenant],
        check=True,
    )
    LOG.info("Scheduled PostgreSQL backup completed for tenant=%s", tenant)


def run_retention() -> None:
    tenant = _required("TIGER_CLOUD_BACKUP_TENANT_ID")
    days = os.getenv("TIGER_CLOUD_BACKUP_RETENTION_DAYS", "30")
    # Retention remains dry-run until TIGER_CLOUD_BACKUP_CONFIRM_DELETE=true.
    args = ["tiger-cloud-maintenance", "prune-backups", "--tenant-id", tenant,
            "--retention-days", days]
    if os.getenv("TIGER_CLOUD_BACKUP_CONFIRM_DELETE", "").lower() == "true":
        args.append("--confirm-delete")
    LOG.info("Running backup retention check for tenant=%s", tenant)
    subprocess.run(args, check=True)


def main() -> int:
    logging.basicConfig(
        level=os.getenv("TIGER_CLOUD_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    hour = int(os.getenv("TIGER_CLOUD_BACKUP_HOUR_UTC", "2"))
    minute = int(os.getenv("TIGER_CLOUD_BACKUP_MINUTE_UTC", "0"))
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        raise ValueError("backup hour/minute must be valid UTC clock values")
    scheduler = BlockingScheduler(timezone="UTC")
    scheduler.add_job(run_backup, CronTrigger(hour=hour, minute=minute, timezone="UTC"),
                      id="daily-postgres-backup", max_instances=1,
                      coalesce=True, misfire_grace_time=3600)
    scheduler.add_job(run_retention, CronTrigger(hour=(hour + 1) % 24, minute=minute, timezone="UTC"),
                      id="daily-backup-retention", max_instances=1,
                      coalesce=True, misfire_grace_time=3600)
    LOG.info("Backup scheduler active: daily at %02d:%02d UTC", hour, minute)
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        scheduler.shutdown(wait=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
