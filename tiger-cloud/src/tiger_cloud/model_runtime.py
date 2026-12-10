"""Bounded asynchronous Ollama-compatible model runtime adapter."""
from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from urllib.parse import urlsplit

import httpx

from tiger_cloud.model_manifest import ModelManifest


class ModelRuntimeError(RuntimeError):
    """Safe, redacted model runtime failure."""


class GenerationCancelled(ModelRuntimeError):
    """Generation was cancelled by its caller."""


class ModelRuntime:
    async def health(self) -> bool:
        raise NotImplementedError

    async def stream_chat(
        self,
        manifest: ModelManifest,
        messages: list[dict[str, str]],
        *,
        max_tokens: int,
        timeout_seconds: float,
        cancel_event: asyncio.Event | None = None,
    ) -> AsyncIterator[str]:
        raise NotImplementedError


class OllamaRuntime(ModelRuntime):
    """Ollama HTTP adapter; use loopback HTTP or HTTPS for remote/private endpoints."""

    def __init__(
        self,
        base_url: str,
        *,
        allow_insecure_http: bool = False,
        transport: httpx.AsyncBaseTransport | None = None,
        connect_timeout_seconds: float = 5.0,
    ) -> None:
        parsed = urlsplit(base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("model runtime URL must be an absolute HTTP(S) URL")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("model runtime URL must not contain credentials, query or fragment")
        loopback = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        if parsed.scheme == "http" and not (loopback or allow_insecure_http):
            raise ValueError("non-loopback model runtime endpoints require HTTPS")
        self.base_url = base_url.rstrip("/")
        self.transport = transport
        self.connect_timeout_seconds = connect_timeout_seconds

    async def health(self) -> bool:
        timeout = httpx.Timeout(10.0, connect=self.connect_timeout_seconds)
        try:
            async with httpx.AsyncClient(
                timeout=timeout, transport=self.transport, follow_redirects=False
            ) as client:
                response = await client.get(f"{self.base_url}/api/tags")
                return response.status_code == 200
        except httpx.HTTPError:
            return False

    async def stream_chat(
        self,
        manifest: ModelManifest,
        messages: list[dict[str, str]],
        *,
        max_tokens: int,
        timeout_seconds: float,
        cancel_event: asyncio.Event | None = None,
    ) -> AsyncIterator[str]:
        if not 1 <= max_tokens <= 65536:
            raise ValueError("max_tokens must be between 1 and 65536")
        if not 1 <= timeout_seconds <= 900:
            raise ValueError("timeout_seconds must be between 1 and 900")
        if not messages or len(messages) > 128 or any(
            not isinstance(item, dict)
            or set(item) != {"role", "content"}
            or not isinstance(item.get("role"), str)
            or item.get("role") not in {"system", "user", "assistant"}
            or not isinstance(item.get("content"), str)
            for item in messages
        ) or sum(len(item["content"]) for item in messages) > 2_000_000:
            raise ValueError("messages must contain bounded role/content chat entries")
        if max_tokens > manifest.context_length:
            raise ValueError("max_tokens cannot exceed the manifest context length")
        if cancel_event and cancel_event.is_set():
            raise GenerationCancelled("model generation cancelled")

        payload = {
            "model": manifest.runtime_model_id,
            "messages": messages,
            "stream": True,
            "options": {
                "num_predict": max_tokens,
                "num_ctx": manifest.context_length,
            },
        }
        timeout = httpx.Timeout(timeout_seconds, connect=min(self.connect_timeout_seconds, timeout_seconds))
        try:
            async with asyncio.timeout(timeout_seconds):
                async with httpx.AsyncClient(
                    timeout=timeout, transport=self.transport, follow_redirects=False
                ) as client:
                    async with client.stream("POST", f"{self.base_url}/api/chat", json=payload) as response:
                        if response.status_code >= 400:
                            raise ModelRuntimeError(f"model runtime returned HTTP {response.status_code}")
                        done_received = False
                        async for line in response.aiter_lines():
                            if cancel_event and cancel_event.is_set():
                                raise GenerationCancelled("model generation cancelled")
                            if not line:
                                continue
                            try:
                                item = json.loads(line)
                            except json.JSONDecodeError as exc:
                                raise ModelRuntimeError("model runtime returned invalid stream data") from exc
                            if not isinstance(item, dict):
                                raise ModelRuntimeError("model runtime returned an invalid stream record")
                            if item.get("error"):
                                raise ModelRuntimeError("model runtime reported a generation error")
                            message = item.get("message", {})
                            if not isinstance(message, dict):
                                raise ModelRuntimeError("model runtime returned an invalid message record")
                            chunk = message.get("content", "")
                            if chunk:
                                if not isinstance(chunk, str):
                                    raise ModelRuntimeError("model runtime returned invalid content")
                                yield chunk
                            if item.get("done") is True:
                                done_received = True
                                break
                        if not done_received:
                            raise ModelRuntimeError("model runtime stream ended before completion")
        except asyncio.TimeoutError as exc:
            raise ModelRuntimeError("model generation exceeded its time budget") from exc
        except httpx.TimeoutException as exc:
            raise ModelRuntimeError("model runtime request timed out") from exc
        except httpx.HTTPError as exc:
            raise ModelRuntimeError("model runtime connection failed") from exc


def ollama_runtime_from_env() -> OllamaRuntime:
    import os

    base_url = os.getenv("TIGER_CLOUD_OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    allow_insecure = os.getenv("TIGER_CLOUD_ALLOW_INSECURE_MODEL_HTTP", "false").strip().lower() == "true"
    return OllamaRuntime(base_url, allow_insecure_http=allow_insecure)
