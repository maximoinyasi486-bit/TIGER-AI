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
- Audit access is authenticated and read-only. Tenant identity derives from tenant credentials; SQL queries are tenant-filtered and PostgreSQL RLS is enabled/forced for services, deployments and audit events. PostgreSQL CI tests exercise cross-tenant read/write denial.
- Database-level audit tamper resistance, rate limiting, resource quotas, deployment scheduling/execution, model runtime orchestration, backup/restore drills and production deployment remain incomplete.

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
quota enforcement, lifecycle/retention policy, retry/resume orchestration for interrupted
large-artifact transfers, and a real restart/redeploy plus backup/restore drill. The adapter
has a tested streaming multipart-upload primitive with abort-on-failure; this does not yet
provide durable resumable sessions or automatic retry orchestration. Tenant prefixes are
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


### Tenant-scoped control-plane credentials

For multiple tenants, configure `TIGER_CLOUD_TENANT_TOKENS` as a JSON object mapping
tenant IDs to one token or an array of active/overlap tokens:

```json
{
  "tenant-a": ["tenant-a-current-token", "tenant-a-previous-token"],
  "tenant-b": "tenant-b-current-token"
}
```

Each authenticated request receives its tenant identity from the matched secret; clients
cannot choose a tenant by sending a request field or header. Service, deployment and
audit-event reads/writes are filtered by that identity, and cross-tenant deployment
references are rejected. Legacy `TIGER_CLOUD_API_TOKEN` plus
`TIGER_CLOUD_API_PREVIOUS_TOKENS` remains available for a single `default` tenant.
Do not configure the same token for more than one tenant. Store values in a secret
manager and never commit real credentials.

Migration `0003_tenant_scope` backfills existing rows to the `default` tenant before
enforcing non-null tenant ownership. Migration `0004_tenant_rls` adds PostgreSQL row-level
security policies for the core control-plane tables; PostgreSQL CI includes role-based
cross-tenant read/write denial tests. Independent authorization review, production
application-role verification and tenant-aware object-store IAM policy remain required.


### PostgreSQL row-level tenant isolation

Migration `0004_tenant_rls` enables and forces PostgreSQL row-level security on
services, deployments and audit events. The SQL repository sets transaction-local
`app.tenant_id` from the authenticated token identity before each tenant-scoped
transaction/read. Missing tenant context matches no rows. Use a dedicated, non-superuser
application database role; PostgreSQL superusers and roles with `BYPASSRLS` can bypass
row-level security. The API must never connect as a superuser. The RLS policy is
defense-in-depth alongside explicit tenant filters in repository queries.


### Large model artifact uploads

`S3ObjectStore.put_file_immutable(..., file_path=...)` streams large files using
S3 multipart upload instead of loading the complete model into application memory.
It calculates SHA-256 in a streaming pre-pass, stores tenant/revision/checksum metadata,
uses conditional multipart completion to preserve immutable revisions, enforces the
S3 10,000-part and part-size limits, and aborts incomplete uploads on failure. Small
files use the existing conditional single-request upload path. The destination bucket,
IAM policy, network retry/resume orchestration and production transfer verification
remain deployment-specific acceptance gates.


### Tenant RBAC roles

Set `TIGER_CLOUD_TENANT_ROLES` to a JSON object mapping tenant IDs to one of
`owner`, `admin`, `operator` or `viewer`. If omitted, a tenant retains the legacy
`admin` role for backwards compatibility. Viewers can read services/audit events;
operators can register/update services, send heartbeats and manage deployments;
admins/owners can also retire services. Unknown roles fail closed with HTTP 503 and
unauthorized actions return HTTP 403. Configure roles deliberately before issuing
tenant credentials; production should move role assignments to a durable identity
store with auditable administration.


### Tenant quotas and admission

Configure `TIGER_CLOUD_TENANT_QUOTAS` as JSON, for example:

```json
{
  "tenant-a": {
    "max_services": 10,
    "max_deployments": 30,
    "max_active_deployments": 5,
    "max_storage_bytes": 10737418240
  }
}
```

Unset limits are unlimited. Service/deployment admission checks run inside repository
transactions; PostgreSQL uses a tenant-scoped advisory transaction lock so concurrent
create requests cannot race past the configured count limits. Quota exhaustion returns
HTTP 429. Invalid quota configuration makes readiness fail closed. These are tenant
object-count limits, not measured CPU/GPU/memory reservations; node resource scheduling
and capacity admission remain separate work.


### Compute node inventory API

- `POST /api/v1/nodes` registers a tenant-owned node with hostname and reported CPU,
  RAM, GPU count and GPU memory.
- `GET /api/v1/nodes?stale_after_seconds=90` lists only the authenticated tenant's
  nodes and derives a `stale` status when its last heartbeat exceeds the threshold.
- `POST /api/v1/nodes/{node_id}/heartbeat` records a heartbeat and returns the node to
  `online`.

Node registration and heartbeat currently use tenant operator credentials. A production
node agent must use per-node credentials/mTLS, signed hardware reports, replay protection,
automated stale-node alerts and safe draining/eviction. Reported hardware values are
inventory claims, not independently verified measurements or proof of a live GPU host.


### Tenant-authenticated object storage API

