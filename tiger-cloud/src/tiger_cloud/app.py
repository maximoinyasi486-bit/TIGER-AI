"""TIGER CLOUD control-plane API."""

import os
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, HTTPException, Query, status
from pydantic import BaseModel, Field

from tiger_cloud import __version__
from tiger_cloud.domain import AuditEventRecord, DeploymentRecord, DeploymentState, ServiceRecord
from tiger_cloud.registry import InvalidTransition, registry
from tiger_cloud.repository import CloudRepository
from tiger_cloud.security import require_control_token
from tiger_cloud.sql_repository import SqlAlchemyRepository


database_url = os.getenv("TIGER_CLOUD_DATABASE_URL")
repository: CloudRepository = SqlAlchemyRepository(database_url) if database_url else registry

app = FastAPI(
    title="TIGER CLOUD Control Plane",
    version=__version__,
    description="Independent cloud control plane for the TIGER platform.",
)


class ServiceUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    endpoint: str | None = Field(default=None, max_length=2048)
    labels: dict[str, str] = Field(default_factory=dict)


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


@app.get("/ready", tags=["operations"])
def readiness() -> dict[str, str]:
    """Readiness checks required configuration and the durable repository."""
    if not os.getenv("TIGER_CLOUD_API_TOKEN"):
        raise HTTPException(status_code=503, detail="control-plane authentication is not configured")
    checker = getattr(repository, "check_ready", None)
    if checker is not None and not checker():
        raise HTTPException(status_code=503, detail="control-plane repository is not ready")
    return {"status": "ready", "service": "tiger-cloud"}


@app.get("/api/v1", tags=["operations"])
def api_root() -> dict[str, str]:
    return {"name": "TIGER CLOUD API", "version": __version__}


@app.post(
    "/api/v1/services",
    response_model=ServiceRecord,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_control_token)],
    tags=["services"],
)
def register_service(service: ServiceRecord) -> ServiceRecord:
    try:
        return repository.register_service(service)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get(
    "/api/v1/services",
    response_model=list[ServiceRecord],
    dependencies=[Depends(require_control_token)],
    tags=["services"],
)
def list_services() -> list[ServiceRecord]:
    return repository.list_services()


@app.put(
    "/api/v1/services/{service_id}",
    response_model=ServiceRecord,
    dependencies=[Depends(require_control_token)],
    tags=["services"],
)
def update_service(service_id: str, payload: ServiceUpdate) -> ServiceRecord:
    try:
        current = next((item for item in repository.list_services() if item.service_id == service_id), None)
        if current is None:
            raise KeyError("service not found")
        return repository.update_service(service_id, current.model_copy(update=payload.model_dump()))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post(
    "/api/v1/services/{service_id}/heartbeat",
    response_model=ServiceRecord,
    dependencies=[Depends(require_control_token)],
    tags=["services"],
)
def heartbeat_service(service_id: str) -> ServiceRecord:
    try:
        return repository.heartbeat_service(service_id, datetime.now(timezone.utc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.delete(
    "/api/v1/services/{service_id}",
    response_model=ServiceRecord,
    dependencies=[Depends(require_control_token)],
    tags=["services"],
)
def retire_service(service_id: str) -> ServiceRecord:
    try:
        return repository.retire_service(service_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post(
    "/api/v1/deployments",
    response_model=DeploymentRecord,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_control_token)],
    tags=["deployments"],
)
def create_deployment(payload: DeploymentCreate) -> DeploymentRecord:
    deployment = DeploymentRecord(**payload.model_dump())
    try:
        return repository.create_deployment(deployment)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post(
    "/api/v1/deployments/{deployment_id}/transitions",
    response_model=DeploymentRecord,
    dependencies=[Depends(require_control_token)],
    tags=["deployments"],
)
def transition_deployment(deployment_id: str, payload: DeploymentTransition) -> DeploymentRecord:
    try:
        return repository.transition(deployment_id, payload.state)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidTransition as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get(
    "/api/v1/audit-events",
    response_model=list[AuditEventRecord],
    dependencies=[Depends(require_control_token)],
    tags=["audit"],
)
def list_audit_events(limit: int = Query(default=100, ge=1, le=500)) -> list[AuditEventRecord]:
    return repository.list_audit_events(limit=limit)
