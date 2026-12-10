"""TIGER CLOUD control-plane API."""

import os

from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from tiger_cloud.model_runtime import GenerationRequest, GenerationResult, ModelRuntimeError, OllamaRuntime

from tiger_cloud import __version__
from tiger_cloud.domain import AuditEventRecord, DeploymentRecord, DeploymentState, ServiceRecord
from tiger_cloud.registry import InvalidTransition, registry
from tiger_cloud.repository import CloudRepository
from tiger_cloud.security import require_tenant_id
from tiger_cloud.sql_repository import SqlAlchemyRepository


database_url = os.getenv("TIGER_CLOUD_DATABASE_URL")
repository: CloudRepository = SqlAlchemyRepository(database_url) if database_url else registry
model_runtime = (\n    OllamaRuntime(os.environ["TIGER_CLOUD_OLLAMA_URL"], timeout_seconds=float(os.getenv("TIGER_CLOUD_MODEL_TIMEOUT_SECONDS", "90")))\n    if os.getenv("TIGER_CLOUD_OLLAMA_URL")\n    else None\n)

app = FastAPI(
    title="TIGER CLOUD Control Plane",
    version=__version__,
    description="Independent cloud control plane for the TIGER platform.",
)


class DeploymentCreate(BaseModel):
    deployment_id: str = Field(min_length=1, max_length=128)
    service_id: str = Field(min_length=1, max_length=128)
    revision: str | None = Field(default=None, max_length=128)


class DeploymentTransition(BaseModel):
    state: DeploymentState


def require_model_runtime() -> OllamaRuntime:
    if model_runtime is None:
        raise HTTPException(status_code=503, detail="self-hosted model runtime is not configured")
    return model_runtime


@app.post("/api/v1/models/generate", response_model=GenerationResult, tags=["models"])
async def generate_with_model(
    payload: GenerationRequest,
    tenant_id: str = Depends(require_tenant_id),
    runtime: OllamaRuntime = Depends(require_model_runtime),
) -> GenerationResult:
    del tenant_id
    try:
        return await runtime.generate(payload)
    except ModelRuntimeError as exc:
        raise HTTPException(status_code=502, detail="model runtime request failed") from exc


@app.post("/api/v1/models/stream", tags=["models"])
async def stream_with_model(
    payload: GenerationRequest,
    tenant_id: str = Depends(require_tenant_id),
    runtime: OllamaRuntime = Depends(require_model_runtime),
) -> StreamingResponse:
    del tenant_id
    async def events():
        import json
        try:
            async for chunk in runtime.stream(payload):
                yield "data: " + json.dumps({"text": chunk}) + "\n\n"
            yield "event: done\ndata: {}\n\n"
        except ModelRuntimeError:
            yield "event: error\ndata: {\"detail\":\"model runtime stream failed\"}\n\n"
    return StreamingResponse(events(), media_type="text/event-stream")

@app.get("/health", tags=["operations"])
def health() -> dict[str, str]:
    """Public liveness endpoint; does not disclose infrastructure details."""
    return {"status": "ok", "service": "tiger-cloud", "version": __version__}


@app.get("/api/v1", tags=["operations"])
def api_root() -> dict[str, str]:
    return {"name": "TIGER CLOUD API", "version": __version__}


@app.post(
    "/api/v1/services",
    response_model=ServiceRecord,
    status_code=status.HTTP_201_CREATED,
    tags=["services"],
)
def register_service(service: ServiceRecord, tenant_id: str = Depends(require_tenant_id)) -> ServiceRecord:
    try:
        scoped_service = service.model_copy(update={"tenant_id": tenant_id})
        return repository.register_service(scoped_service)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/v1/services", response_model=list[ServiceRecord], tags=["services"])
def list_services(tenant_id: str = Depends(require_tenant_id)) -> list[ServiceRecord]:
    return repository.list_services(tenant_id=tenant_id)


@app.post(
    "/api/v1/deployments",
    response_model=DeploymentRecord,
    status_code=status.HTTP_201_CREATED,
    tags=["deployments"],
)
def create_deployment(
    payload: DeploymentCreate,
    tenant_id: str = Depends(require_tenant_id),
) -> DeploymentRecord:
    deployment = DeploymentRecord(**payload.model_dump(), tenant_id=tenant_id)
    try:
        return repository.create_deployment(deployment)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post(
    "/api/v1/deployments/{deployment_id}/transitions",
    response_model=DeploymentRecord,
    tags=["deployments"],
)
def transition_deployment(
    deployment_id: str,
    payload: DeploymentTransition,
    tenant_id: str = Depends(require_tenant_id),
) -> DeploymentRecord:
    try:
        return repository.transition(deployment_id, payload.state, tenant_id=tenant_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidTransition as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/v1/audit-events", response_model=list[AuditEventRecord], tags=["audit"])
def list_audit_events(
    limit: int = Query(default=100, ge=1, le=500),
    tenant_id: str = Depends(require_tenant_id),
) -> list[AuditEventRecord]:
    return repository.list_audit_events(limit=limit, tenant_id=tenant_id)
