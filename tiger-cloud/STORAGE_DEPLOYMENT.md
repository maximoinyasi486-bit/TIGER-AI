# TIGER CLOUD storage deployment

This is the self-hosted reference stack for C11. It provisions PostgreSQL, a MinIO
S3-compatible object store, persistent Docker volumes, the control-plane API and a
daily backup/retention scheduler. It does **not** create cloud-provider resources;
the operator chooses and pays for the host before deployment.

## Components and durable paths

- PostgreSQL data: Docker volume `tiger_cloud_postgres` mounted at
  `/var/lib/postgresql/data`.
- Object data: Docker volume `tiger_cloud_objects` mounted at `/data`; separate `tiger-cloud-objects` and `tiger-cloud-backups` buckets.
- Private network: database and object store are not published to the public host.
- API: only bound to host loopback on port 8001; put an authenticated TLS reverse
  proxy in front before remote access.
- Backups: custom-format `pg_dump`, SHA-256 metadata verification and S3
  server-side encryption. Both buckets have versioning and default SSE-S3 enabled.
  Application and backup workers use separate bucket-scoped credentials/policies.
- Schedule: daily at 02:00 UTC by default (05:00 Tanzania), retention check one
  hour later. Change the UTC hour/minute in the protected environment.

## First deployment

1. From this directory, generate a private secrets file for an existing tenant:

   ```sh
   bash scripts/create-storage-env.sh YOUR_EXISTING_TENANT_ID
   ```

   The script creates `.env` with mode 0600, refuses to overwrite an existing
   file, generates separate high-entropy application and backup credentials locally,
   binds the API bearer token to the supplied tenant ID, and does not print secrets.
   Back up the MinIO KMS key securely; losing it can make encrypted objects
   unrecoverable. The root `.gitignore` excludes `.env`.
2. Review storage capacity, host disk encryption, firewall, off-site backup
   destination and provider pricing.
3. Start only after approval of the selected host and its recurring charges:

   ```sh
   docker compose --env-file .env -f compose.storage.yaml config
   docker compose --env-file .env -f compose.storage.yaml up -d --build
   ```

4. Run migrations using the same protected environment and network:

   ```sh
   docker compose --env-file .env -f compose.storage.yaml exec api alembic upgrade head
   ```

   If the API image does not contain Alembic's CLI entrypoint, run the equivalent
   command in the project environment with `TIGER_CLOUD_DATABASE_URL` set.
5. Confirm PostgreSQL and MinIO health, then create and inspect a backup:

   ```sh
   docker compose --env-file .env -f compose.storage.yaml exec backup-scheduler \
     tiger-cloud-maintenance backup --tenant-id "$TIGER_CLOUD_BACKUP_TENANT_ID"
   ```

## Restore drill

Create a separate empty PostgreSQL database whose name ends with
`_restore_test` (never point a drill at production). Download/restore a selected
backup using the implemented `restore-drill` command. Set
`TIGER_CLOUD_RESTORE_TEST_DATABASE_URL` to a separately created database whose
name ends in `_restore_test`, then run:

```sh
docker compose --env-file .env -f compose.storage.yaml exec \\
  -e TIGER_CLOUD_RESTORE_TEST_DATABASE_URL='postgresql+psycopg://tiger_cloud:REPLACE@postgres:5432/tiger_cloud_restore_test' \\
  backup-scheduler tiger-cloud-maintenance restore-drill \\
  --tenant-id TENANT_ID --key 'database-backups/TENANT_ID/BACKUP.dump' \\
  --sha256 SHA256_FROM_BACKUP --bucket tiger-cloud
```

The command rejects a key outside that tenant prefix and a target database without
the `_restore_test` suffix, verifies the downloaded SHA-256, restores, and confirms
that user tables exist. Verify application-level records and tenant boundaries
before accepting the drill. Record backup key, checksum, restore duration,
row/table checks and operator/date in the C11 evidence log.

## Production hardening requirements

- Replace floating image tags with reviewed immutable tags/digests before release.
- Use provider-managed secrets or a secret manager; do not distribute root MinIO
  credentials to application services in a mature deployment. Create a bucket-scoped
  least-privilege access key and policy.
- MinIO on one host is not off-site disaster recovery. Replicate backups to a
  separate provider/account/region with independent credentials and retention.
- Enable TLS for remote S3 access, firewall private ports, encrypt host disks and
  monitor free space, backup age, job failures and restore objectives.
- Docker volumes survive container recreation on the same host, not loss of that
  host or its disk. Production host replacement needs tested volume snapshots or
  off-site replication.
- A green local Compose check is not proof of live cloud deployment or a completed
  restore drill. C11 is accepted only after an actual clean-target restore test.
