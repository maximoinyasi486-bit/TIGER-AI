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
