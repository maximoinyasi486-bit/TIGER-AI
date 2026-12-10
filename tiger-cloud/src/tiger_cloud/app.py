"""TIGER CLOUD control-plane API."""

import os
import asyncio
import hashlib
import hmac
import json
import logging
import re
from pathlib import Path
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from tiger_cloud.model_runtime import GenerationRequest, GenerationResult, ModelManifest, ModelRuntimeError, OllamaRuntime, RuntimeProbeResult
from tiger_cloud.model_artifacts import ModelArtifactCache, ModelArtifactError
from tiger_cloud.model_download import AllowlistedModelDownloader, ModelDownloadError
from tiger_cloud.host_capacity import HostCapacityReport, ModelPlacementRequest
from tiger_cloud.host_security import issue_host_credential, hash_host_credential

from tiger_cloud import __version__
from tiger_cloud.domain import AuditEventRecord, DeploymentJobRecord, DeploymentRecord, DeploymentState, ModelRegistryRecord, ServiceRecord
from tiger_cloud.registry import InvalidTransition, registry
from tiger_cloud.repository import CloudRepository
from tiger_cloud.security import require_tenant_id
from tiger_cloud.sql_repository import SqlAlchemyRepository
from tiger_cloud.object_store import ObjectStore, object_store_from_env


database_url = os.getenv("TIGER_CLOUD_DATABASE_URL")
repository: CloudRepository = SqlAlchemyRepository(database_url) if database_url else registry
_model_cache_max_bytes = int(os.getenv("TIGER_CLOUD_MODEL_CACHE_MAX_BYTES", str(20 * 1024**3)))
model_cache = (
    ModelArtifactCache(
        os.environ["TIGER_CLOUD_MODEL_CACHE_DIR"],
        max_bytes=_model_cache_max_bytes,
        max_tenant_bytes=int(os.getenv("TIGER_CLOUD_MODEL_CACHE_TENANT_MAX_BYTES", str(_model_cache_max_bytes))),
    )
    if os.getenv("TIGER_CLOUD_MODEL_CACHE_DIR")
    else None
)
model_runtime = (
    OllamaRuntime(os.environ["TIGER_CLOUD_OLLAMA_URL"], timeout_seconds=float(os.getenv("TIGER_CLOUD_MODEL_TIMEOUT_SECONDS", "90")))
    if os.getenv("TIGER_CLOUD_OLLAMA_URL")
    else None
)
object_store: ObjectStore = object_store_from_env()

logger = logging.getLogger("tiger_cloud.reservation_reaper")
storage_logger = logging.getLogger("tiger_cloud.storage_reconciler")


async def _reservation_reaper_loop() -> None:
    try:
        interval = int(os.getenv("TIGER_CLOUD_RESERVATION_REAPER_INTERVAL_SECONDS", "60"))
    except ValueError:
        interval = 60
    if not 10 <= interval <= 3600:
        interval = 60
    while True:
        await asyncio.sleep(interval)
        expire = getattr(repository, "expire_model_reservations", None)
        if not callable(expire):
            continue
        try:
            token_map = json.loads(os.getenv("TIGER_CLOUD_TENANT_TOKENS", "{}"))
            if not isinstance(token_map, dict):
                raise ValueError("tenant token mapping must be an object")
            tenant_ids = sorted({
                value for value in token_map.values()
                if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", value)
            })
        except (TypeError, ValueError):
            logger.error("reservation reaper skipped: tenant token mapping is invalid")
            continue
        for tenant_id in tenant_ids:
            try:
                count = expire(tenant_id=tenant_id, now=datetime.now(timezone.utc))
                if count:
                    logger.info("expired %s abandoned model reservation(s)", count)
            except Exception:
                logger.exception("reservation reaper failed for one tenant")


async def _storage_reconciler_loop() -> None:
    try:
        interval = int(os.getenv("TIGER_CLOUD_STORAGE_RECONCILE_INTERVAL_SECONDS", "3600"))
    except ValueError:
        interval = 3600
    if not 60 <= interval <= 86400:
        interval = 3600
    while True:
        try:
            token_map = json.loads(os.getenv("TIGER_CLOUD_TENANT_TOKENS", "{}"))
            if not isinstance(token_map, dict):
                raise ValueError("tenant token mapping must be an object")
            tenant_ids = sorted({
                value for value in token_map.values()
                if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", value)
            })
        except (TypeError, ValueError):
            storage_logger.error("storage reconciliation skipped: tenant token mapping is invalid")
            tenant_ids = []
        for tenant_id in tenant_ids:
            try:
                result = await asyncio.to_thread(_reconcile_storage_usage_sync, tenant_id)
                storage_logger.info(
                    "reconciled tenant storage: tenant=%s objects=%s bytes=%s",
                    tenant_id, result["objects_count"], result["used_bytes"],
                )
            except Exception:
                storage_logger.exception("storage reconciliation failed for one tenant")
        await asyncio.sleep(interval)


@asynccontextmanager
async def lifespan(app: FastAPI):
    tasks = []
    if callable(getattr(repository, "expire_model_reservations", None)):
        tasks.append(asyncio.create_task(_reservation_reaper_loop()))
    if all(callable(getattr(repository, name, None)) for name in ("storage_tenant_lock", "set_storage_usage")) and callable(getattr(object_store, "list_objects", None)):
        tasks.append(asyncio.create_task(_storage_reconciler_loop()))
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)


