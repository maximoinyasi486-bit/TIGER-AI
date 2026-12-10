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

## Deployment isolation status

The deployment queue has a supervised worker execution contract with bounded leases. The worker remains disabled as a standalone process until a reviewed isolated executor is available. The sandbox policy and mandatory runtime acceptance gates are documented in [TIGER CLOUD build sandbox contract](../TIGER_CLOUD_BUILD_SANDBOX.md). No arbitrary repository code is executed by the API process.

## Web control center

A responsive TIGER CLOUD dashboard is served at `/dashboard` by the same FastAPI application. It includes a collapsible three-line navigation menu, grouped sections for Overview, AI Models, GPU & Servers, Deployments & Jobs, Storage, Monitoring, Tenants & Security, and Settings.

The browser asks for a tenant bearer token and keeps it only in the current browser session. The live Overview, AI Models and GPU & Servers views read tenant-scoped model-host and model-registry APIs. Sections whose production APIs are not yet implemented are explicitly marked as pending integration; the UI does not fabricate storage, deployment, monitoring or GPU capacity values.

For local access, start the API as described above and open `http://127.0.0.1:8001/dashboard`.

## API

All management endpoints require a tenant bearer token. If TIGER_CLOUD_TENANT_TOKENS is absent or invalid, management endpoints fail closed with HTTP 503. Invalid credentials receive HTTP 401. The liveness endpoint is public and does not expose service inventory.

- GET /health — liveness.
- GET /api/v1 — API identity/version.
- POST /api/v1/services and GET /api/v1/services — tenant-scoped service registry.
- POST /api/v1/deployments — create a deployment for a service owned by the same tenant.
- POST /api/v1/deployments/{deployment_id}/transitions — tenant-scoped lifecycle transition.
- GET /api/v1/audit-events?limit=100 — tenant-scoped audit events; limit is 1–500.
- PUT /api/v1/storage/objects/{object_key} — stream an object into the authenticated tenant's namespace; default maximum object size is 25 MiB (`TIGER_CLOUD_OBJECT_MAX_BYTES`).
- GET /api/v1/storage/objects/{object_key} — read only the authenticated tenant's object; responses are private and non-cacheable.
- DELETE /api/v1/storage/objects/{object_key} — delete only the authenticated tenant's object.

## Validation

From the repository root:

```bash
cd tiger-cloud
pip install -e '.[dev]'
alembic upgrade head
pytest
```

CI provisions an ephemeral PostgreSQL 16 service, applies Alembic migrations, creates the restricted runtime and separate backup roles, runs SQLite/PostgreSQL security tests, creates a custom-format backup, restores it into a disposable database, validates the restored schema, and builds the independent Docker image. Latest verified run: 36 tests passed, 1 warning; PostgreSQL migrations, tenant/RLS and append-only tests, object-store tests, backup/restore and Docker build passed.

## Tenant data schema and object storage

The PostgreSQL schema includes tenant-scoped users (external identity subjects; no local passwords), workspaces, tasks, immutable task events, immutable checkpoints, approvals, model registry metadata, services, deployments and audit events. Task/workspace relationships use composite tenant foreign keys, and tenant-owned tables use forced PostgreSQL row-level security.

Object artifacts use the ObjectStore protocol in `tiger_cloud.object_store`:

- Local adapter: private filesystem directories and atomic file writes; development/tests only.
- S3-compatible adapter: install `pip install '.[s3]'`, then configure `TIGER_CLOUD_OBJECT_STORE=s3`, `TIGER_CLOUD_S3_BUCKET`, and optional endpoint/region. Credentials use the standard boto3 provider chain or workload identity, never source code.
- Factory: `object_store_from_env()` builds the configured adapter.

