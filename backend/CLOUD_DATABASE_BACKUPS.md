# TIGER CLOUD database backup utility

The repository includes `scripts/backup_sqlite.py` for consistent SQLite snapshots of both the TIGER AI task database and TIGER CLOUD control-plane database.

## Configuration

Set these environment variables on the backend host:

- `TIGER_AI_DATABASE_PATH`: task/account database path (default: `data/tiger_ai.sqlite3`).
- `TIGER_CLOUD_CONTROL_DB`: control-plane database path (default: sibling `tiger_cloud_control.sqlite3` beside the task database).
- `TIGER_CLOUD_BACKUP_DIR`: backup destination (default: `backups`). It must be on a persistent disk/volume, not the container's ephemeral filesystem.
- `TIGER_CLOUD_BACKUP_RETENTION`: number of snapshots to retain per database (default: 14; range 1–365).

Run from the repository root:

```bash
python backend/scripts/backup_sqlite.py
```

The script uses SQLite's online backup API, runs `PRAGMA integrity_check` on each snapshot, writes atomically, calculates SHA-256 checksums, records a JSON manifest and prunes older snapshots after successful backups.

## Important production limits

- This is a local persistent-volume backup, **not** an off-site backup. It does not upload to S3/object storage.
- Do not point `TIGER_CLOUD_BACKUP_DIR` at an ephemeral container path. Render must first have a persistent disk mounted and the backup directory must be inside its mount path.
- Schedule it only after the persistent disk is configured, using a cron job or external scheduler. The current free backend service has no confirmed persistent disk, PostgreSQL service or object storage.
- SQLite remains a single-process store. This utility does not migrate SQLite to PostgreSQL or make concurrent multi-instance writes safe.
- A backup is not a restore test. Before production use, restore a copy into an isolated directory and verify application startup and data access.
- Keep at least one encrypted off-host copy for disaster recovery; this script deliberately does not handle cloud credentials or remote uploads.

## SQLite to PostgreSQL migration preparation

A one-way migration utility is available at `scripts/migrate_sqlite_to_postgres.py`.
It reflects each SQLite schema, creates corresponding PostgreSQL tables, copies rows
in batches, and verifies destination row counts. It refuses to overwrite tables
that already exist in the target databases.

Install the backend requirements, then configure both destination URLs and run:

```bash
TIGER_AI_POSTGRES_URL='postgresql+psycopg://…' \
TIGER_CLOUD_POSTGRES_URL='postgresql+psycopg://…' \
python backend/scripts/migrate_sqlite_to_postgres.py
```

The utility reads the existing `TIGER_AI_DATABASE_PATH` and
`TIGER_CLOUD_CONTROL_DB` source paths. Preserve immutable source backups before
running it. Use empty, dedicated PostgreSQL databases for the first migration.

**Important:** this is a data-copy preparation step, not a production cutover.
The API's current `SQLiteTaskStore` and cloud control store still execute SQLite
SQL (including `PRAGMA`, `BEGIN IMMEDIATE`, `json_extract`, and `?` placeholders).
The application will continue using SQLite until PostgreSQL-native stores,
transaction/locking behavior, startup configuration, and integration tests are
implemented. Do not point production traffic at PostgreSQL based on this script
alone. The migration has not yet been run against a provisioned PostgreSQL service.

### Safe preflight before migration

Run a no-write connectivity/schema check first:

```bash
python backend/scripts/migrate_sqlite_to_postgres.py --dry-run
```

The preflight validates both SQLite files, checks PostgreSQL connectivity, rejects
non-PostgreSQL URLs, refuses source/target aliasing, and checks for table-name
collisions in both destinations before any migration writes begin. Use two separate,
empty PostgreSQL databases. The actual migration remains a two-database operation;
take immutable SQLite backups and keep the API in maintenance mode until both
databases have been migrated and independently verified.


## Verified SQLite restore

Use the manifest produced by the backup utility to restore one database into an
isolated path first:

```bash
python backend/scripts/restore_sqlite_backup.py \
  --manifest /persistent/backups/manifest-YYYYMMDDTHHMMSSZ.json \
  --database tiger_ai \
  --destination /tmp/tiger_ai-restore-check.sqlite3
```

The restore utility rejects unsafe manifest filenames, verifies the SHA-256
checksum and SQLite integrity before writing, restores through a temporary file,
checks the restored database, and atomically replaces the destination. It refuses
to overwrite an existing destination unless `--force` is supplied. Repeat with
`--database tiger_cloud_control` for the control-plane database. Restore to an
isolated path and validate application-level records before replacing any live
database. This utility restores SQLite snapshots only; it does not restore
PostgreSQL or upload/download remote object-storage backups.


## PostgreSQL runtime selection

The backend supports PostgreSQL-backed task/account and Cloud Control stores through the same store API. Configure two different PostgreSQL databases:

