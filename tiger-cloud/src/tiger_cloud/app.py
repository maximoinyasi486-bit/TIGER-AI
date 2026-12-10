"""TIGER CLOUD control-plane API."""

import json
import os

from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from tiger_cloud import __version__
from tiger_cloud.domain import AuditEventRecord, DeploymentRecord, DeploymentState, ModelRegistryRecord, ServiceRecord
from tiger_cloud.model_engine import InferenceRequest, InferenceResult, ModelRuntimeError, OpenAICompatibleRuntime
from tiger_cloud.registry import InvalidTransition, registry
from tiger_cloud.repository import CloudRepository
from tiger_cloud.security import require_tenant_id
from tiger_cloud.sql_repository import SqlAlchemyRepository

database_url = os.getenv("TIGER_CLOUD_DATABASE_URL")
repository: CloudRepository = SqlAlchemyRepository(database_url) if database_url else registry
model_base_url = os.getenv("TIGER_CLOUD_MODEL_BASE_URL")
model_id = os.getenv("TIGER_CLOUD_MODEL_ID")
model_runtime = (
    OpenAICompatibleRuntime(
        base_url=model_base_url, model_id=model_id,
        api_key=os.getenv("TIGER_CLOUD_MODEL_API_KEY"),
        timeout_seconds=float(os.getenv("TIGER_CLOUD_MODEL_TIMEOUT_SECONDS", "90")),
    )
    if model_base_url and model_id else None
)

app = FastAPI(title="TIGER CLOUD Control Plane", version=__version__,
              description="Independent cloud control plane for the TIGER platform.")


class DeploymentCreate(BaseModel):
    deployment_id: str = Field(min_length=1, max_length=128)
    service_id: str = Field(min_length=1, max_length=128)
    revision: str | None = Field(default=None, max_length=128)


class DeploymentTransition(BaseModel):
    state: DeploymentState


@app.get("/health", tags=["operations"])
def health() -> dict[str, str]:
    """Public liveness endpoint; does not disclose infrastructure details."""
    return {"status": "ok", "service": "tiger-cloud", "version": __version__}


@app.get("/api/v1", tags=["operations"])
def api_root() -> dict[str, str]:
    return {"name": "TIGER CLOUD API", "version": __version__}


@app.post("/api/v1/services", response_model=ServiceRecord, status_code=status.HTTP_201_CREATED, tags=["services"])
def register_service(service: ServiceRecord, tenant_id: str = Depends(require_tenant_id)) -> ServiceRecord:
    try:
        return repository.register_service(service.model_copy(update={"tenant_id": tenant_id}))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/v1/services", response_model=list[ServiceRecord], tags=["services"])
def list_services(tenant_id: str = Depends(require_tenant_id)) -> list[ServiceRecord]:
    return repository.list_services(tenant_id=tenant_id)


@app.post("/api/v1/deployments", response_model=DeploymentRecord, status_code=status.HTTP_201_CREATED, tags=["deployments"])
def create_deployment(payload: DeploymentCreate, tenant_id: str = Depends(require_tenant_id)) -> DeploymentRecord:
    deployment = DeploymentRecord(**payload.model_dump(), tenant_id=tenant_id)
    try:
        return repository.create_deployment(deployment)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/v1/deployments/{deployment_id}/transitions", response_model=DeploymentRecord, tags=["deployments"])
def transition_deployment(deployment_id: str, payload: DeploymentTransition,
                          tenant_id: str = Depends(require_tenant_id)) -> DeploymentRecord:
    try:
        return repository.transition(deployment_id, payload.state, tenant_id=tenant_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidTransition as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/v1/audit-events", response_model=list[AuditEventRecord], tags=["audit"])
def list_audit_events(limit: int = Query(default=100, ge=1, le=500),
                      tenant_id: str = Depends(require_tenant_id)) -> list[AuditEventRecord]:
    return repository.list_audit_events(limit=limit, tenant_id=tenant_id)


@app.post("/api/v1/model-registry", response_model=ModelRegistryRecord, status_code=status.HTTP_201_CREATED, tags=["model-registry"])
def register_model(model: ModelRegistryRecord, tenant_id: str = Depends(require_tenant_id)) -> ModelRegistryRecord:
    try:
        return repository.register_model(model.model_copy(update={"tenant_id": tenant_id}))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/v1/model-registry", response_model=list[ModelRegistryRecord], tags=["model-registry"])
def list_models(tenant_id: str = Depends(require_tenant_id)) -> list[ModelRegistryRecord]:
    return repository.list_models(tenant_id=tenant_id)


@app.get("/api/v1/model-registry/{model_id}", response_model=ModelRegistryRecord, tags=["model-registry"])
def get_model(model_id: str, tenant_id: str = Depends(require_tenant_id)) -> ModelRegistryRecord:
    model = repository.get_model(model_id, tenant_id=tenant_id)
    if model is None:
        raise HTTPException(status_code=404, detail="model not found")
    return model


@app.get("/api/v1/models/runtime", tags=["models"])
def model_runtime_status(tenant_id: str = Depends(require_tenant_id)) -> dict[str, str | bool]:
    del tenant_id
    return {"configured": model_runtime is not None, "provider": "openai-compatible",
            "model_id": model_id or "", "runtime": "external-local-server"}


@app.get("/api/v1/models/health", tags=["models"])
def model_runtime_health(tenant_id: str = Depends(require_tenant_id)) -> dict[str, bool | str]:
    """Probe the private model endpoint with a short timeout and safe output."""
    del tenant_id
    if model_runtime is None:
        return {"configured": False, "reachable": False, "status": "not_configured"}
    reachable = model_runtime.check_health()
    return {
        "configured": True,
        "reachable": reachable,
        "status": "ready" if reachable else "unreachable",
    }


@app.post("/api/v1/models/infer/stream", tags=["models"])
def infer_stream(payload: InferenceRequest, tenant_id: str = Depends(require_tenant_id)) -> StreamingResponse:
    """Stream model text deltas; client disconnect closes the upstream generator."""
    del tenant_id
    if model_runtime is None:
        raise HTTPException(status_code=503, detail="No model runtime is configured")

    def events():
        try:
            for delta in model_runtime.generate_stream(payload):
                yield f"data: {json.dumps({'text': delta}, ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"
        except ModelRuntimeError:
            yield 'event: error\ndata: {"detail":"Model streaming failed"}\n\n'

    return StreamingResponse(
        events(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/api/v1/models/infer", response_model=InferenceResult, tags=["models"])
def infer(payload: InferenceRequest, tenant_id: str = Depends(require_tenant_id)) -> InferenceResult:
    del tenant_id
    if model_runtime is None:
        raise HTTPException(status_code=503, detail="No model runtime is configured")
    try:
        return model_runtime.generate(payload)
    except ModelRuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
