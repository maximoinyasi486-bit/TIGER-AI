# TIGER CLOUD

TIGER CLOUD is an independently buildable and deployable project inside the TIGER-AI monorepo. It owns cloud infrastructure concerns; TIGER AI remains a separate product/backend.

## Responsibilities
- Cloud control-plane API and service registry.
- Deployment lifecycle and resource policy (incrementally implemented).
- Model-serving orchestration interfaces (model runtime is a separate compute service).
- Infrastructure health, auditability and operational configuration.

## Independence
- Own Python package, dependencies, tests, Dockerfile and environment configuration.
- Can be built from this directory: `docker build -t tiger-cloud:dev -f tiger-cloud/Dockerfile .`
- Can be run locally: `cd tiger-cloud && python -m venv .venv && . .venv/bin/activate && pip install -e '.[dev]' && uvicorn tiger_cloud.app:app --reload`
- Exposes a versioned API under `/api/v1`.
- Integrates with TIGER AI over authenticated HTTP contracts; it does not import TIGER AI internals.

## Current implementation status
The first increment provides a health endpoint and typed service/deployment domain contracts. The service registry is intentionally in-memory in this initial scaffold; it is NOT production persistence or a completed deployment engine. PostgreSQL, auth, durable registry, scheduler, model runtime orchestration and deployment execution are future milestones.

## Safety
The control plane must never expose a host Docker socket or execute untrusted code. Code execution belongs in a separate disposable sandbox service. No billable cloud resources are provisioned by this project.


## Control-plane API (phase C1 increment)

The service registry and deployment lifecycle endpoints are now implemented with an in-memory development adapter:

- `POST /api/v1/services` — register a service.
- `GET /api/v1/services` — list registered services.
- `POST /api/v1/deployments` — create a deployment record for a registered service.
- `POST /api/v1/deployments/{deployment_id}/transitions` — advance through validated lifecycle states.\n- `GET /api/v1/audit-events?limit=100` — read recent append-only service/deployment audit events (limit 1–500).

All management endpoints require `Authorization: Bearer <token>`. Set `TIGER_CLOUD_API_TOKEN` in the runtime secret configuration. If the token is absent, management endpoints fail closed with HTTP 503. Liveness remains public and does not disclose service inventory.

Allowed normal progression: requested → validating → building → deploying → healthy. A deployment can fail from pre-terminal states; a healthy deployment can be rolled back. Invalid transitions are rejected.

**Important:** when `TIGER_CLOUD_DATABASE_URL` is unset, the API uses the in-memory development adapter and data resets on restart. For durable operation, configure PostgreSQL and run migrations. Tenant-scoped audit visibility, rate limiting, resource quotas and the real deployment executor remain pending. Audit events are appended in the same database transaction as each service/deployment mutation; the API exposes read-only access.
