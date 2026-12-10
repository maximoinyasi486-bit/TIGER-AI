"""Provider-neutral, bounded model runtime contract with an Ollama HTTP adapter.

The adapter never downloads or executes model weights. An operator must provision
the runtime and model separately, then configure its private endpoint explicitly.
"""
from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from pathlib import PurePosixPath
from typing import Protocol

import httpx
from pydantic import BaseModel, ConfigDict, Field, field_validator


class ModelManifest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    model_id: str = Field(min_length=1, max_length=128)
    revision: str = Field(min_length=1, max_length=128)
    license: str = Field(min_length=1, max_length=128)
    model_format: str = Field(min_length=1, max_length=32)
    quantization: str | None = Field(default=None, max_length=32)
    context_length: int = Field(ge=256, le=2_000_000)
    checksum_sha256: str
    required_ram_mb: int = Field(ge=1, le=2_000_000)
    required_vram_mb: int = Field(default=0, ge=0, le=2_000_000)
    runtime: str = Field(min_length=1, max_length=64)
    capabilities: tuple[str, ...] = ()

    @field_validator("checksum_sha256")
    @classmethod
    def valid_sha256(cls, value: str) -> str:
        if not re.fullmatch(r"[0-9a-fA-F]{64}", value):
            raise ValueError("checksum_sha256 must be a 64-character hexadecimal SHA-256")
        return value.lower()


class GenerationRequest(BaseModel):
    model: str = Field(min_length=1, max_length=128)
    prompt: str = Field(min_length=1, max_length=100_000)
    system: str | None = Field(default=None, max_length=20_000)
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    max_tokens: int = Field(default=512, ge=1, le=8192)


class GenerationResult(BaseModel):
    model: str
    response: str
    done: bool = True
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_duration_ns: int | None = None



class RuntimeProbeResult(BaseModel):
    """Sanitized health and API-capability snapshot from the private model server."""

    status: str
    runtime: str
    models: list[str] = Field(default_factory=list)
    capabilities: list[str] = Field(default_factory=list)


class ModelRuntimeError(RuntimeError):
    """Sanitized runtime failure; never includes credentials or raw response bodies."""


class ModelRuntime(Protocol):
    async def create_model(self, model_name: str, model_file_path: str) -> None: ...

    async def create_model(self, model_name: str, model_file_path: str) -> None:
        """Import a verified GGUF file already mounted read-only in the private runtime."""
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", model_name):
            raise ValueError("runtime model name is invalid")
        path = PurePosixPath(model_file_path)
        if not path.is_absolute() or ".." in path.parts or not re.fullmatch(r"/[A-Za-z0-9._/-]+", model_file_path):
            raise ValueError("runtime model path is invalid")
        try:
            async with self._client() as client:
                response = await client.post(
                    "/api/create",
                    json={"name": model_name, "modelfile": f"FROM {path}", "stream": False},
                )
                response.raise_for_status()
                data = response.json()
                if data.get("status") != "success":
                    raise ValueError("runtime model creation was not confirmed")
        except (httpx.HTTPError, ValueError, TypeError, AttributeError) as exc:
            raise ModelRuntimeError("model runtime activation failed") from exc

    async def probe(self) -> RuntimeProbeResult: ...

    async def generate(self, request: GenerationRequest) -> GenerationResult: ...

    def stream(self, request: GenerationRequest) -> AsyncIterator[str]: ...


class OllamaRuntime:
    """Adapter for an already-running Ollama server on a trusted private network."""

    def __init__(
        self,
        base_url: str,
        *,
        timeout_seconds: float = 90.0,
        max_timeout_seconds: float = 180.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not 1.0 <= timeout_seconds <= max_timeout_seconds <= 180.0:
            raise ValueError("runtime timeout must be between 1 and 180 seconds")
        self.base_url = base_url.rstrip("/")
        if not self.base_url.startswith(("http://", "https://")):
            raise ValueError("runtime URL must use HTTP or HTTPS")
        self.timeout = httpx.Timeout(timeout_seconds, connect=min(timeout_seconds, 5.0))
        self.transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.base_url,
            timeout=self.timeout,
            transport=self.transport,
            follow_redirects=False,
            limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
        )

    async def probe(self) -> RuntimeProbeResult:
        """Check the private Ollama process without running a generation request."""
        try:
            async with self._client() as client:
                response = await client.get("/api/tags")
                response.raise_for_status()
                data = response.json()
                raw_models = data.get("models", [])
                if not isinstance(raw_models, list):
                    raise ValueError("invalid model list")
                models = sorted({
                    str(item.get("name") or item.get("model"))
                    for item in raw_models
                    if isinstance(item, dict) and (item.get("name") or item.get("model"))
                })
                return RuntimeProbeResult(
                    status="ready",
                    runtime="ollama",
                    models=models,
                    capabilities=["generate", "stream"],
                )
        except (httpx.HTTPError, ValueError, TypeError, AttributeError) as exc:
            raise ModelRuntimeError("model runtime probe failed") from exc

    @staticmethod
    def _payload(request: GenerationRequest) -> dict:
        options = {"temperature": request.temperature, "num_predict": request.max_tokens}
        payload = {"model": request.model, "prompt": request.prompt, "stream": False, "options": options}
        if request.system:
            payload["system"] = request.system
        return payload

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        try:
            async with self._client() as client:
                response = await client.post("/api/generate", json=self._payload(request))
                response.raise_for_status()
                data = response.json()
                return GenerationResult(
                    model=str(data.get("model") or request.model),
                    response=str(data.get("response") or ""),
                    done=bool(data.get("done", True)),
                    prompt_tokens=data.get("prompt_eval_count"),
                    completion_tokens=data.get("eval_count"),
                    total_duration_ns=data.get("total_duration"),
                )
        except (httpx.HTTPError, ValueError, TypeError, KeyError) as exc:
            raise ModelRuntimeError("model runtime request failed") from exc

    async def stream(self, request: GenerationRequest) -> AsyncIterator[str]:
        payload = self._payload(request)
        payload["stream"] = True
        try:
            async with self._client() as client:
                async with client.stream("POST", "/api/generate", json=payload) as response:
                    response.raise_for_status()
                    async for line in response.aiter_lines():
                        if not line:
                            continue
                        try:
                            event = json.loads(line)
                        except json.JSONDecodeError as exc:
                            raise ModelRuntimeError("model runtime returned an invalid stream event") from exc
                        chunk = event.get("response")
                        if chunk:
                            yield str(chunk)
                        if event.get("done"):
                            break
        except httpx.HTTPError as exc:
            raise ModelRuntimeError("model runtime stream failed") from exc
