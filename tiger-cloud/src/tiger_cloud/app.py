"""TIGER CLOUD control-plane API."""

import os
import tempfile
import hashlib
import secrets
from pathlib import Path
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from tiger_cloud import __version__
from tiger_cloud.domain import AuditEventRecord, DeploymentRecord, DeploymentState, NodeRecord, ObjectRecord, ServiceRecord
from tiger_cloud.registry import InvalidTransition, registry
from tiger_cloud.repository import CloudRepository
from tiger_cloud.security import _role_for_tenant, _tenant_tokens, require_control_admin, require_control_operator, require_control_reader, require_control_token
from tiger_cloud.sql_repository import SqlAlchemyRepository
from tiger_cloud.quotas import QuotaExceededError, validate_quota_configuration
from tiger_cloud.object_storage import ObjectAlreadyExistsError, ObjectIntegrityError, ObjectNotFoundError, S3ObjectStore


database_url = os.getenv("TIGER_CLOUD_DATABASE_URL")
repository: CloudRepository = SqlAlchemyRepository(database_url) if database_url else registry


def _configured_object_store():
    bucket = os.getenv("TIGER_CLOUD_OBJECT_BUCKET")
    if not bucket:
        return None
    return S3ObjectStore(
        bucket=bucket,
        endpoint_url=os.getenv("TIGER_CLOUD_OBJECT_ENDPOINT_URL"),
        region_name=os.getenv("TIGER_CLOUD_OBJECT_REGION"),
        access_key_id=os.getenv("TIGER_CLOUD_OBJECT_ACCESS_KEY_ID"),
        secret_access_key=os.getenv("TIGER_CLOUD_OBJECT_SECRET_ACCESS_KEY"),
    )


object_store = _configured_object_store()

app = FastAPI(
    title="TIGER CLOUD Control Plane",
    version=__version__,
    description="Independent cloud control plane for the TIGER platform.",
)


class ServiceUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    endpoint: str | None = Field(default=None, max_length=2048)
    labels: dict[str, str] = Field(default_factory=dict)


class StoredObjectResponse(BaseModel):
    tenant_id: str
    object_name: str
    revision: str
    sha256: str
    size_bytes: int
    content_type: str


class NodePublicRecord(BaseModel):
    tenant_id: str
    node_id: str
    hostname: str
    status: str
    cpu_cores: int
    memory_mb: int
    gpu_count: int
    gpu_memory_mb: int
    labels: dict[str, str]
    registered_at: datetime
    last_heartbeat: datetime | None


class NodeRegistrationResponse(NodePublicRecord):
    agent_token: str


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




def _stream_and_remove(path: str):
    try:
        with open(path, "rb") as source:
            while chunk := source.read(1024 * 1024):
                yield chunk
    finally:
        Path(path).unlink(missing_ok=True)


@app.put(
    "/api/v1/objects/{object_name:path}",
    response_model=StoredObjectResponse,
    tags=["storage"],
)
async def put_object(
    object_name: str,
    request: Request,
    revision: str = Query(min_length=1, max_length=128),
    tenant_id: str = Depends(require_control_operator),
) -> StoredObjectResponse:
    if object_store is None:
        raise HTTPException(status_code=503, detail="Object storage is not configured")
    try:
        maximum = int(os.getenv("TIGER_CLOUD_MAX_OBJECT_BYTES", str(50 * 1024**3)))
    except ValueError as exc:
        raise HTTPException(status_code=503, detail="Object storage size limit is invalid") from exc
    if maximum < 1:
        raise HTTPException(status_code=503, detail="Object storage size limit is invalid")
    descriptor, path = tempfile.mkstemp(prefix="tiger-cloud-upload-")
    size = 0
    try:
        with os.fdopen(descriptor, "wb") as destination:
            async for chunk in request.stream():
                size += len(chunk)
                if size > maximum:
                    raise HTTPException(status_code=413, detail="Object exceeds configured upload limit")
                destination.write(chunk)
        try:
            record = await run_in_threadpool(
                object_store.put_file_immutable,
                tenant_id=tenant_id, object_name=object_name, revision=revision,
                file_path=path,
                content_type=request.headers.get("content-type", "application/octet-stream"),
            )
        except ObjectAlreadyExistsError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        metadata = ObjectRecord(
            tenant_id=tenant_id, object_name=record.object_name, revision=record.revision,
            sha256=record.sha256, size_bytes=record.size_bytes, content_type=record.content_type,
        )
        try:
            repository.register_object(metadata, tenant_id)
        except QuotaExceededError as exc:
            await run_in_threadpool(object_store.delete, tenant_id=tenant_id, object_name=object_name, revision=revision)
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except ValueError as exc:
            await run_in_threadpool(object_store.delete, tenant_id=tenant_id, object_name=object_name, revision=revision)
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except Exception:
            await run_in_threadpool(object_store.delete, tenant_id=tenant_id, object_name=object_name, revision=revision)
            raise
        return StoredObjectResponse(**record.__dict__)
    finally:
        Path(path).unlink(missing_ok=True)


