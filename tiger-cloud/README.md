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