app = FastAPI(
    title="TIGER CLOUD Control Plane",
    version=__version__,
    description="Independent cloud control plane for the TIGER platform.",
    lifespan=lifespan,
)


model_downloader = (
    AllowlistedModelDownloader(
        model_cache,
        allowed_hosts=set(filter(None, os.getenv("TIGER_CLOUD_MODEL_SOURCE_HOSTS", "huggingface.co,cdn-lfs.huggingface.co,cas-bridge.xethub.hf.co").split(","))),
    )
    if model_cache is not None
    else None
)


class ModelAcquireRequest(BaseModel):
    manifest: ModelManifest
    source_url: str = Field(min_length=1, max_length=2048)


class OpenAIChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1, max_length=100_000)


class OpenAIChatCompletionRequest(BaseModel):
    model: str = Field(min_length=1, max_length=128)
    messages: list[OpenAIChatMessage] = Field(min_length=1, max_length=100)
    max_tokens: int = Field(default=512, ge=1, le=8192)
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    stream: bool = False


class DeploymentCreate(BaseModel):
    deployment_id: str = Field(min_length=1, max_length=128)
    service_id: str = Field(min_length=1, max_length=128)
    revision: str | None = Field(default=None, max_length=128)


class DeploymentTransition(BaseModel):
    state: DeploymentState


class DeploymentJobEnqueue(BaseModel):
    payload: dict = Field(default_factory=dict)
    max_attempts: int = Field(default=3, ge=1, le=10)


def require_model_runtime() -> OllamaRuntime:
    if model_runtime is None:
        raise HTTPException(status_code=503, detail="self-hosted model runtime is not configured")
    return model_runtime


def require_model_cache() -> ModelArtifactCache:
    if model_cache is None:
        raise HTTPException(status_code=503, detail="model artifact cache is not configured")
    require_persistent = os.getenv("TIGER_CLOUD_REQUIRE_PERSISTENT_MODEL_STORAGE", "false").strip().lower() in {"1", "true", "yes"}
    if require_persistent and not os.path.ismount(str(model_cache.root)):
        raise HTTPException(status_code=503, detail="model artifact storage is not mounted as a persistent volume")
    return model_cache


def model_reservation_lease_ttl_seconds() -> int:
    try:
        value = int(os.getenv("TIGER_CLOUD_MODEL_RESERVATION_LEASE_SECONDS", "300"))
    except ValueError as exc:
        raise HTTPException(status_code=503, detail="Model reservation lease configuration is invalid") from exc
    if not 30 <= value <= 3600:
        raise HTTPException(status_code=503, detail="Model reservation lease configuration must be 30–3600 seconds")
    return value



class ModelHostEnrollRequest(BaseModel):
    node_id: str = Field(min_length=3, max_length=128, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._-]+$")


class ModelHostEnrollResponse(BaseModel):
    host_id: str
    node_id: str
    credential: str


@app.post("/api/v1/model-hosts/enroll", response_model=ModelHostEnrollResponse, status_code=status.HTTP_201_CREATED, tags=["model-hosts"])
def enroll_model_host(
    payload: ModelHostEnrollRequest,
    request: Request,
    tenant_id: str = Depends(require_tenant_id),
) -> ModelHostEnrollResponse:
    """Operator-gated enrollment; tenant identity comes only from tenant bearer auth."""
    configured_secret = os.getenv("TIGER_CLOUD_HOST_ENROLLMENT_TOKEN", "")
    supplied_secret = request.headers.get("x-host-enrollment-token", "")
    if not configured_secret:
        raise HTTPException(status_code=503, detail="Model host enrollment is not configured")
    if not supplied_secret or not hmac.compare_digest(supplied_secret, configured_secret):
        raise HTTPException(status_code=403, detail="Host enrollment is not authorized")
    register = getattr(repository, "register_model_host", None)
    activate = getattr(repository, "activate_model_host", None)
    if not callable(register) or not callable(activate):
        raise HTTPException(status_code=503, detail="Persistent model host registry is unavailable")
    issued = issue_host_credential()
    host_id = uuid4().hex
    try:
        register(
            host_id=host_id, tenant_id=tenant_id, node_id=payload.node_id,
            credential_hash=issued.token_hash, created_at=datetime.now(timezone.utc),
        )
        if not activate(host_id=host_id, tenant_id=tenant_id):
            raise HTTPException(status_code=503, detail="Model host activation failed")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail="Host is already registered") from exc
    return ModelHostEnrollResponse(host_id=host_id, node_id=payload.node_id, credential=issued.token)


@app.post("/api/v1/model-hosts/heartbeat", tags=["model-hosts"])
def model_host_heartbeat(
    report: HostCapacityReport,
    request: Request,
    tenant_id: str = Depends(require_tenant_id),
) -> dict[str, bool]:
    """Host must present both its private host credential and tenant API identity."""
    supplied = request.headers.get("x-tiger-host-token", "")
    try:
        digest = hash_host_credential(supplied)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail="Invalid host credential") from exc
    record = getattr(repository, "record_model_host_heartbeat", None)
    if not callable(record):
        raise HTTPException(status_code=503, detail="Persistent model host registry is unavailable")
    if not record(tenant_id=tenant_id, credential_hash=digest, report=report):
        raise HTTPException(status_code=401, detail="Host credential is invalid, inactive, or not bound to this node")
    return {"accepted": True}


