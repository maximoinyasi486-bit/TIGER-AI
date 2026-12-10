# TIGER CLOUD

TIGER CLOUD is an independently buildable and deployable cloud control plane inside the TIGER-AI monorepo. TIGER AI remains a separate product/backend and integrates through authenticated, versioned APIs.

## Current capabilities

- FastAPI health and versioned API endpoints.
- Bearer-token protected service and deployment management.
- Validated deployment lifecycle: requested → validating → building → deploying → healthy, with failure and rollback paths.
- Repository protocol with an in-memory development adapter and SQLAlchemy durable adapter.
- PostgreSQL support through `TIGER_CLOUD_DATABASE_URL`; SQLite is used for local persistence tests.
- Alembic migrations for service, deployment and audit-event tables plus persisted service heartbeat timestamps.
- Audit events written in the same transaction as service/deployment mutations and exposed through a read-only API.
- Dedicated CI runs PostgreSQL migrations, pytest (including PostgreSQL integration), and Docker image build.

## Run locally

```bash
cd tiger-cloud
python -m venv .venv
. .venv/bin/activate
pip install -e '.[dev]'
export TIGER_CLOUD_API_TOKEN='replace-with-a-long-random-secret'
uvicorn tiger_cloud.app:app --reload
```

Without `TIGER_CLOUD_DATABASE_URL`, the API uses an in-memory development repository and data resets on restart.

For durable operation, configure `TIGER_CLOUD_DATABASE_URL` with a PostgreSQL connection URL and apply migrations before starting the API:

```bash
export TIGER_CLOUD_DATABASE_URL='postgresql+psycopg://user:password@host:5432/tiger_cloud'
alembic upgrade head
uvicorn tiger_cloud.app:app --host 0.0.0.0 --port 8001
```

## API

All management endpoints require `Authorization: Bearer <token>`. If `TIGER_CLOUD_API_TOKEN` is absent, management endpoints fail closed with HTTP 503. The liveness endpoint is public and does not expose service inventory.

- `GET /health` — liveness.
- `GET /api/v1` — API identity/version.
- `POST /api/v1/services`, `GET /api/v1/services`, `PUT /api/v1/services/{service_id}` and `DELETE /api/v1/services/{service_id}` — service registry lifecycle.\n- `POST /api/v1/services/{service_id}/heartbeat` — authenticated, persisted and audited service heartbeat.
- `POST /api/v1/deployments` — create a deployment record.
- `POST /api/v1/deployments/{deployment_id}/transitions` — validated lifecycle transition.
- `GET /api/v1/audit-events?limit=100` — recent audit events; limit is 1–500.

## Validation

From the repository root:

```bash
cd tiger-cloud
pip install -e '.[dev]'
alembic upgrade head
pytest
```

The CI workflow provisions an ephemeral PostgreSQL 16 service, applies Alembic migrations, runs the SQLite and PostgreSQL test suites, and builds the independent Docker image.

## Security and current limitations

- No billable cloud resources are provisioned by CI or this code.
- Never expose a host Docker socket or execute untrusted code in the control-plane process. Code execution belongs in a separate disposable sandbox.
- The in-memory adapter is development-only; use PostgreSQL for durable multi-instance operation.
- Audit access is authenticated and read-only through the API; tenant-scoped visibility and database-level tamper protection are not yet implemented.
- Tenant ownership, rate limiting, resource quotas, deployment scheduling/execution, model runtime orchestration, backup/restore drills and production deployment remain incomplete.

## Durable object storage adapter

The S3-compatible adapter is available as `tiger_cloud.object_storage.S3ObjectStore`.
It supports AWS S3 and MinIO-compatible endpoints, tenant-prefixed keys, immutable
revision paths, SHA-256 metadata/checksum verification on read, and explicit deletion.
A revision is not overwritten once present. Configure the bucket and credentials
through the deployment secret manager; do not commit credentials.

Example (configure credentials using the standard AWS environment variables):

```python
from tiger_cloud.object_storage import S3ObjectStore

store = S3ObjectStore(
    bucket="tiger-model-artifacts",
    endpoint_url="https://s3.example.internal",  # omit for AWS S3
    region_name="us-east-1",
)
stored = store.put_immutable(
    tenant_id="workspace-123",
    object_name="models/qwen2.5-coder",
    revision="sha256-<verified-revision>",
    data=model_bytes,
)
assert store.get(
    tenant_id=stored.tenant_id,
    object_name=stored.object_name,
    revision=stored.revision,
) == model_bytes
```

This adapter is a storage primitive, not proof of a deployed object-store service.
Production acceptance still requires bucket policy/IAM isolation, encryption at rest,
quota enforcement, lifecycle/retention policy, multipart/resumable transfer for large
artifacts, and a real restart/redeploy plus backup/restore drill. Tenant prefixes are
not a substitute for authenticated tenant authorization at the API boundary.


## PostgreSQL backup and restore primitives

`tiger_cloud.backup` provides opt-in PostgreSQL custom-format backups to an S3-compatible
bucket and a checksum-verified restore path. The backup command uses `pg_dump`, stores
the artifact under `database-backups/{tenant}/`, requests S3 server-side AES-256
encryption, records SHA-256 metadata and verifies the uploaded metadata. Credentials
are read through libpq environment variables and are not placed in command arguments.

Restore verifies the declared checksum metadata and the downloaded file before invoking
`pg_restore`. Because `pg_restore --clean --if-exists` replaces objects in the target
database, the caller must explicitly pass `confirm_destructive_restore=True` after
checking the target. Do not expose this operation to ordinary tenant API credentials.

These are tested operational primitives, not an automated production backup service.
Production readiness still requires a scheduler, retention policy, separate backup
credentials, bucket versioning/object lock where required, encryption-key management,
restore drills against an isolated PostgreSQL instance, RPO/RTO measurements, alerting,
and proof of backups surviving infrastructure loss.


### Bearer token rotation

Set `TIGER_CLOUD_API_TOKEN` to the new long random secret. During a planned rotation,
set `TIGER_CLOUD_API_PREVIOUS_TOKENS` to a JSON array of still-valid previous secrets,
for example `["old-secret"]`. Deploy clients with the new token, then remove the old
secret from the previous-token list. Invalid rotation configuration fails closed.
Keep both variables in a secret manager; never commit actual values.