Tenant-scoped object HTTP endpoints are now wired to the ObjectStore adapter. The API prefixes every key with the authenticated tenant ID, enforces a streamed per-object upload limit, and returns 404 for objects outside the caller's namespace. The self-hosted Compose stack mounts a separate persistent `tiger_cloud_objects` volume at `/var/lib/tiger-cloud/objects`. The default local adapter is self-hosted filesystem storage; the S3-compatible adapter remains an optional backend. Per-tenant storage quota accounting and paginated object inventory are implemented. The dashboard displays the tenant inventory with a Load more control. Lifecycle/retention policies and a background reconciliation process are still pending.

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

## Tenant object storage quota

Object uploads are tenant-scoped and accounted in PostgreSQL before the object is written. The default tenant quota is 10 GiB and can be changed with `TIGER_CLOUD_TENANT_STORAGE_QUOTA_BYTES` (1 byte–1 TiB). The per-object streaming cap remains controlled separately by `TIGER_CLOUD_OBJECT_MAX_BYTES` (default 25 MiB).

- `GET /api/v1/storage/usage` reports the authenticated tenant's accounted bytes and configured quota.
- `PUT /api/v1/storage/objects/{key}` reserves the positive size delta under a tenant-scoped PostgreSQL transaction lock and rejects uploads that exceed quota with HTTP 413. Replacing an existing object accounts only the size difference.
- `DELETE /api/v1/storage/objects/{key}` releases the object's accounted bytes.
- `POST /api/v1/storage/reconcile` paginates the authenticated tenant's inventory and resets the durable usage counter to the exact sum while holding the same tenant-wide advisory lock used by uploads and deletes. It reports the object count and whether existing usage exceeds quota; it never deletes objects.
- The dashboard Storage page displays the API-reported tenant usage and quota. Model artifact cache, Ollama weights and PostgreSQL data use separate volumes and are not included in this object-store quota.

The durable SQL repository and PostgreSQL migration are required for uploads; the in-memory development adapter does not provide storage accounting and the API fails closed with HTTP 503 when it is unavailable. A PostgreSQL transaction-scoped advisory lock serializes read/modify/write operations for the same tenant object across API workers, while tenant-scoped quota reservations serialize aggregate quota accounting. A process or host crash between the database reservation and object-store write, or between object deletion and usage release, can still leave counter drift. A tenant-authenticated reconciliation endpoint and dashboard control are available to repair the counter manually. The API also reconciles configured tenants immediately at startup and periodically (default every hour) using `TIGER_CLOUD_STORAGE_RECONCILE_INTERVAL_SECONDS` (60–86,400 seconds); only tenant IDs in the server-owned token map are scanned. The object inventory API supports bounded pagination on both local and S3-compatible adapters. The inventory returns keys, sizes and modification timestamps only; it does not expose object contents. Storage counters use 64-bit integers. Lifecycle/retention rules and per-tenant quota administration are not yet implemented.

## Security and current limitations

- No billable cloud resources are provisioned by CI or this code.
- Never expose a host Docker socket or execute untrusted code in the control-plane process. Code execution belongs in a separate disposable sandbox.
- The in-memory adapter is development-only and SQLite is test-only; do not run production multi-worker or multi-instance deployments on either. Use PostgreSQL for durable operation.
- Tenant isolation is enforced at the API authentication boundary, repository query/mutation boundary and PostgreSQL row-level security. The SQL repository sets a transaction-local `app.tenant_id`; requests without this context see no tenant rows. SQLite tests retain explicit tenant predicates and do not emulate PostgreSQL RLS.
- Run migrations with a dedicated schema-owner credential. The runtime application role must not own tables, be a superuser, or have `BYPASSRLS`. Grant it `SELECT`, `INSERT`, and `UPDATE` on service/deployment tables and only `SELECT`/`INSERT` on audit events; do not grant `DELETE`, `TRUNCATE`, DDL, or trigger-management privileges. The application role is still trusted to set its tenant context correctly; custom PostgreSQL settings are not cryptographically bound to the bearer token, so keep database credentials private and use parameterized SQL.
- Audit access is tenant-scoped and read-only through the API; PostgreSQL triggers reject row updates/deletes. The runtime DB role should not own the audit table and must not receive truncate/DDL privileges. External immutable retention is not configured.
- Rate limiting, compute/GPU quotas, deployment scheduling/execution, model runtime orchestration, backup/restore drills and production deployment remain incomplete.