@app.post("/api/v1/model-hosts/{node_id}/reservations", status_code=status.HTTP_201_CREATED, tags=["model-hosts"])
def reserve_model_host_capacity(
    node_id: str,
    payload: ModelPlacementRequest,
    tenant_id: str = Depends(require_tenant_id),
) -> dict:
    """Reserve capacity only for a model registered to the authenticated tenant."""
    get_model = getattr(repository, "get_model", None)
    reserve = getattr(repository, "reserve_model_capacity", None)
    if not callable(get_model) or not callable(reserve):
        raise HTTPException(status_code=503, detail="Persistent model capacity scheduler is unavailable")
    model = get_model(payload.model_id, tenant_id=tenant_id)
    if model is None:
        raise HTTPException(status_code=404, detail="Registered model not found")
    if model.status not in {"registered", "active", "ready"}:
        raise HTTPException(status_code=409, detail="Model is not eligible for placement")
    if model.required_ram_mb is not None and payload.required_ram_mb < model.required_ram_mb:
        raise HTTPException(status_code=422, detail="Requested RAM is below the model manifest requirement")
    if model.required_vram_mb is not None and payload.required_vram_mb < model.required_vram_mb:
        raise HTTPException(status_code=422, detail="Requested VRAM is below the model manifest requirement")
    if (model.required_vram_mb or 0) > 0 and not payload.require_gpu:
        raise HTTPException(status_code=422, detail="This model requires a GPU")
    lease_ttl_seconds = model_reservation_lease_ttl_seconds()
    reservation_id = uuid4().hex
    now = datetime.now(timezone.utc)
    decision = reserve(
        reservation_id=reservation_id, tenant_id=tenant_id, node_id=node_id,
        request=payload, now=now, lease_ttl_seconds=lease_ttl_seconds,
    )
    if not decision.accepted:
        raise HTTPException(status_code=409, detail={"reasons": decision.reasons})
    return {"reservation_id": reservation_id, **decision.model_dump()}


@app.delete("/api/v1/model-hosts/reservations/{reservation_id}", tags=["model-hosts"])
def release_model_host_capacity(
    reservation_id: str,
    tenant_id: str = Depends(require_tenant_id),
) -> dict[str, bool]:
    release = getattr(repository, "release_model_capacity", None)
    if not callable(release):
        raise HTTPException(status_code=503, detail="Persistent model capacity scheduler is unavailable")
    if not release(tenant_id=tenant_id, reservation_id=reservation_id, now=datetime.now(timezone.utc)):
        raise HTTPException(status_code=404, detail="Active model capacity reservation not found")
    return {"released": True}


@app.post("/api/v1/model-hosts/reservations/{reservation_id}/renew", tags=["model-hosts"])
def renew_model_host_capacity(
    reservation_id: str,
    tenant_id: str = Depends(require_tenant_id),
) -> dict:
    renew = getattr(repository, "renew_model_capacity", None)
    if not callable(renew):
        raise HTTPException(status_code=503, detail="Persistent model capacity scheduler is unavailable")
    lease_ttl_seconds = model_reservation_lease_ttl_seconds()
    expires_at = renew(
        tenant_id=tenant_id, reservation_id=reservation_id,
        now=datetime.now(timezone.utc), lease_ttl_seconds=lease_ttl_seconds,
    )
    if expires_at is None:
        raise HTTPException(status_code=404, detail="Active, unexpired model capacity reservation not found")
    return {"renewed": True, "expires_at": expires_at}


@app.get("/api/v1/model-hosts/reservations", tags=["model-hosts"])
def list_model_host_reservations(tenant_id: str = Depends(require_tenant_id)) -> list[dict]:
    listing = getattr(repository, "list_model_reservations", None)
    if not callable(listing):
        raise HTTPException(status_code=503, detail="Persistent model capacity scheduler is unavailable")
    return listing(tenant_id=tenant_id)


@app.get("/api/v1/model-hosts", tags=["model-hosts"])
def list_model_hosts(tenant_id: str = Depends(require_tenant_id)) -> list[dict]:
    listing = getattr(repository, "list_model_hosts", None)
    if not callable(listing):
        raise HTTPException(status_code=503, detail="Persistent model host registry is unavailable")
    return listing(tenant_id=tenant_id)


class ModelRegisterRequest(BaseModel):
    manifest: ModelManifest
    runtime_model_name: str = Field(min_length=1, max_length=256)


