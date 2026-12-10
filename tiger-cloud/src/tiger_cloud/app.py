"""TIGER CLOUD control-plane API."""

import os
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, HTTPException, Query, status
from pydantic import BaseModel, Field

from tiger_cloud import __version__
from tiger_cloud.domain import AuditEventRecord, DeploymentRecord, DeploymentState, NodeRecord, ServiceRecord
from tiger_cloud.registry import InvalidTransition, registry
from tiger_cloud.repository import CloudRepository
from tiger_cloud.security import _role_for_tenant, _tenant_tokens, require_control_admin, require_control_operator, require_control_reader, require_control_token
from tiger_cloud.sql_repository import SqlAlchemyRepository
from tiger_cloud.quotas import QuotaExceededError, validate_quota_configuration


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


class NodeCreate(BaseModel):
    node_id: str = Field(min_length=1, max_length=128)
    hostname: str = Field(min_length=1, max_length=255)
    cpu_cores: int = Field(default=0, ge=0, le=65536)
    memory_mb: int = Field(default=0, ge=0, le=1048576)
    gpu_count: int = Field(default=0, ge=0, le=4096)
    gpu_memory_mb: int = Field(default=0, ge=0, le=1048576)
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
    tenants = _tenant_tokens()
    if not tenants:
        raise HTTPException(status_code=503, detail="control-plane authentication is not configured")
    for tenant_id in tenants:
        _role_for_tenant(tenant_id)
    validate_quota_configuration(list(tenants))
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
    tags=["services"],
)
def register_service(service: ServiceRecord, tenant_id: str = Depends(require_control_operator)) -> ServiceRecord:
    try:
        return repository.register_service(service, tenant_id)
    except QuotaExceededError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get(
    "/api/v1/services",
    response_model=list[ServiceRecord],
    tags=["services"],
)
def list_services(tenant_id: str = Depends(require_control_reader)) -> list[ServiceRecord]:
    return repository.list_services(tenant_id)


@app.put(
    "/api/v1/services/{service_id}",
    response_model=ServiceRecord,
    tags=["services"],
)
def update_service(service_id: str, payload: ServiceUpdate, tenant_id: str = Depends(require_control_operator)) -> ServiceRecord:
    try:
        current = next((item for item in repository.list_services(tenant_id) if item.service_id == service_id), None)
        if current is None:
            raise KeyError("service not found")
        return repository.update_service(service_id, current.model_copy(update=payload.model_dump()), tenant_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post(
    "/api/v1/services/{service_id}/heartbeat",
    response_model=ServiceRecord,
    tags=["services"],
)
def heartbeat_service(service_id: str, tenant_id: str = Depends(require_control_operator)) -> ServiceRecord:
    try:
        return repository.heartbeat_service(service_id, datetime.now(timezone.utc), tenant_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.delete(
    "/api/v1/services/{service_id}",
    response_model=ServiceRecord,
    tags=["services"],
)
def retire_service(service_id: str, tenant_id: str = Depends(require_control_admin)) -> ServiceRecord:
    try:
        return repository.retire_service(service_id, tenant_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc



@app.post(
    "/api/v1/nodes",
    response_model=NodeRecord,
    status_code=status.HTTP_201_CREATED,
    tags=["nodes"],
)
def register_node(payload: NodeCreate, tenant_id: str = Depends(require_control_operator)) -> NodeRecord:
    try:
        return repository.register_node(NodeRecord(**payload.model_dump()), tenant_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get(
    "/api/v1/nodes",
    response_model=list[NodeRecord],
    tags=["nodes"],
)
def list_nodes(
    stale_after_seconds: int = Query(default=90, ge=15, le=3600),
    tenant_id: str = Depends(require_control_reader),
) -> list[NodeRecord]:
    return repository.list_nodes(tenant_id, stale_after_seconds)


@app.post(
    "/api/v1/nodes/{node_id}/heartbeat",
    response_model=NodeRecord,
    tags=["nodes"],
)
def heartbeat_node(node_id: str, tenant_id: str = Depends(require_control_operator)) -> NodeRecord:
    try:
        return repository.heartbeat_node(node_id, datetime.now(timezone.utc), tenant_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post(
    "/api/v1/deployments",
    response_model=DeploymentRecord,
    status_code=status.HTTP_201_CREATED,
    tags=["deployments"],
)
def create_deployment(payload: DeploymentCreate, tenant_id: str = Depends(require_control_operator)) -> DeploymentRecord:
    deployment = DeploymentRecord(**payload.model_dump())
    try:
        return repository.create_deployment(deployment, tenant_id)
    except QuotaExceededError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post(
    "/api/v1/deployments/{deployment_id}/transitions",
    response_model=DeploymentRecord,
    tags=["deployments"],
)
def transition_deployment(deployment_id: str, payload: DeploymentTransition, tenant_id: str = Depends(require_control_operator)) -> DeploymentRecord:
    try:
        return repository.transition(deployment_id, payload.state, tenant_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidTransition as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get(
    "/api/v1/audit-events",
    response_model=list[AuditEventRecord],
    tags=["audit"],
)
def list_audit_events(limit: int = Query(default=100, ge=1, le=500), tenant_id: str = Depends(require_control_reader)) -> list[AuditEventRecord]:
    return repository.list_audit_events(limit=limit, tenant_id=tenant_id)