- \`TIGER_AI_POSTGRES_URL\`: PostgreSQL connection URL for accounts, workspaces, tasks, events, checkpoints, approvals and project memory.
- \`TIGER_CLOUD_POSTGRES_URL\`: PostgreSQL connection URL for GPU worker registry and model deployment control metadata.

These two variables activate the corresponding PostgreSQL runtime stores. Keep them unset while preparing the migration. \`TIGER_CLOUD_DATABASE_URL\` and \`DATABASE_URL\` remain connectivity-probe targets only; they do not select the runtime database.

Install requirements and migrate both SQLite files into two empty PostgreSQL databases:

\`\`\`bash
TIGER_AI_POSTGRES_URL='postgresql://…' \\
TIGER_CLOUD_POSTGRES_URL='postgresql://…' \\
python backend/scripts/migrate_sqlite_to_postgres.py --dry-run
\`\`\`

After a successful preflight, take immutable SQLite backups, stop writes/put the API in maintenance mode, run the migration without \`--dry-run\`, compare all table row counts, and run the PostgreSQL integration tests. Only then set both runtime URLs on the backend service and restart it. Verify \`/cloud/database/status\` reports \`runtime_engine=postgresql\` and run authenticated task/account and GPU-control-plane smoke tests.

Rollback is not a simple environment-variable flip after PostgreSQL has accepted writes: those writes are not present in the old SQLite files. To roll back safely, stop writes, preserve PostgreSQL snapshots, reconcile or export all post-cutover changes, restore the pre-cutover SQLite backups, and only then switch both runtime URLs off. Do not run mixed task/control-plane storage in production.

The adapter preserves the existing store interface while translating the limited SQLite SQL constructs used by these stores. CI starts PostgreSQL 17 and runs a real PostgreSQL runtime test. Production readiness remains false until the live database migration, backup schedule and restore drill have all been verified.

## Off-site PostgreSQL backups

\`scripts/backup_postgres_to_s3.py\` creates custom-format \`pg_dump\` archives for both PostgreSQL databases and uploads them to an S3-compatible destination. It verifies the local archive with \`pg_restore --list\`, checks the remote object size and SHA-256 metadata, downloads the uploaded object again, and hashes the downloaded bytes before reporting success. It writes a JSON manifest beside each archive and retains the newest configured number of dumps per database.

Required environment:

- \`TIGER_AI_POSTGRES_URL\` and \`TIGER_CLOUD_POSTGRES_URL\`
- \`TIGER_CLOUD_BACKUP_BUCKET\`: a bucket in a separate provider/account/failure domain
- \`TIGER_CLOUD_BACKUP_ACCESS_KEY_ID\` and \`TIGER_CLOUD_BACKUP_SECRET_ACCESS_KEY\` (or a narrowly scoped workload identity)
- Optional \`TIGER_CLOUD_BACKUP_ENDPOINT_URL\` for a non-AWS S3 provider
- Optional \`TIGER_CLOUD_BACKUP_REGION\`, \`TIGER_CLOUD_BACKUP_PREFIX\`, \`TIGER_CLOUD_BACKUP_RETENTION\` (default 14) and \`TIGER_CLOUD_BACKUP_SSE\` (default \`AES256\`)

Install the PostgreSQL client tools (\`pg_dump\` and \`pg_restore\`) on the backup runner and run:

\`\`\`bash
python backend/scripts/backup_postgres_to_s3.py
\`\`\`

Schedule it daily with the host scheduler (for example, 02:00 UTC) and alert on any non-zero exit. The backup bucket must not be the same MinIO instance or host that stores the live database; use a separate failure domain and enable bucket versioning or object-lock according to the provider's retention policy. Use least-privilege credentials restricted to this backup prefix. Do not commit credentials or put them in shell history.

A successful upload/hash check proves the remote bytes match the dump, but it is not a full database restore drill. Restore each database into a disposable, empty PostgreSQL database with \`pg_restore --exit-on-error\`, then run application-level queries before declaring disaster recovery verified. The script and schedule are code-ready; no remote bucket, credentials, cron schedule or restore target has been provisioned or verified in the current cloud workspace.


### Automated restore drill

\`scripts/restore_postgres_from_s3.py\` downloads a selected/latest archive, validates its
manifest and SHA-256, refuses to write into a non-empty database, restores with
\`pg_restore --exit-on-error\`, then confirms the required application tables exist.
Use a fresh, disposable database for each drill:

\`\`\`bash
TIGER_CLOUD_BACKUP_BUCKET='your-offsite-bucket' \\
TIGER_AI_RESTORE_TEST_URL='postgresql://…/tiger_ai_restore_test' \\
python backend/scripts/restore_postgres_from_s3.py --database tiger_ai

TIGER_CLOUD_BACKUP_BUCKET='your-offsite-bucket' \\
TIGER_CLOUD_RESTORE_TEST_URL='postgresql://…/tiger_cloud_restore_test' \\
python backend/scripts/restore_postgres_from_s3.py --database tiger_cloud
\`\`\`

The same off-site S3 credentials/prefix variables used by the upload script are
required. Never point the restore drill at the live production database.
