"""Provider-neutral model inference contract and OpenAI-compatible local runtime."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path
from typing import Iterator, Protocol
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, Field, field_validator


class ModelManifest(BaseModel):
    model_id: str = Field(min_length=1, max_length=128)
    revision: str | None = Field(default=None, max_length=128)
    license: str = Field(min_length=1, max_length=128)
    model_format: str = Field(default="gguf", min_length=1, max_length=32)
    quantization: str | None = Field(default=None, max_length=32)
    context_length: int = Field(ge=256, le=1_000_000)
    checksum_sha256: str
    minimum_ram_mb: int = Field(ge=256)
    minimum_vram_mb: int = Field(default=0, ge=0)
    runtime: str = Field(default="llama.cpp", min_length=1, max_length=64)
    capabilities: list[str] = Field(default_factory=list)

    @field_validator("checksum_sha256")
    @classmethod
    def valid_sha256(cls, value: str) -> str:
        value = value.lower()
        if len(value) != 64 or any(char not in "0123456789abcdef" for char in value):
            raise ValueError("checksum_sha256 must be a 64-character hexadecimal SHA-256")
        return value


def verify_model_checksum(path: str, expected_sha256: str, chunk_size: int = 1024 * 1024) -> bool:
    """Hash a model artifact incrementally; never load multi-GB weights into RAM."""
    digest = hashlib.sha256()
    with open(path, "rb") as artifact:
        for chunk in iter(lambda: artifact.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest() == expected_sha256.lower()


def select_compatible_model(
    manifests: list[ModelManifest], *, available_ram_mb: int, available_vram_mb: int,
    capability: str | None = None,
) -> list[ModelManifest]:
    """Return compatible models, preferring lower RAM requirements."""
    compatible = [
        item for item in manifests
        if item.minimum_ram_mb <= available_ram_mb
        and item.minimum_vram_mb <= available_vram_mb
        and (capability is None or capability in item.capabilities)
    ]
    return sorted(compatible, key=lambda item: (item.minimum_ram_mb, item.minimum_vram_mb, item.model_id))


class InferenceRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=32_000)
    system_prompt: str | None = Field(default=None, max_length=4_000)
    max_tokens: int = Field(default=512, ge=1, le=4_096)
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)


class InferenceResult(BaseModel):
    model_id: str
    text: str
    latency_ms: int
    finish_reason: str | None = None


class ModelRuntime(Protocol):
    def generate(self, request: InferenceRequest) -> InferenceResult: ...
    def generate_stream(self, request: InferenceRequest) -> Iterator[str]: ...


class ModelRuntimeError(RuntimeError):
    """Safe-to-return inference failure; never contains credentials or raw response bodies."""


class OpenAICompatibleRuntime:
    """Adapter for llama.cpp server, Ollama's OpenAI-compatible endpoint, or similar."""

    def __init__(
        self, *, base_url: str, model_id: str, api_key: str | None = None,
        timeout_seconds: float = 90.0, client: httpx.Client | None = None,
    ) -> None:
        if not base_url.startswith("http://") and not base_url.startswith("https://"):
            raise ValueError("Model base URL must use HTTP or HTTPS")
        if not model_id or len(model_id) > 128:
            raise ValueError("A valid model_id is required")
        if not 1 <= timeout_seconds <= 300:
            raise ValueError("timeout_seconds must be between 1 and 300")
        self.model_id = model_id
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._timeout = timeout_seconds
        self._client = client

    def check_health(self) -> bool:
        """Check the configured server without returning provider response details."""
        headers = {"Authorization": f"Bearer {self._api_key}"} if self._api_key else {}
        try:
            if self._client is not None:
                response = self._client.get(
                    f"{self._base_url}/v1/models", headers=headers,
                    timeout=min(self._timeout, 5.0),
                )
            else:
                with httpx.Client(timeout=min(self._timeout, 5.0)) as client:
                    response = client.get(f"{self._base_url}/v1/models", headers=headers)
            response.raise_for_status()
            return True
        except httpx.HTTPError:
            return False

    def generate_stream(self, request: InferenceRequest) -> Iterator[str]:
        """Yield text deltas; closing the generator closes the upstream HTTP stream."""
        messages = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        messages.append({"role": "user", "content": request.prompt})
        headers = {"Authorization": f"Bearer {self._api_key}"} if self._api_key else {}
        payload = {
            "model": self.model_id, "messages": messages,
            "max_tokens": request.max_tokens, "temperature": request.temperature,
            "stream": True,
        }
        try:
            if self._client is not None:
                with self._client.stream(
                    "POST", f"{self._base_url}/v1/chat/completions",
                    json=payload, headers=headers, timeout=self._timeout,
                ) as response:
                    yield from self._read_stream(response)
            else:
                with httpx.Client(timeout=self._timeout) as client:
                    with client.stream(
                        "POST", f"{self._base_url}/v1/chat/completions",
                        json=payload, headers=headers,
                    ) as response:
                        yield from self._read_stream(response)
        except ModelRuntimeError:
            raise
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
            raise ModelRuntimeError("Model streaming failed; check runtime health and configuration") from None

    @staticmethod
    def _read_stream(response):
        response.raise_for_status()
        for line in response.iter_lines():
            if not line or not line.startswith("data:"):
                continue
            raw = line[5:].strip()
            if raw == "[DONE]":
                return
            try:
                event = json.loads(raw)
                delta = event["choices"][0].get("delta", {})
                content = delta.get("content")
                if content is not None:
                    if not isinstance(content, str):
                        raise ModelRuntimeError("Model returned an invalid stream chunk")
                    if content:
                        yield content
            except ModelRuntimeError:
                raise
            except (ValueError, KeyError, IndexError, TypeError):
                raise ModelRuntimeError("Model returned an invalid stream response") from None

    def generate(self, request: InferenceRequest) -> InferenceResult:
        messages = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        messages.append({"role": "user", "content": request.prompt})
        headers = {"Authorization": f"Bearer {self._api_key}"} if self._api_key else {}
        payload = {
            "model": self.model_id,
            "messages": messages,
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
            "stream": False,
        }
        started = time.monotonic()
        try:
            if self._client is not None:
                response = self._client.post(
                    f"{self._base_url}/v1/chat/completions", json=payload,
                    headers=headers, timeout=self._timeout,
                )
            else:
                with httpx.Client(timeout=self._timeout) as client:
                    response = client.post(
                        f"{self._base_url}/v1/chat/completions", json=payload, headers=headers,
                    )
            response.raise_for_status()
            data = response.json()
            text = data["choices"][0]["message"]["content"]
            if not isinstance(text, str) or not text.strip():
                raise ModelRuntimeError("Model returned an empty response")
            finish_reason = data["choices"][0].get("finish_reason")
            return InferenceResult(
                model_id=self.model_id, text=text,
                latency_ms=max(0, int((time.monotonic() - started) * 1000)),
                finish_reason=finish_reason if isinstance(finish_reason, str) else None,
            )
        except ModelRuntimeError:
            raise
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
            raise ModelRuntimeError("Model inference failed; check runtime health and configuration") from None



