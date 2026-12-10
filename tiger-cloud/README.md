# TIGER CLOUD

TIGER CLOUD is an independently buildable and deployable cloud control plane inside the TIGER-AI monorepo. TIGER AI remains a separate product/backend and integrates through authenticated, versioned APIs.

## Current capabilities

- FastAPI health and versioned API endpoints.
- Per-tenant bearer authentication resolved from a server-owned token map.
- Tenant-scoped service, deployment and audit-event reads and writes in both repository adapters.
- Cross-tenant resource access and deployment transitions return not-found responses.
- Validated deployment lifecycle: requested → validating → building → deploying → healthy, with failure and rollback paths.
- Repository protocol with an in-memory development adapter and SQLAlchemy durable adapter.
- PostgreSQL support through TIGER_CLOUD_DATABASE_URL; SQLite is used for local persistence tests.
- Alembic migrations for service, deployment and audit-event tables, including tenant ownership columns and forced PostgreSQL row-level security.
- Audit events written in the same transaction as service/deployment mutations and exposed through a tenant-scoped read-only API.

## Run locally

```bash
cd tiger-cloud
python -m venv .venv
. .venv/bin/activate
pip install -e '.[dev]'
export TIGER_CLOUD_TENANT_TOKENS='{"local-dev-token":"local-dev"}'
uvicorn tiger_cloud.app:app --reload
```

Without TIGER_CLOUD_DATABASE_URL, the API uses an in-memory development repository and data resets on restart.

For durable operation, first apply migrations with a separate database-administrator credential:

```bash
export TIGER_CLOUD_DATABASE_URL='postgresql+psycopg://migration_admin:password@host:5432/tiger_cloud'
alembic upgrade head
```

Then provision non-login table ownership, the restricted runtime role, and a separate backup role. Supply both role passwords through a secret manager/environment; do not put them in shell history or source control:

```bash
export PGHOST='db-host'
export PGPORT='5432'
export PGUSER='migration_admin'
export PGPASSWORD='migration-password'
export PGDATABASE='tiger_cloud'
export TIGER_CLOUD_APP_DB_PASSWORD='long-random-app-secret'
export TIGER_CLOUD_BACKUP_DB_PASSWORD='long-random-backup-secret'
psql --no-psqlrc --file scripts/provision_postgres_roles.sql
```

Run the API with the restricted application account:

```bash
export TIGER_CLOUD_DATABASE_URL='postgresql+psycopg://tiger_cloud_app:URL_ENCODED_APP_SECRET@db-host:5432/tiger_cloud'
uvicorn tiger_cloud.app:app --host 0.0.0.0 --port 8001
```

Re-run the role provisioning script after applying migrations that add new tables so the ownership and grants are reconciled.

Configure tenant credentials as a JSON object mapping high-entropy bearer tokens to tenant IDs using the secret environment variable TIGER_CLOUD_TENANT_TOKENS. Never commit real tokens. Tenant identity is derived exclusively from the bearer token; caller-supplied tenant fields are ignored by API create operations.

## API

All management endpoints require a tenant bearer token. If TIGER_CLOUD_TENANT_TOKENS is absent or invalid, management endpoints fail closed with HTTP 503. Invalid credentials receive HTTP 401. The liveness endpoint is public and does not expose service inventory.

- GET /health — liveness.
- GET /api/v1 — API identity/version.
- POST /api/v1/services and GET /api/v1/services — tenant-scoped service registry.
- POST /api/v1/deployments — create a deployment for a service owned by the same tenant.
- POST /api/v1/deployments/{deployment_id}/transitions — tenant-scoped lifecycle transition.
- GET /api/v1/audit-events?limit=100 — tenant-scoped audit events; limit is 1–500.

## Validation

From the repository root:

```bash
cd tiger-cloud
pip install -e '.[dev]'
alembic upgrade head
pytest
```

CI provisions an ephemeral PostgreSQL 16 service, applies Alembic migrations, creates the restricted runtime and separate backup roles, runs SQLite/PostgreSQL security tests, creates a custom-format backup, restores it into a disposable database, validates the restored schema, and builds the independent Docker image. Latest verified run: 36 tests passed, 1 warning; PostgreSQL migrations, tenant/RLS and append-only tests, object-store tests, backup/restore and Docker build passed.

## C3 model engine foundation

The model engine foundation is implemented in `model_manifest.py`, `model_runtime.py`, and `model_cache.py`:

- Model manifests require model identity, revision, license, format, quantization, context length, SHA-256, provenance, CPU/RAM/VRAM requirements, runtime compatibility and capabilities.
- `select_compatible_model` filters by measured available CPU/RAM/VRAM and capability, then selects deterministically.
- `OllamaRuntime` provides asynchronous streaming, bounded generation time, cancellation checks, strict chat-message validation, no redirects and redacted errors. Loopback HTTP is allowed; non-loopback endpoints require HTTPS unless an operator explicitly opts into insecure HTTP.
- `ModelArtifactCache` requires an explicit HTTPS host allowlist, rejects credential/query-bearing URLs and redirects, enforces per-artifact/cache/disk quotas, verifies SHA-256 and declared size, and writes atomically with private permissions.
- Optional environment factories are `ollama_runtime_from_env()` and `model_artifact_cache_from_env()`.

