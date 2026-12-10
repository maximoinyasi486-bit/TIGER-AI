#!/usr/bin/env python3
"""Download and restore-verify one encrypted off-host PostgreSQL backup."""
from __future__ import annotations
import argparse, os, sys, tempfile
from pathlib import Path
from postgres_client_env import postgres_client_environment
from verify_postgres_restore import verify_restore
from tiger_cloud.backup_storage import download_backup_from_s3

def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("key",help="backup object key under TIGER_CLOUD_BACKUP_S3_PREFIX")
    parser.add_argument("--bucket",default=os.getenv("TIGER_CLOUD_BACKUP_S3_BUCKET"))
    args=parser.parse_args()
    try:
        if not args.bucket:
            raise RuntimeError("TIGER_CLOUD_BACKUP_S3_BUCKET is required")
        postgres_client_environment()
        with tempfile.TemporaryDirectory(prefix="tiger-cloud-remote-restore-") as temp:
            os.chmod(temp,0o700)
            local=download_backup_from_s3(bucket=args.bucket,key=args.key,destination=Path(temp)/"remote.dump")
            verify_restore(local)
    except Exception as exc:
        print(f"off-site restore verification failed: {exc}",file=sys.stderr)
        return 1
    print("off-site backup downloaded, SHA-256 verified, and restored schema verified successfully.")
    return 0

if __name__=="__main__":
    raise SystemExit(main())
