# TIGER CLOUD self-hosted database and object storage

This compose stack is a deployment template for a VPS or dedicated Linux host. It does not provision a server or create a cloud bill.

## Services

- PostgreSQL 17 with a named persistent volume.
- MinIO S3-compatible object storage with a separate named persistent volume.
- A one-shot initializer that creates a private bucket.

PostgreSQL and MinIO data survive ordinary container recreation because they live in Docker named volumes. They do **not** survive loss of the host or deletion of those volumes. Off-host encrypted backups are still mandatory for production.

## Start

1. Install Docker Engine and the Compose plugin on a supported Linux host.
2. Copy `.env.example` to `.env` and replace both passwords with independent, randomly generated secrets. Do not commit `.env`.
3. Restrict host access with a firewall. The compose file binds MinIO API and console to localhost only; access them through an SSH tunnel or a TLS reverse proxy with authentication.
4. Run:

```bash
docker compose --env-file .env -f compose.yaml config
docker compose --env-file .env -f compose.yaml up -d
docker compose --env-file .env -f compose.yaml ps
```

5. Configure the TIGER AI backend with the private network endpoint and the MinIO bucket credentials. Do not use MinIO root credentials for the application; create a separate least-privilege application user/policy before connecting production workloads.

## Important deployment gates

- This template is not yet connected to the existing deployed Render backend.
- Do not expose PostgreSQL port 5432 publicly.
- Do not expose the MinIO console publicly without TLS and authentication.
- Named volumes are persistence, not backup. Configure encrypted off-host backups and perform a restore drill.
- PostgreSQL runtime migration/cutover is not completed. Existing TIGER AI task and cloud control stores still run on SQLite.
- Test host reboot, container restart, redeploy, bucket access controls, disk capacity alerts and restore before production use.
- Keep MinIO and PostgreSQL on separate volumes and monitor free disk space.