Example model cache configuration:

```bash
export TIGER_CLOUD_MODEL_CACHE_DIR=/var/lib/tiger-cloud/models
export TIGER_CLOUD_MODEL_CACHE_MAX_BYTES=21474836480
export TIGER_CLOUD_MODEL_MAX_ARTIFACT_BYTES=12884901888
export TIGER_CLOUD_MODEL_ALLOWED_HOSTS=huggingface.co,cdn-lfs.huggingface.co
```

The adapter is Ollama-compatible and ready for a separately hosted local model server. The foundation passed 46 tests, 1 warning, PostgreSQL migrations, backup/restore and Docker build in CI runs [48489691382](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48489691382) and [48489701248](https://github.com/maximoinyasi486-bit/TIGER-AI/actions/runs/48489701248). No model weights are included in the repository, no large model has been downloaded, and no live inference host or successful inference request is claimed. A measured host resource profile is required before selecting the actual model.

## Tenant data schema and object storage

The PostgreSQL schema includes tenant-scoped users (external identity subjects; no local passwords), workspaces, tasks, immutable task events, immutable checkpoints, approvals, model registry metadata, services, deployments and audit events. Task/workspace relationships use composite tenant foreign keys, and tenant-owned tables use forced PostgreSQL row-level security.

Object artifacts use the ObjectStore protocol in `tiger_cloud.object_store`:

- Local adapter: private filesystem directories and atomic file writes; development/tests only.
- S3-compatible adapter: install `pip install '.[s3]'`, then configure `TIGER_CLOUD_OBJECT_STORE=s3`, `TIGER_CLOUD_S3_BUCKET`, and optional endpoint/region. Credentials use the standard boto3 provider chain or workload identity, never source code.
- Factory: `object_store_from_env()` builds the configured adapter.

The object-store adapter is implemented and tested as an infrastructure boundary; task/model HTTP upload endpoints and end-to-end artifact workflows are not yet wired to it.

## PostgreSQL backup and restore verification

The backup utility creates a PostgreSQL custom-format dump, verifies that the dump catalogue can be read, writes it atomically with owner-only file permissions, and applies the configured retention period. Credentials are parsed from TIGER_CLOUD_BACKUP_DATABASE_URL and passed to PostgreSQL client tools through environment variables rather than command-line arguments. The dedicated backup role has CREATEDB and BYPASSRLS (but not superuser) so it can read every tenant's rows and create a disposable restore database; keep it separate from the API role.

```bash
export TIGER_CLOUD_BACKUP_DATABASE_URL='postgresql+psycopg://tiger_cloud_backup:password@db-host:5432/tiger_cloud?sslmode=require'
python scripts/backup_postgres.py --directory /secure/encrypted-volume/tiger-cloud --retention-days 14
```

Restore verification restores a selected dump into a uniquely named disposable database, checks the Alembic schema revision and required tables, then drops the disposable database even if verification fails:

```bash
python scripts/verify_postgres_restore.py /secure/encrypted-volume/tiger-cloud/tiger-cloud-YYYYMMDDTHHMMSSZ.dump
```

The restore verifier requires PostgreSQL client tools and the dedicated backup credential allowed to create/drop disposable databases. Run backups on encrypted storage with restricted access; file permissions do not replace encryption at rest. CI exercises backup and restore against its temporary PostgreSQL service. Keep off-host copies and monitor backup age in production.

## Security and current limitations

- No billable cloud resources are provisioned by CI or this code.
- Never expose a host Docker socket or execute untrusted code in the control-plane process. Code execution belongs in a separate disposable sandbox.
- The in-memory adapter is development-only and SQLite is test-only; do not run production multi-worker or multi-instance deployments on either. Use PostgreSQL for durable operation.
- Tenant isolation is enforced at the API authentication boundary, repository query/mutation boundary and PostgreSQL row-level security. The SQL repository sets a transaction-local `app.tenant_id`; requests without this context see no tenant rows. SQLite tests retain explicit tenant predicates and do not emulate PostgreSQL RLS.
- Run migrations with a dedicated schema-owner credential. The runtime application role must not own tables, be a superuser, or have `BYPASSRLS`. Grant it `SELECT`, `INSERT`, and `UPDATE` on service/deployment tables and only `SELECT`/`INSERT` on audit events; do not grant `DELETE`, `TRUNCATE`, DDL, or trigger-management privileges. The application role is still trusted to set its tenant context correctly; custom PostgreSQL settings are not cryptographically bound to the bearer token, so keep database credentials private and use parameterized SQL.
- Audit access is tenant-scoped and read-only through the API; PostgreSQL triggers reject row updates/deletes. The runtime DB role should not own the audit table and must not receive truncate/DDL privileges. External immutable retention is not configured.
- Rate limiting, resource quotas, deployment scheduling/execution, model runtime orchestration, backup/restore drills and production deployment remain incomplete.
