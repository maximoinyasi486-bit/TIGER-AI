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

## C3 model engine foundation

TIGER CLOUD defines a provider-neutral `ModelRuntime` contract and an OpenAI-compatible adapter for a private llama.cpp server or an Ollama endpoint exposing `/v1/chat/completions`.

Configure `TIGER_CLOUD_MODEL_BASE_URL`, `TIGER_CLOUD_MODEL_ID`, optional secret `TIGER_CLOUD_MODEL_API_KEY`, and bounded `TIGER_CLOUD_MODEL_TIMEOUT_SECONDS` (1–300). Authenticated `GET /api/v1/models/runtime` reports configuration only; `GET /api/v1/models/health` performs a short readiness probe. `POST /api/v1/models/infer` returns a bounded non-streaming response, while `POST /api/v1/models/infer/stream` emits text deltas as SSE and closes the upstream HTTP stream when the client cancels/disconnects. Missing runtime returns 503; inference failures are redacted.

Model manifests record license, revision, format, quantization, context length, SHA-256, minimum RAM/VRAM, runtime and capabilities. The checksum helper hashes model files incrementally. Model selection filters declared resource requirements and capability. `ModelArtifactStore` is a library-only download/cache boundary with exact HTTPS host allowlisting, redirect refusal, per-file and aggregate cache quotas, disk-space checks, streaming checksum verification, atomic no-overwrite installation, and explicit deletion. It is not exposed as an automatic download API. These safeguards do not replace measuring actual memory and throughput.

**C3 is not complete:** no model weights are bundled/downloaded, no inference server is deployed, and no live inference is claimed. The model server must be isolated and its admin interface must not be public. Test a small quantized model on an isolated host before selecting a larger model.


## Isolated self-hosted model stack

A Compose deployment template is provided at the repository root as `compose.tiger-cloud.yml`. It keeps PostgreSQL on an internal data network and the model server on a separate internal model network; the API joins both. Neither PostgreSQL nor the model server publishes a host port. The API binds to loopback by default, so place a separately configured TLS reverse proxy in front of it before remote access.

1. Copy `tiger-cloud/.env.model-stack.example` to the repository-root `.env` and replace every placeholder with strong random secrets. Do not commit `.env`.
2. Pin `TIGER_CLOUD_MODEL_SERVER_IMAGE` to an immutable image digest after verifying the upstream image and command-line flags. The example tag is illustrative, not a production pin.
3. Put a model file that you are licensed to use under the configured model directory, and set its exact filename, model ID, context length, and resource limits. The stack deliberately does not download model weights.
4. Validate configuration with `docker compose --env-file .env --file compose.tiger-cloud.yml config --quiet`.
5. Start the stack with `docker compose --env-file .env --file compose.tiger-cloud.yml up -d --build`; run migrations and role provisioning are ordered before the API starts.
6. Check `GET /health` for API liveness, then run the authenticated live model smoke test: `TIGER_CLOUD_API_URL=http://127.0.0.1:8001 TIGER_CLOUD_BEARER_TOKEN='<tenant-token>' python tiger-cloud/scripts/model_smoke_test.py`. It checks readiness, chat, a coding prompt and SSE streaming; generated code is not executed.

The Compose file sets explicit CPU, memory, PID and read-only filesystem limits, uses internal networks, and does not mount the host Docker socket. The model file is mounted read-only. The example memory/CPU limits are deployment placeholders and must be reduced or increased only after measuring the target host. PostgreSQL data is in a named volume; local object storage is still temporary in this template and must be replaced with durable, backed-up storage before production. Configure a secure off-host backup destination before relying on this stack.

**Deployment has not been performed by CI.** CI validates Compose configuration but does not provision a host, download model weights, start this stack, or prove live inference. Do not treat the template or a green CI run as a live model deployment.