Configure `TIGER_CLOUD_OBJECT_BUCKET` and optional S3-compatible endpoint/region/credential
variables (`TIGER_CLOUD_OBJECT_ENDPOINT_URL`, `TIGER_CLOUD_OBJECT_REGION`,
`TIGER_CLOUD_OBJECT_ACCESS_KEY_ID`, `TIGER_CLOUD_OBJECT_SECRET_ACCESS_KEY`). The API
then exposes:

- `PUT /api/v1/objects/{object_name}?revision={immutable_revision}` — streams the raw
  request body to a temporary file, then uploads with single-request or multipart S3
  storage. Operator role required.
- `GET /api/v1/objects/{object_name}?revision={immutable_revision}` — streams a
  downloaded object only after tenant/revision metadata and SHA-256 have been verified.
  Reader role required.
- `DELETE /api/v1/objects/{object_name}?revision={immutable_revision}` — removes a
  revision. Admin/owner role required.

All object keys are derived from the authenticated tenant, not a client-supplied tenant
parameter. If the bucket is not configured, these endpoints return HTTP 503. Upload
size is bounded by `TIGER_CLOUD_MAX_OBJECT_BYTES` (default 50 GiB). Production still
requires a real bucket, least-privilege IAM/bucket policies, encryption/key management,
lifecycle/retention, network retry/resume and live durability testing.


The backup module also provides `prune_postgres_backups(..., retention_days=...)`.
It lists only the selected tenant's backup prefix and defaults to a dry run; object
deletion requires the explicit `confirm_delete=True` flag. The caller must schedule it
with protected credentials and alert on failures. This is a retention primitive, not
an installed production scheduler.


### Audit integrity and append-only behavior

Each audit event now carries a monotonic per-tenant sequence number and a SHA-256 hash linked to the preceding event for the same tenant. The sequence, not wall-clock time, defines chain order, so delayed heartbeat timestamps do not fork the chain. `GET /api/v1/audit-events/verify` verifies the authenticated tenant's chain.
Migration `0007_audit_hash_chain` backfills prior events, adds hash columns and installs
a PostgreSQL trigger that rejects UPDATE/DELETE operations on the audit table. SQL
mutations serialize per tenant while appending events to avoid concurrent chain forks.

This is tamper-evidence and database-level append-only protection, not protection
against a PostgreSQL superuser or a compromised database host. Production hardening
should periodically anchor chain heads outside the database and protect signing/
verification material independently.


### Scheduled backup operations

The repository includes an operator CLI that a protected scheduler can invoke:

```bash
# Create a PostgreSQL custom-format dump, upload to S3, and verify SHA-256 metadata.
python -m tiger_cloud.backup_ops backup

# Dry-run retention report (safe default).
python -m tiger_cloud.backup_ops prune --retention-days 30

# Destructive retention requires an explicit operator flag.
python -m tiger_cloud.backup_ops prune --retention-days 30 --delete-expired
```

Required secret/environment values are `TIGER_CLOUD_DATABASE_URL`,
`TIGER_CLOUD_BACKUP_BUCKET`, and `TIGER_CLOUD_BACKUP_TENANT_ID`.
S3 credentials and endpoint configuration use the existing
`TIGER_CLOUD_OBJECT_*` settings or the runtime's standard AWS credential chain.
The CLI does not create a schedule or provision a bucket. Configure a protected
cron/Render job only after setting secrets, least-privilege IAM, backup retention
approval, alerts, and an isolated restore target. Keep prune in dry-run mode until
the retention policy and recovery obligations have been reviewed.


New node registrations return a random `agent_token` exactly once. TIGER CLOUD stores
only its SHA-256 hash; the plaintext token is excluded from node list and heartbeat
responses. Heartbeat requests for token-protected nodes must include
`X-Node-Token` in addition to the tenant operator credential. Invalid or missing
node tokens are indistinguishable from unknown nodes (HTTP 404). Provision the token
directly to the node agent through a secure channel and rotate/re-register nodes if it
is lost; do not place it in logs or source control.


### Scheduled backup maintenance container

A dedicated `Dockerfile.backup` image installs PostgreSQL client tools and exposes the
`tiger-cloud-maintenance` command. Configure `TIGER_CLOUD_DATABASE_URL`,
`TIGER_CLOUD_BACKUP_BUCKET` (or `TIGER_CLOUD_OBJECT_BUCKET`) and the S3 credential/
endpoint environment variables through a secret manager. Example invocations:

```sh
tiger-cloud-maintenance backup --tenant-id tenant-a
tiger-cloud-maintenance prune-backups --tenant-id tenant-a --retention-days 30
tiger-cloud-maintenance prune-backups --tenant-id tenant-a --retention-days 30 --confirm-delete
```

Retention is a dry run unless `--confirm-delete` is explicitly supplied. The image is
built in CI. A protected external scheduler/cron service must invoke these commands,
capture exit status, and alert on failures; this repository does not provision or
activate a scheduler automatically.


Object uploads are also registered in the tenant-scoped PostgreSQL object metadata
catalog (migrations `0009_object_metadata` and `0010_object_rls`). The catalog records
revision, SHA-256, byte size and content type; PostgreSQL RLS protects the catalog.
`max_storage_bytes` in `TIGER_CLOUD_TENANT_QUOTAS` limits a tenant's total registered
object bytes. Quota admission is serialized in PostgreSQL, and a rejected upload is
removed from object storage. Downloads require a matching catalog record and compare
the stored bytes against both S3 checksum metadata and the PostgreSQL catalog.
