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

For durable operation, configure TIGER_CLOUD_DATABASE_URL with a PostgreSQL connection URL and apply migrations before starting the API:

```bash
export TIGER_CLOUD_DATABASE_URL='postgresql+psycopg://user:password@host:5432/tiger_cloud'
alembic upgrade head
uvicorn tiger_cloud.app:app --host 0.0.0.0 --port 8001
```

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

CI provisions an ephemeral PostgreSQL 16 service, applies Alembic migrations, runs the SQLite and PostgreSQL test suites, and builds the independent Docker image.

## Security and current limitations

- No billable cloud resources are provisioned by CI or this code.
- Never expose a host Docker socket or execute untrusted code in the control-plane process. Code execution belongs in a separate disposable sandbox.
- The in-memory adapter is development-only; use PostgreSQL for durable multi-instance operation.
- Tenant isolation is enforced at the API authentication boundary, repository query/mutation boundary and PostgreSQL row-level security. The SQL repository sets a transaction-local `app.tenant_id`; requests without this context see no tenant rows. SQLite tests retain explicit tenant predicates and do not emulate PostgreSQL RLS.
- Run migrations with a dedicated schema-owner credential. The runtime application role must not own tables, be a superuser, or have `BYPASSRLS`. Grant it `SELECT`, `INSERT`, and `UPDATE` on service/deployment tables and only `SELECT`/`INSERT` on audit events; do not grant `DELETE`, `TRUNCATE`, DDL, or trigger-management privileges. The application role is still trusted to set its tenant context correctly; custom PostgreSQL settings are not cryptographically bound to the bearer token, so keep database credentials private and use parameterized SQL.
- Audit access is tenant-scoped and read-only through the API; PostgreSQL triggers reject row updates/deletes. The runtime DB role should not own the audit table and must not receive truncate/DDL privileges. External immutable retention is not configured.
- Rate limiting, resource quotas, deployment scheduling/execution, model runtime orchestration, backup/restore drills and production deployment remain incomplete.
