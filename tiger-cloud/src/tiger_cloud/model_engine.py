"""Provider-neutral model inference contract and OpenAI-compatible local runtime."""

from __future__ import annotations

import hashlib
import time
from typing import Protocol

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