## C3 model runtime (first adapter)

The model engine is provider-neutral. The initial adapter speaks to an already-running, operator-managed Ollama service over a private HTTP(S) endpoint. It does not download weights, start arbitrary model processes, or bundle model weights into the API container.

Set:
- `TIGER_CLOUD_OLLAMA_URL` to the private Ollama URL (unset disables inference routes).
- `TIGER_CLOUD_MODEL_TIMEOUT_SECONDS` to a bounded request timeout (1–180 seconds).

Authenticated endpoints:
- `POST /api/v1/models/generate` — bounded generation request and normalized usage result.
- `POST /api/v1/models/stream` — Server-Sent Events response; client disconnect cancels the upstream request.

Example request body:
```json
{"model":"qwen-coder","prompt":"Write a Python function to add two numbers.","temperature":0.2,"max_tokens":256}
```

Model manifests require a pinned revision, explicit license, format, SHA-256 checksum, context length, runtime and estimated RAM/VRAM. These are declarations, not proof that the model artifact was downloaded or verified. Before enabling a model, independently verify its upstream license and checksum, then measure peak RAM, VRAM, disk use, cold-start and tokens/second on the actual host. Start with a small quantized model; do not assume a free CPU web host can run a large model. The inference adapter is CI-tested with a deterministic mock transport; no live Ollama host or live inference is claimed.

### Model artifact cache

Set `TIGER_CLOUD_MODEL_CACHE_DIR` to a private persistent directory and `TIGER_CLOUD_MODEL_CACHE_MAX_BYTES` to the total cache quota. If unset, artifact endpoints return 503. The authenticated tenant-scoped API accepts raw artifact bytes with a JSON `X-Model-Manifest` header:

- `PUT /api/v1/models/artifacts/{model_id}/{revision}` — streams bytes into a temporary file, enforces the total disk quota, verifies the manifest SHA-256 and atomically installs the artifact with private file permissions.
- `DELETE /api/v1/models/artifacts/{model_id}/{revision}` — explicitly deletes only the authenticated tenant's artifact.

The cache does not fetch URLs or follow redirects. A trusted acquisition layer must provide the byte stream; this keeps arbitrary URL fetching and SSRF out of the public control plane. Cache files are tenant-namespaced. The cache is local-volume storage, not S3; persistence and quota sizing must be configured on the host.

- `POST /api/v1/models/acquire` — authenticated acquisition from an HTTPS source whose hostname is in `TIGER_CLOUD_MODEL_SOURCE_HOSTS`. Every redirect is validated against the same allowlist; credentials, non-HTTPS URLs, nonstandard ports and unlisted hosts are rejected. The downloaded stream is checked against the pinned manifest SHA-256 and cache quota before atomic installation. This is not a license oracle: operators must verify the upstream model license and provenance before approving a manifest.


## Durable deployment job queue (C10 foundation)

- `POST /api/v1/deployments/{deployment_id}/jobs` enqueues a tenant-owned deployment job.
- `GET /api/v1/deployment-jobs?limit=100` lists only the authenticated tenant's jobs.
- PostgreSQL migration `0012_deployment_jobs` adds tenant RLS, a composite deployment/tenant foreign key, bounded attempt counts and lease fields.
- The SQL repository supports atomic worker claims with `FOR UPDATE SKIP LOCKED`, expiring leases, lease renewal, fenced completion and bounded retry attempts.
- CI tests cover tenant isolation, invalid ownership, lease fencing, retry exhaustion and concurrent PostgreSQL worker claims.
- **Not a completed hosting engine:** no build executor, container launcher, isolated build sandbox, health-gated activation, rollback controller or production worker process is claimed. The queue is a durable scheduling foundation only.