@app.get(
    "/api/v1/objects/{object_name:path}",
    tags=["storage"],
)
async def get_object(
    object_name: str,
    revision: str = Query(min_length=1, max_length=128),
    tenant_id: str = Depends(require_control_reader),
):
    if object_store is None:
        raise HTTPException(status_code=503, detail="Object storage is not configured")
    metadata = repository.get_object_record(object_name, revision, tenant_id)
    if metadata is None:
        raise HTTPException(status_code=404, detail="Object not found")
    descriptor, path = tempfile.mkstemp(prefix="tiger-cloud-download-")
    os.close(descriptor)
    try:
        record = await run_in_threadpool(
            object_store.get_to_file,
            tenant_id=tenant_id, object_name=object_name, revision=revision,
            destination_path=path,
        )
        if record.sha256 != metadata.sha256 or record.size_bytes != metadata.size_bytes:
            Path(path).unlink(missing_ok=True)
            raise HTTPException(status_code=502, detail="Object metadata does not match stored bytes")
    except ObjectNotFoundError as exc:
        Path(path).unlink(missing_ok=True)
        raise HTTPException(status_code=404, detail="Object not found") from exc
    except ObjectIntegrityError as exc:
        Path(path).unlink(missing_ok=True)
        raise HTTPException(status_code=502, detail="Stored object failed integrity verification") from exc
    except Exception:
        Path(path).unlink(missing_ok=True)
        raise
    return StreamingResponse(
        _stream_and_remove(path),
        media_type=record.content_type,
        headers={
            "Content-Length": str(record.size_bytes),
            "X-Tiger-SHA256": record.sha256,
            "ETag": f'"{record.sha256}"',
        },
    )


@app.delete(
    "/api/v1/objects/{object_name:path}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["storage"],
)
def delete_object(
    object_name: str,
    revision: str = Query(min_length=1, max_length=128),
    tenant_id: str = Depends(require_control_admin),
):
    if object_store is None:
        raise HTTPException(status_code=503, detail="Object storage is not configured")
    metadata = repository.get_object_record(object_name, revision, tenant_id)
    if metadata is None:
        raise HTTPException(status_code=404, detail="Object not found")
    try:
        object_store.delete(tenant_id=tenant_id, object_name=object_name, revision=revision)
        repository.delete_object_record(object_name, revision, tenant_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return None


@app.post(
    "/api/v1/nodes",
    response_model=NodeRegistrationResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["nodes"],
)
def register_node(payload: NodeCreate, tenant_id: str = Depends(require_control_operator)) -> NodeRegistrationResponse:
    try:
        agent_token = secrets.token_urlsafe(32)
        node = NodeRecord(**payload.model_dump(), agent_token_hash=hashlib.sha256(agent_token.encode("utf-8")).hexdigest())
        stored = repository.register_node(node, tenant_id)
        return NodeRegistrationResponse(**stored.model_dump(exclude={"agent_token_hash"}), agent_token=agent_token)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get(
    "/api/v1/nodes",
    response_model=list[NodePublicRecord],
    tags=["nodes"],
)
def list_nodes(
    stale_after_seconds: int = Query(default=90, ge=15, le=3600),
    tenant_id: str = Depends(require_control_reader),
) -> list[NodePublicRecord]:
    return [
        NodePublicRecord(**node.model_dump(exclude={"agent_token_hash"}))
        for node in repository.list_nodes(tenant_id, stale_after_seconds)
    ]


@app.post(
    "/api/v1/nodes/{node_id}/heartbeat",
    response_model=NodePublicRecord,
    tags=["nodes"],
)
def heartbeat_node(
    node_id: str,
    agent_token: str | None = Header(default=None, alias="X-Node-Token"),
    tenant_id: str = Depends(require_control_operator),
) -> NodePublicRecord:
    try:
        node = repository.heartbeat_node(node_id, datetime.now(timezone.utc), tenant_id, agent_token)
        return NodePublicRecord(**node.model_dump(exclude={"agent_token_hash"}))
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
    "/api/v1/audit-events/verify",
    tags=["audit"],
)
def verify_audit_events(tenant_id: str = Depends(require_control_reader)) -> dict[str, object]:
    return {"tenant_id": tenant_id, "valid": repository.verify_audit_chain(tenant_id)}


@app.get(
    "/api/v1/audit-events",
    response_model=list[AuditEventRecord],
    tags=["audit"],
)
def list_audit_events(limit: int = Query(default=100, ge=1, le=500), tenant_id: str = Depends(require_control_reader)) -> list[AuditEventRecord]:
    return repository.list_audit_events(limit=limit, tenant_id=tenant_id)