@app.post("/api/v1/models", response_model=ModelRegistryRecord, status_code=status.HTTP_201_CREATED, tags=["models"])
def register_tenant_model(
    payload: ModelRegisterRequest,
    tenant_id: str = Depends(require_tenant_id),
) -> ModelRegistryRecord:
    manifest = payload.manifest
    record = ModelRegistryRecord(
        model_id=manifest.model_id, tenant_id=tenant_id,
        model_name=payload.runtime_model_name, provider=manifest.runtime,
        revision=manifest.revision, license=manifest.license,
        model_format=manifest.model_format, quantization=manifest.quantization,
        context_length=manifest.context_length, checksum_sha256=manifest.checksum_sha256,
        required_ram_mb=manifest.required_ram_mb, required_vram_mb=manifest.required_vram_mb,
        capabilities=list(manifest.capabilities), status="registered",
        created_at=datetime.now(timezone.utc),
    )
    try:
        return repository.register_model(record)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail="model is already registered for this tenant") from exc


@app.post("/api/v1/models/{model_id}/activate", response_model=ModelRegistryRecord, tags=["models"])
async def activate_tenant_model(
    model_id: str,
    tenant_id: str = Depends(require_tenant_id),
    cache: ModelArtifactCache = Depends(require_model_cache),
    runtime: OllamaRuntime = Depends(require_model_runtime),
) -> ModelRegistryRecord:
    model = repository.get_model(model_id, tenant_id=tenant_id)
    if model is None:
        raise HTTPException(status_code=404, detail="model is not registered for this tenant")
    if model.provider.lower() != "ollama" or model.model_format.lower() != "gguf":
        raise HTTPException(status_code=422, detail="only tenant-owned Ollama GGUF models can be activated")
    try:
        host_ram_mb = int(os.getenv("TIGER_CLOUD_MODEL_HOST_RAM_MB", "0"))
        host_vram_mb = int(os.getenv("TIGER_CLOUD_MODEL_HOST_VRAM_MB", "0"))
    except ValueError as exc:
        raise HTTPException(status_code=503, detail="model host resource budget is invalid") from exc
    if host_ram_mb < 1:
        raise HTTPException(status_code=503, detail="measured model host RAM budget is not configured")
    if model.required_ram_mb and model.required_ram_mb > host_ram_mb:
        raise HTTPException(status_code=422, detail="model RAM requirement exceeds the configured host budget")
    if model.required_vram_mb and model.required_vram_mb > host_vram_mb:
        raise HTTPException(status_code=422, detail="model VRAM requirement exceeds the configured host budget")
    if not model.revision or not model.license or not model.checksum_sha256 or not model.required_ram_mb:
        raise HTTPException(status_code=409, detail="model manifest is incomplete")
    manifest = ModelManifest(
        model_id=model.model_id, revision=model.revision, license=model.license,
        model_format=model.model_format, quantization=model.quantization,
        context_length=model.context_length or 4096,
        checksum_sha256=model.checksum_sha256,
        required_ram_mb=model.required_ram_mb, required_vram_mb=model.required_vram_mb or 0,
        runtime=model.provider, capabilities=tuple(model.capabilities),
    )
    try:
        artifact_path = await asyncio.to_thread(cache.verified_path, manifest, tenant_id=tenant_id)
    except ModelArtifactError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    runtime_name = "tiger-" + hashlib.sha256((tenant_id + "\\0" + model.model_id).encode("utf-8")).hexdigest()[:16]
    try:
        await runtime.create_model(runtime_name, str(artifact_path))
    except ModelRuntimeError as exc:
        raise HTTPException(status_code=502, detail="model runtime activation failed") from exc
    activated = model.model_copy(update={"model_name": runtime_name, "status": "ready"})
    try:
        return repository.update_model(activated)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="model is not registered for this tenant") from exc


@app.get("/api/v1/models", response_model=list[ModelRegistryRecord], tags=["models"])
def list_tenant_models(tenant_id: str = Depends(require_tenant_id)) -> list[ModelRegistryRecord]:
    return repository.list_models(tenant_id=tenant_id)


def resolve_tenant_model(model_id: str, tenant_id: str, *, capability: str) -> ModelRegistryRecord:
    model = repository.get_model(model_id, tenant_id=tenant_id)
    if model is None or model.status != "ready":
        raise HTTPException(status_code=404, detail="model is not registered for this tenant")
    if capability not in model.capabilities and "chat" not in model.capabilities:
        raise HTTPException(status_code=403, detail="model does not declare the required capability")
    return model


@app.get("/v1/models", tags=["openai-compatible"])
def list_openai_compatible_models(tenant_id: str = Depends(require_tenant_id)) -> dict:
    ready_models = [model for model in repository.list_models(tenant_id=tenant_id) if model.status == "ready"]
    return {
        "object": "list",
        "data": [
            {
                "id": model.model_id,
                "object": "model",
                "created": int(model.created_at.timestamp()),
                "owned_by": "tiger-cloud",
            }
            for model in ready_models
        ],
    }


