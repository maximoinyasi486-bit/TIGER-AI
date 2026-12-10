"""Scheduled off-host PostgreSQL backup process."""
from __future__ import annotations
import logging, os, subprocess, sys, time
from pathlib import Path
logger=logging.getLogger("tiger_cloud.backup_worker")
def run_once() -> None:
    script=Path(__file__).resolve().parents[2]/"scripts"/"backup_postgres.py"
    subprocess.run([sys.executable,str(script),"--directory",os.getenv("TIGER_CLOUD_BACKUP_DIR","/var/backups/tiger-cloud"),"--retention-days",os.getenv("TIGER_CLOUD_BACKUP_RETENTION_DAYS","14")],check=True,timeout=int(os.getenv("TIGER_CLOUD_BACKUP_TIMEOUT_SECONDS","14400")),env=os.environ.copy())
def serve(*,interval_seconds:int=86400,retry_seconds:int=900,stop_after_one:bool=False)->None:
    if not 3600<=interval_seconds<=604800: raise ValueError("backup interval must be between one hour and seven days")
    if not 60<=retry_seconds<=3600: raise ValueError("backup retry interval must be between one minute and one hour")
    while True:
        failed=False
        try: run_once(); logger.info("scheduled off-host PostgreSQL backup completed")
        except Exception:
            failed=True
            logger.exception("scheduled PostgreSQL backup failed; local staging copy is not production success")
        if stop_after_one: return
        time.sleep(retry_seconds if failed else interval_seconds)
def main()->int:
    logging.basicConfig(level=os.getenv("LOG_LEVEL","INFO"))
    try: serve(interval_seconds=int(os.getenv("TIGER_CLOUD_BACKUP_INTERVAL_SECONDS","86400")),
              retry_seconds=int(os.getenv("TIGER_CLOUD_BACKUP_RETRY_SECONDS","900")) )
    except (ValueError,OSError) as exc: logger.error("backup worker configuration failed: %s",exc); return 2
    return 0
if __name__=="__main__": raise SystemExit(main())
