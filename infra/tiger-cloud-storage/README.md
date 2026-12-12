# TIGER CLOUD self-hosted database and object storage

This compose stack is a deployment template for a VPS or dedicated Linux host. It does not provision a server or create a cloud bill.

## Services

- PostgreSQL 17 with a named persistent volume and two separate databases: `tiger_ai` and `tiger_cloud`; a dedicated non-superuser application role owns both databases.
- An optional off-site backup runner that executes `pg_dump` daily and verifies the uploaded S3 bytes.
- MinIO S3-compatible object storage with a separate named persistent volume.
- A one-shot initializer that creates a private bucket, a workspace-prefix-only policy and a least-privilege MinIO application user.

PostgreSQL and MinIO data survive ordinary container recreation because they live in Docker named volumes. They do **not** survive loss of the host or deletion of those volumes. Off-host encrypted backups are still mandatory for production.

## Start

1. Install Docker Engine and the Compose plugin on a supported Linux host.
2. Copy `.env.example` to `.env` and replace the PostgreSQL administrator password, application database password and MinIO credentials with independent, randomly generated secrets. Use URL-safe characters for TIGER_APP_DB_PASSWORD. Do not commit `.env`.
3. Restrict host access with a firewall. The compose file binds MinIO API and console to localhost only; access them through an SSH tunnel or a TLS reverse proxy with authentication.
4. Validate and start the database and MinIO services:

```bash
docker compose --env-file .env -f compose.yaml config
docker compose --env-file .env -f compose.yaml up -d
docker compose --env-file .env -f compose.yaml ps
```

5. For daily off-site PostgreSQL backups, configure `TIGER_CLOUD_BACKUP_BUCKET` and credentials for a bucket in a separate provider/account/failure domain in `.env`, then start the optional profile:

```bash
docker compose --env-file .env -f compose.yaml --profile offsite-backup up -d --build postgres-backup
docker compose --env-file .env -f compose.yaml logs -f postgres-backup
```

The runner creates and verifies one archive for each database every 24 hours. The PostgreSQL initializer creates both databases and a dedicated non-superuser app role on first volume initialization. The POSTGRES_USER administrator is only used for bootstrap. The backup service is optional and requires an external S3 bucket and its credentials; it is deliberately not pointed at this stack's MinIO. A failed run is logged and retried at the next interval. The backup bucket must not be this host's MinIO instance.

6. Configure the backend with `TIGER_CLOUD_OBJECT_ENDPOINT_URL=http://minio:9000`, bucket `tiger-cloud-data`, and the `MINIO_APP_ACCESS_KEY` / `MINIO_APP_SECRET_KEY` values. The initializer creates this app user with access limited to `workspaces/*`; never use MinIO root credentials in the API. Keep the backend on this private Docker network or provide a secured private route to MinIO.

## Important deployment gates

- This template is not yet connected to the existing deployed Render backend. It needs a VPS/dedicated host with durable disk before it becomes a live cloud service.
- Do not expose PostgreSQL port 5432 publicly.
- Do not expose the MinIO console publicly without TLS and authentication.
- Named volumes are persistence on this host, not disaster recovery. The optional backup runner verifies uploaded bytes; run `backend/scripts/restore_postgres_from_s3.py` against empty disposable databases to complete a restore drill.
- The application runtime supports PostgreSQL through `TIGER_AI_POSTGRES_URL` and `TIGER_CLOUD_POSTGRES_URL`, but do not set them until both SQLite databases have been migrated and verified. Follow `backend/CLOUD_DATABASE_BACKUPS.md`.
- Test host reboot, container restart, redeploy, bucket access controls, disk capacity alerts and restore before production use.
- Keep MinIO and PostgreSQL on separate volumes and monitor free disk space.