class ModelArtifactError(RuntimeError):
    """Safe model artifact lifecycle error."""


class ModelArtifactStore:
    """Bounded, checksum-verified model cache with an exact HTTPS host allowlist."""

    def __init__(
        self, root: str, *, allowed_hosts: set[str], max_artifact_bytes: int,
        max_cache_bytes: int | None = None, client: httpx.Client | None = None,
    ) -> None:
        if max_artifact_bytes < 1:
            raise ValueError("max_artifact_bytes must be positive")
        cache_limit = max_cache_bytes if max_cache_bytes is not None else max_artifact_bytes
        if cache_limit < max_artifact_bytes:
            raise ValueError("max_cache_bytes cannot be smaller than max_artifact_bytes")
        normalized = {host.lower().rstrip(".") for host in allowed_hosts}
        if not normalized or any(not host or "/" in host or ":" in host for host in normalized):
            raise ValueError("At least one valid exact download host is required")
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.allowed_hosts = normalized
        self.max_artifact_bytes = max_artifact_bytes
        self.max_cache_bytes = cache_limit
        self._client = client

    @staticmethod
    def _safe_model_key(model_id: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", model_id):
            raise ModelArtifactError("Invalid model artifact identifier")
        return model_id

    def _validate_url(self, url: str) -> None:
        try:
            parsed = urlsplit(url)
            host = (parsed.hostname or "").lower().rstrip(".")
            port = parsed.port
        except ValueError:
            raise ModelArtifactError("Model download URL is not permitted") from None
        if (
            parsed.scheme != "https" or host not in self.allowed_hosts
            or parsed.username or parsed.password or port not in (None, 443)
            or parsed.fragment
        ):
            raise ModelArtifactError("Model download URL is not permitted")

    def download(
        self, *, model_id: str, url: str, expected_sha256: str,
    ) -> Path:
        key = self._safe_model_key(model_id)
        self._validate_url(url)
        if not re.fullmatch(r"[0-9a-fA-F]{64}", expected_sha256):
            raise ModelArtifactError("Invalid model checksum")
        destination = self.root / f"{key}.model"
        if destination.exists() or destination.is_symlink():
            raise ModelArtifactError("Model artifact already exists; delete it explicitly first")
        temporary_path = None
        try:
            stream_context = (
                self._client.stream("GET", url, follow_redirects=False, timeout=60.0)
                if self._client is not None
                else httpx.stream("GET", url, follow_redirects=False, timeout=60.0)
            )
            with stream_context as response:
                response.raise_for_status()
                declared_length = response.headers.get("content-length")
                if declared_length is not None and int(declared_length) > self.max_artifact_bytes:
                    raise ModelArtifactError("Model artifact exceeds configured size limit")
                cached_bytes = sum(
                    item.stat().st_size for item in self.root.glob("*.model")
                    if item.is_file() and not item.is_symlink()
                )
                if cached_bytes + self.max_artifact_bytes > self.max_cache_bytes:
                    raise ModelArtifactError("Model cache quota would be exceeded")
                if shutil.disk_usage(self.root).free < self.max_artifact_bytes:
                    raise ModelArtifactError("Insufficient free disk space for configured artifact limit")
                digest = hashlib.sha256()
                total = 0
                with tempfile.NamedTemporaryFile(
                    mode="wb", dir=self.root, prefix=".download-", delete=False,
                ) as temporary:
                    temporary_path = Path(temporary.name)
                    for chunk in response.iter_bytes(chunk_size=1024 * 1024):
                        total += len(chunk)
                        if total > self.max_artifact_bytes:
                            raise ModelArtifactError("Model artifact exceeds configured size limit")
                        digest.update(chunk)
                        temporary.write(chunk)
                    temporary.flush()
                    os.fsync(temporary.fileno())
            if digest.hexdigest() != expected_sha256.lower():
                raise ModelArtifactError("Model artifact checksum verification failed")
            os.chmod(temporary_path, 0o600)
            os.link(temporary_path, destination)
            temporary_path.unlink()
            temporary_path = None
            return destination
        except ModelArtifactError:
            raise
        except (httpx.HTTPError, OSError, ValueError):
            raise ModelArtifactError("Model artifact download failed") from None
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

    def delete(self, model_id: str) -> bool:
        key = self._safe_model_key(model_id)
        target = self.root / f"{key}.model"
        if target.is_symlink():
            raise ModelArtifactError("Refusing to delete a symlinked model artifact")
        if not target.exists():
            return False
        target.unlink()
        return True


class HostResources(BaseModel):
    cpu_count: int = Field(ge=1)
    ram_total_mb: int = Field(ge=1)
    ram_available_mb: int = Field(ge=0)
    disk_free_mb: int = Field(ge=0)
    vram_total_mb: int | None = Field(default=None, ge=0)
    vram_available_mb: int | None = Field(default=None, ge=0)
    gpu_detected: bool = False


def collect_host_resources(
    storage_path: str, *, proc_meminfo: str = "/proc/meminfo",
    cgroup_root: str = "/sys/fs/cgroup",
) -> HostResources:
    """Collect conservative host/container resources without assuming GPU availability."""
    import math

    memory = {}
    try:
        with open(proc_meminfo, encoding="ascii") as source:
            for line in source:
                name, separator, value = line.partition(":")
                if separator and name in {"MemTotal", "MemAvailable"}:
                    memory[name] = int(value.strip().split()[0]) // 1024
    except (OSError, ValueError, IndexError):
        memory = {}

    total = memory.get("MemTotal")
    available = memory.get("MemAvailable")
    try:
        with open(os.path.join(cgroup_root, "memory.max"), encoding="ascii") as source:
            limit_text = source.read().strip()
        with open(os.path.join(cgroup_root, "memory.current"), encoding="ascii") as source:
            used_text = source.read().strip()
        if limit_text != "max":
            limit_mb = int(limit_text) // (1024 * 1024)
            used_mb = int(used_text) // (1024 * 1024)
            if limit_mb > 0:
                total = min(total, limit_mb) if total is not None else limit_mb
                remaining = max(0, limit_mb - used_mb)
                available = min(available, remaining) if available is not None else remaining
    except (OSError, ValueError):
        pass

    if total is None or available is None:
        try:
            page_size = os.sysconf("SC_PAGE_SIZE")
            pages = os.sysconf("SC_PHYS_PAGES")
            available_pages = os.sysconf("SC_AVPHYS_PAGES")
            fallback_total = (page_size * pages) // (1024 * 1024)
            fallback_available = (page_size * available_pages) // (1024 * 1024)
            total = total if total is not None else fallback_total
            available = available if available is not None else fallback_available
        except (ValueError, OSError, AttributeError):
            total = total or 1
            available = available or 0

    cpu_count = os.cpu_count() or 1
    try:
        with open(os.path.join(cgroup_root, "cpu.max"), encoding="ascii") as source:
            quota_text, period_text = source.read().strip().split()
        if quota_text != "max":
            quota, period = int(quota_text), int(period_text)
            if quota > 0 and period > 0:
                cpu_count = min(cpu_count, max(1, math.ceil(quota / period)))
    except (OSError, ValueError):
        pass

    disk_free = shutil.disk_usage(storage_path).free // (1024 * 1024)
    return HostResources(
        cpu_count=max(1, cpu_count), ram_total_mb=max(1, total),
        ram_available_mb=max(0, min(available, total)),
        disk_free_mb=max(0, disk_free),
        vram_total_mb=None, vram_available_mb=None, gpu_detected=False,
    )


def select_models_for_host(
    manifests: list[ModelManifest], resources: HostResources, *, capability: str | None = None,
) -> list[ModelManifest]:
    """Select only models fitting measured available RAM and detected VRAM."""
    return select_compatible_model(
        manifests,
        available_ram_mb=resources.ram_available_mb,
        available_vram_mb=resources.vram_available_mb or 0,
        capability=capability,
    )