@app.post("/v1/chat/completions", tags=["openai-compatible"])
async def openai_compatible_chat_completions(
    payload: OpenAIChatCompletionRequest,
    tenant_id: str = Depends(require_tenant_id),
    runtime: OllamaRuntime = Depends(require_model_runtime),
):
    model = resolve_tenant_model(payload.model, tenant_id, capability="chat")
    await require_loaded_tenant_model(runtime, model)
    system_text = "\n".join(message.content for message in payload.messages if message.role == "system")
    conversation = [message for message in payload.messages if message.role != "system"]
    if not any(message.role == "user" for message in conversation):
        raise HTTPException(status_code=422, detail="at least one user message is required")
    prompt = "\n".join(f"{message.role.upper()}: {message.content}" for message in conversation) + "\nASSISTANT:"
    if len(prompt) > 100_000 or len(system_text) > 20_000:
        raise HTTPException(status_code=413, detail="chat context exceeds the configured request limit")
    generation = GenerationRequest(
        model=model.model_name, prompt=prompt, system=system_text or None,
        temperature=payload.temperature, max_tokens=payload.max_tokens,
    )
    completion_id = "chatcmpl-" + uuid4().hex
    created = int(datetime.now(timezone.utc).timestamp())
    if payload.stream:
        async def events():
            import json
            try:
                async for chunk in runtime.stream(generation):
                    event = {
                        "id": completion_id, "object": "chat.completion.chunk",
                        "created": created, "model": payload.model,
                        "choices": [{"index": 0, "delta": {"content": chunk}, "finish_reason": None}],
                    }
                    yield "data: " + json.dumps(event) + "\n\n"
                final_event = {
                    "id": completion_id, "object": "chat.completion.chunk",
                    "created": created, "model": payload.model,
                    "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                }
                yield "data: " + json.dumps(final_event) + "\n\n"
                yield "data: [DONE]\n\n"
            except ModelRuntimeError:
                yield 'data: {"error":{"message":"model runtime stream failed"}}\n\n'
        return StreamingResponse(events(), media_type="text/event-stream")
    try:
        result = await runtime.generate(generation)
    except ModelRuntimeError as exc:
        raise HTTPException(status_code=502, detail="model runtime request failed") from exc
    usage = None
    if result.prompt_tokens is not None or result.completion_tokens is not None:
        prompt_tokens = result.prompt_tokens or 0
        completion_tokens = result.completion_tokens or 0
        usage = {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        }
    return {
        "id": completion_id,
        "object": "chat.completion",
        "created": created,
        "model": payload.model,
        "choices": [{
            "index": 0,
            "message": {"role": "assistant", "content": result.response},
            "finish_reason": "stop",
        }],
        "usage": usage,
    }


@app.get("/api/v1/models/probe", response_model=RuntimeProbeResult, tags=["models", "operations"])
async def probe_model_runtime(
    tenant_id: str = Depends(require_tenant_id),
    runtime: OllamaRuntime = Depends(require_model_runtime),
) -> RuntimeProbeResult:
    """Authenticated readiness/capability probe; never exposes the runtime URL."""
    try:
        probe = await runtime.probe()
        tenant_models = repository.list_models(tenant_id=tenant_id)
        allowed_names = {item.model_name for item in tenant_models}
        return probe.model_copy(update={"models": [name for name in probe.models if name in allowed_names]})
    except ModelRuntimeError as exc:
        raise HTTPException(status_code=503, detail="model runtime is unavailable") from exc


async def require_loaded_tenant_model(runtime: OllamaRuntime, model: ModelRegistryRecord) -> None:
    """Fail closed unless the tenant's registered model is present in the private runtime."""
    try:
        probe = await runtime.probe()
    except ModelRuntimeError as exc:
        raise HTTPException(status_code=503, detail="model runtime is unavailable") from exc
    if model.model_name not in probe.models:
        raise HTTPException(status_code=503, detail="registered model is not loaded in the model runtime")


@app.post("/api/v1/models/generate", response_model=GenerationResult, tags=["models"])
async def generate_with_model(
    payload: GenerationRequest,
    tenant_id: str = Depends(require_tenant_id),
    runtime: OllamaRuntime = Depends(require_model_runtime),
) -> GenerationResult:
    model = resolve_tenant_model(payload.model, tenant_id, capability="code")
    await require_loaded_tenant_model(runtime, model)
    payload = payload.model_copy(update={"model": model.model_name})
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
    model = resolve_tenant_model(payload.model, tenant_id, capability="code")
    await require_loaded_tenant_model(runtime, model)
    payload = payload.model_copy(update={"model": model.model_name})
    async def events():
        import json
        try:
            async for chunk in runtime.stream(payload):
                yield "data: " + json.dumps({"text": chunk}) + "\n\n"
            yield "event: done\ndata: {}\n\n"
        except ModelRuntimeError:
            yield "event: error\ndata: {\"detail\":\"model runtime stream failed\"}\n\n"
    return StreamingResponse(events(), media_type="text/event-stream")

class ArtifactInstallResult(BaseModel):
    model_id: str
    revision: str
    size_bytes: int
    status: str = "verified_cached"


def require_model_downloader() -> AllowlistedModelDownloader:
    if model_downloader is None:
        raise HTTPException(status_code=503, detail="model artifact cache/downloader is not configured")
    return model_downloader


@app.post("/api/v1/models/acquire", response_model=ArtifactInstallResult, tags=["models"])
async def acquire_model_artifact(
    payload: ModelAcquireRequest,
    tenant_id: str = Depends(require_tenant_id),
    downloader: AllowlistedModelDownloader = Depends(require_model_downloader),
) -> ArtifactInstallResult:
    try:
        size = await downloader.acquire(payload.manifest, payload.source_url, tenant_id=tenant_id)
        return ArtifactInstallResult(model_id=payload.manifest.model_id, revision=payload.manifest.revision, size_bytes=size)
    except ModelDownloadError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

@app.put("/api/v1/models/artifacts/{model_id}/{revision}", response_model=ArtifactInstallResult, tags=["models"])
async def install_model_artifact(
    model_id: str,
    revision: str,
    request: Request,
    tenant_id: str = Depends(require_tenant_id),
    cache: ModelArtifactCache = Depends(require_model_cache),
) -> ArtifactInstallResult:
    manifest_header = request.headers.get("x-model-manifest", "")
    if not manifest_header or len(manifest_header) > 8192:
        raise HTTPException(status_code=400, detail="a bounded X-Model-Manifest header is required")
    try:
        manifest = ModelManifest.model_validate_json(manifest_header)
        if manifest.model_id != model_id or manifest.revision != revision:
            raise HTTPException(status_code=400, detail="artifact identity does not match manifest")
        path = await cache.install(manifest, request.stream(), tenant_id=tenant_id)
        return ArtifactInstallResult(model_id=model_id, revision=revision, size_bytes=path.stat().st_size)
    except ModelArtifactError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid model manifest") from exc


@app.delete("/api/v1/models/artifacts/{model_id}/{revision}", tags=["models"])
async def delete_model_artifact(
    model_id: str,
    revision: str,
    tenant_id: str = Depends(require_tenant_id),
    cache: ModelArtifactCache = Depends(require_model_cache),
) -> dict[str, bool]:
    try:
        return {"deleted": await cache.delete(model_id, revision, tenant_id=tenant_id)}
    except ModelArtifactError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

@app.get("/api/v1/models/artifacts/status", tags=["models"])
def list_model_artifact_status(
    tenant_id: str = Depends(require_tenant_id),
    cache: ModelArtifactCache = Depends(require_model_cache),
) -> dict:
    """Inspect checksum and persistence state for only this tenant's registered models."""
    models = repository.list_models(tenant_id=tenant_id)
    artifacts = []
    for model in models:
        if not all((model.revision, model.license, model.checksum_sha256, model.required_ram_mb)):
            state = {"status": "manifest_incomplete", "size_bytes": 0}
        else:
            manifest = ModelManifest(
                model_id=model.model_id, revision=model.revision, license=model.license,
                model_format=model.model_format, quantization=model.quantization,
                context_length=model.context_length or 4096,
                checksum_sha256=model.checksum_sha256,
                required_ram_mb=model.required_ram_mb, required_vram_mb=model.required_vram_mb or 0,
                runtime=model.provider, capabilities=tuple(model.capabilities),
            )
            state = cache.inspect_artifact(manifest, tenant_id=tenant_id)
        artifacts.append({
            "model_id": model.model_id,
            "revision": model.revision,
            **state,
        })
    return {
        "tenant_used_bytes": cache.usage_bytes(tenant_id=tenant_id),
        "tenant_quota_bytes": cache.max_tenant_bytes,
        "artifacts": artifacts,
    }


def storage_object_limit_bytes() -> int:
    try:
        limit = int(os.getenv("TIGER_CLOUD_OBJECT_MAX_BYTES", str(25 * 1024**2)))
    except ValueError as exc:
        raise HTTPException(status_code=503, detail="Object storage size limit is invalid") from exc
    if limit < 1 or limit > 1024**3:
        raise HTTPException(status_code=503, detail="Object storage size limit must be between 1 byte and 1 GiB")
    return limit


def tenant_storage_quota_bytes() -> int:
    try:
        quota = int(os.getenv("TIGER_CLOUD_TENANT_STORAGE_QUOTA_BYTES", str(10 * 1024**3)))
    except ValueError as exc:
        raise HTTPException(status_code=503, detail="Tenant storage quota configuration is invalid") from exc
    if quota < 1 or quota > 1024**4:
        raise HTTPException(status_code=503, detail="Tenant storage quota must be between 1 byte and 1 TiB")
    return quota


@app.put("/api/v1/storage/objects/{object_key:path}", tags=["storage"])
async def put_storage_object(
    object_key: str,
    request: Request,
    tenant_id: str = Depends(require_tenant_id),
) -> dict:
    """Store an object beneath the authenticated tenant's private namespace."""
    limit = storage_object_limit_bytes()
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > limit:
                raise HTTPException(status_code=413, detail="Object exceeds the configured size limit")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid Content-Length") from exc
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > limit:
            raise HTTPException(status_code=413, detail="Object exceeds the configured size limit")
        body.extend(chunk)
    content_type = request.headers.get("content-type", "application/octet-stream")
    return await asyncio.to_thread(
        _put_storage_object_sync, tenant_id, object_key, bytes(body), content_type,
    )


def _put_storage_object_sync(tenant_id: str, object_key: str, body: bytes, content_type: str) -> dict:
    """Run object accounting and storage mutation under tenant and object locks."""
    reserve = getattr(repository, "reserve_storage_bytes", None)
    release = getattr(repository, "release_storage_bytes", None)
    tenant_lock = getattr(repository, "storage_tenant_lock", None)
    object_lock = getattr(repository, "storage_object_lock", None)
    if not all(callable(method) for method in (reserve, release, tenant_lock, object_lock)):
        raise HTTPException(status_code=503, detail="Durable tenant storage accounting and locking are unavailable")
    scoped_key = tenant_id + "/" + object_key
    with tenant_lock(tenant_id=tenant_id):
        with object_lock(tenant_id=tenant_id, object_key=object_key):
            try:
                previous = object_store.get(scoped_key)
                previous_size = len(previous.body)
            except FileNotFoundError:
                previous_size = 0
            except ValueError as exc:
                raise HTTPException(status_code=400, detail="Invalid object key") from exc
            new_size = len(body)
            delta = new_size - previous_size
            if delta > 0:
                accepted = reserve(
                    tenant_id=tenant_id, delta_bytes=delta,
                    quota_bytes=tenant_storage_quota_bytes(), now=datetime.now(timezone.utc),
                    lock_held=True,
                )
                if not accepted:
                    raise HTTPException(status_code=413, detail="Tenant storage quota exceeded")
            try:
                stored = object_store.put(
                    scoped_key, body, content_type=content_type, metadata={"tenant_id": tenant_id},
                )
            except (TypeError, ValueError) as exc:
                if delta > 0:
                    release(tenant_id=tenant_id, size_bytes=delta, now=datetime.now(timezone.utc), lock_held=True)
                raise HTTPException(status_code=400, detail="Invalid object key or metadata") from exc
            except Exception:
                if delta > 0:
                    release(tenant_id=tenant_id, size_bytes=delta, now=datetime.now(timezone.utc), lock_held=True)
                raise
            if delta < 0:
                release(tenant_id=tenant_id, size_bytes=-delta, now=datetime.now(timezone.utc), lock_held=True)
            return {"key": object_key, "size_bytes": len(stored.body), "content_type": stored.content_type}



@app.get("/api/v1/storage/objects/{object_key:path}", tags=["storage"])
async def get_storage_object(
    object_key: str,
    tenant_id: str = Depends(require_tenant_id),
) -> Response:
    """Read only objects within the authenticated tenant's namespace."""
    try:
        stored = await asyncio.to_thread(object_store.get, tenant_id + "/" + object_key)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Object not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid object key") from exc
    return Response(
        content=stored.body,
        media_type=stored.content_type,
        headers={"Cache-Control": "private, no-store", "X-Tiger-Object-Key": object_key},
    )


@app.delete("/api/v1/storage/objects/{object_key:path}", tags=["storage"])
async def delete_storage_object(
    object_key: str,
    tenant_id: str = Depends(require_tenant_id),
) -> dict[str, bool]:
    """Delete only objects within the authenticated tenant's namespace."""
    return await asyncio.to_thread(_delete_storage_object_sync, tenant_id, object_key)


def _delete_storage_object_sync(tenant_id: str, object_key: str) -> dict[str, bool]:
    tenant_lock = getattr(repository, "storage_tenant_lock", None)
    object_lock = getattr(repository, "storage_object_lock", None)
    release = getattr(repository, "release_storage_bytes", None)
    if not callable(tenant_lock) or not callable(object_lock) or not callable(release):
        raise HTTPException(status_code=503, detail="Durable tenant storage accounting and locking are unavailable")
    scoped_key = tenant_id + "/" + object_key
    with tenant_lock(tenant_id=tenant_id):
        with object_lock(tenant_id=tenant_id, object_key=object_key):
            try:
                stored = object_store.get(scoped_key)
                object_store.delete(scoped_key)
                release(tenant_id=tenant_id, size_bytes=len(stored.body), now=datetime.now(timezone.utc), lock_held=True)
            except FileNotFoundError as exc:
                raise HTTPException(status_code=404, detail="Object not found") from exc
            except ValueError as exc:
                raise HTTPException(status_code=400, detail="Invalid object key") from exc
    return {"deleted": True}



@app.get("/api/v1/storage/objects", tags=["storage"])
def list_storage_objects(
    prefix: str = Query(default="", max_length=900),
    limit: int = Query(default=100, ge=1, le=500),
    cursor: str | None = Query(default=None, max_length=2048),
    tenant_id: str = Depends(require_tenant_id),
) -> dict:
    """List only the authenticated tenant's objects using bounded pagination."""
    listing = getattr(object_store, "list_objects", None)
    if not callable(listing):
        raise HTTPException(status_code=503, detail="Object listing is unavailable")
    scoped_prefix = tenant_id + "/" + prefix
    try:
        items, next_cursor = listing(scoped_prefix, limit=limit, continuation_token=cursor)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid object prefix or cursor") from exc
    tenant_prefix = tenant_id + "/"
    return {
        "items": [
            {
                "key": item.key[len(tenant_prefix):],
                "size_bytes": item.size_bytes,
                "last_modified": item.last_modified,
            }
            for item in items if item.key.startswith(tenant_prefix)
        ],
        "next_cursor": next_cursor,
    }


def _reconcile_storage_usage_sync(tenant_id: str) -> dict:
    """Rebuild one tenant's quota counter from a stable, locked object inventory."""
    tenant_lock = getattr(repository, "storage_tenant_lock", None)
    setter = getattr(repository, "set_storage_usage", None)
    listing = getattr(object_store, "list_objects", None)
    if not all(callable(method) for method in (tenant_lock, setter, listing)):
        raise RuntimeError("durable storage reconciliation is unavailable")
    prefix = tenant_id + "/"
    total_bytes = 0
    object_count = 0
    cursor = None
    seen_cursors = set()
    with tenant_lock(tenant_id=tenant_id):
        while True:
            items, cursor = listing(prefix, limit=500, continuation_token=cursor)
            for item in items:
                if item.key.startswith(prefix):
                    total_bytes += item.size_bytes
                    object_count += 1
            if total_bytes > (2**63 - 1):
                raise ValueError("tenant storage inventory exceeds 64-bit accounting capacity")
            if cursor is None:
                break
            if cursor in seen_cursors:
                raise ValueError("object store returned a repeated pagination cursor")
            seen_cursors.add(cursor)
        setter(
            tenant_id=tenant_id, used_bytes=total_bytes,
            now=datetime.now(timezone.utc), lock_held=True,
        )
    return {"objects_count": object_count, "used_bytes": total_bytes}


@app.post("/api/v1/storage/reconcile", tags=["storage"])
def reconcile_storage_usage(tenant_id: str = Depends(require_tenant_id)) -> dict:
    """Rebuild the tenant quota counter from object inventory while mutations are locked."""
    try:
        result = _reconcile_storage_usage_sync(tenant_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail="Durable storage reconciliation is unavailable") from exc
    except ValueError as exc:
        raise HTTPException(status_code=503, detail="Storage inventory could not be reconciled") from exc
    quota = tenant_storage_quota_bytes()
    return {
        "reconciled": True,
        **result,
        "quota_bytes": quota,
        "quota_exceeded": result["used_bytes"] > quota,
    }


@app.get("/api/v1/storage/usage", tags=["storage"])
def get_storage_usage(tenant_id: str = Depends(require_tenant_id)) -> dict:
    getter = getattr(repository, "get_storage_usage", None)
    if not callable(getter):
        raise HTTPException(status_code=503, detail="Durable tenant storage accounting is unavailable")
    return {
        "used_bytes": getter(tenant_id=tenant_id),
        "quota_bytes": tenant_storage_quota_bytes(),
    }


@app.get("/dashboard", include_in_schema=False)
def cloud_dashboard() -> FileResponse:
    """Serve the responsive TIGER CLOUD control-center UI."""
    dashboard = Path(__file__).parent / "static" / "dashboard.html"
    return FileResponse(dashboard, media_type="text/html; charset=utf-8")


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


@app.get("/api/v1/deployments", response_model=list[DeploymentRecord], tags=["deployments"])
def list_deployments(tenant_id: str = Depends(require_tenant_id)) -> list[DeploymentRecord]:
    listing = getattr(repository, "list_deployments", None)
    if not callable(listing):
        raise HTTPException(status_code=503, detail="Persistent deployment listing is unavailable")
    return listing(tenant_id=tenant_id)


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
    "/api/v1/deployments/{deployment_id}/jobs",
    response_model=DeploymentJobRecord,
    status_code=status.HTTP_201_CREATED,
    tags=["deployment-jobs"],
)
def enqueue_deployment_job(
    deployment_id: str,
    payload: DeploymentJobEnqueue,
    tenant_id: str = Depends(require_tenant_id),
) -> DeploymentJobRecord:
    enqueue = getattr(repository, "enqueue_deployment_job", None)
    if not callable(enqueue):
        raise HTTPException(status_code=503, detail="Durable deployment job queue is unavailable")
    try:
        return enqueue(
            tenant_id=tenant_id, deployment_id=deployment_id, job_id=uuid4().hex,
            now=datetime.now(timezone.utc), payload=payload.payload,
            max_attempts=payload.max_attempts,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Deployment not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/v1/deployment-artifacts/{artifact_sha256}/attestations", tags=["deployment-artifacts"])
def list_deployment_artifact_attestations(
    artifact_sha256: str,
    limit: int = Query(default=100, ge=1, le=500),
    tenant_id: str = Depends(require_tenant_id),
) -> list[dict]:
    """List immutable attestations for one digest within the authenticated tenant."""
    if not re.fullmatch(r"[a-f0-9]{64}", artifact_sha256):
        raise HTTPException(status_code=422, detail="Artifact SHA-256 must be 64 lowercase hexadecimal characters")
    listing = getattr(repository, "list_artifact_attestations", None)
    if not callable(listing):
        raise HTTPException(status_code=503, detail="Durable artifact attestation registry is unavailable")
    return listing(tenant_id=tenant_id, artifact_sha256=artifact_sha256, limit=limit)


@app.get("/api/v1/deployment-jobs", response_model=list[DeploymentJobRecord], tags=["deployment-jobs"])
def list_deployment_jobs(
    limit: int = Query(default=100, ge=1, le=500),
    tenant_id: str = Depends(require_tenant_id),
) -> list[DeploymentJobRecord]:
    listing = getattr(repository, "list_deployment_jobs", None)
    if not callable(listing):
        raise HTTPException(status_code=503, detail="Durable deployment job queue is unavailable")
    return listing(tenant_id=tenant_id, limit=limit)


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
