"""OpenAI-compatible chat-completions adapter (works with Ollama's /v1 API).

The adapter is configured explicitly and performs real HTTP inference when called.
It does not assume a provider, API key, endpoint, or free quota is available.
"""
from __future__ import annotations

import ipaddress
import os
import re
from urllib.parse import urlsplit

import httpx

from .providers import ModelCapability, ModelRequest, ModelResponse


class ProviderRequestError(RuntimeError):
    """A configured inference provider returned an unusable response."""


def _safe_provider_error_metadata(response: httpx.Response) -> str:
    """Return only short, structured identifiers; never expose provider messages."""
    try:
        body = response.json()
    except ValueError:
        return ""
    error = body.get("error") if isinstance(body, dict) else None
    if not isinstance(error, dict):
        return ""
    parts = []
    for key in ("code", "type", "param"):
        value = error.get(key)
        if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,64}", value):
            parts.append(f"{key}={value}")
    return f" ({', '.join(parts)})" if parts else ""


class OpenAICompatibleProvider:
    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        api_key: str | None = None,
        provider_id: str = "openai-compatible",
        timeout_seconds: float = 60.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        try:
            parsed = urlsplit(base_url.strip())
            parsed.port
        except ValueError as error:
            raise ValueError("Provider base_url contains an invalid port or hostname") from error
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("Provider base_url must be an absolute HTTP(S) URL")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("Provider base_url cannot contain credentials, query or fragment")
        normalized_api_key = api_key.strip() if api_key and api_key.strip() else None
        if normalized_api_key and parsed.scheme != "https":
            hostname = parsed.hostname.rstrip(".").lower()
            try:
                is_loopback = ipaddress.ip_address(hostname).is_loopback
            except ValueError:
                is_loopback = hostname == "localhost"
            if not is_loopback:
                raise ValueError("API keys require HTTPS unless the provider is on loopback")
        if not model.strip():
            raise ValueError("Provider model must not be empty")
        normalized_provider_id = provider_id.strip()
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", normalized_provider_id):
            raise ValueError("Provider ID must be a short safe identifier")
        if normalized_api_key and any(
            normalized_api_key in value for value in (normalized_provider_id, model.strip())
        ):
            raise ValueError("Provider identity fields must not contain the API key")
        if not 1 <= timeout_seconds <= 300:
            raise ValueError("timeout_seconds must be between 1 and 300")
        self.base_url = base_url.rstrip("/")
        self.model_id = model.strip()
        self.api_key = normalized_api_key
        self._provider_id = normalized_provider_id
        self.timeout_seconds = timeout_seconds
        self._client = client

    @classmethod
    def from_env(cls) -> "OpenAICompatibleProvider | None":
        base_url = os.getenv("TIGER_AI_MODEL_BASE_URL", "").strip()
        model = os.getenv("TIGER_AI_MODEL_NAME", "").strip()
        if not base_url or not model:
            return None
        return cls(
            base_url,
            model,
            api_key=os.getenv("TIGER_AI_MODEL_API_KEY"),
            provider_id=os.getenv("TIGER_AI_MODEL_PROVIDER_ID", "openai-compatible"),
            timeout_seconds=float(os.getenv("TIGER_AI_MODEL_TIMEOUT_SECONDS", "60")),
        )

    @property
    def provider_id(self) -> str:
        return self._provider_id

    @property
    def is_available(self) -> bool:
        # This means configured, not that remote connectivity has been verified.
        return bool(self.base_url and self.model_id)

    def supports(self, capability: ModelCapability) -> bool:
        return capability == ModelCapability.TEXT_GENERATION

    async def check_connectivity(self) -> str:
        """Probe endpoint reachability without exposing credentials or response bodies."""
        endpoint = (
            f"{self.base_url}/models"
            if urlsplit(self.base_url).path.rstrip("/").endswith("/v1")
            else f"{self.base_url}/v1/models"
        )
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        try:
            if self._client is not None:
                response = await self._client.get(
                    endpoint,
                    headers=headers,
                    timeout=min(self.timeout_seconds, 5.0),
                    follow_redirects=False,
                )
            else:
                async with httpx.AsyncClient(
                    timeout=min(self.timeout_seconds, 5.0),
                    follow_redirects=False,
                ) as client:
                    response = await client.get(endpoint, headers=headers)
            return "reachable" if 200 <= response.status_code < 300 else "unreachable"
        except httpx.HTTPError:
            return "unreachable"

    async def list_available_models(self) -> list[str]:
        """Return provider-advertised model IDs, without exposing response metadata."""
        endpoint = (
            f"{self.base_url}/models"
            if urlsplit(self.base_url).path.rstrip("/").endswith("/v1")
            else f"{self.base_url}/v1/models"
        )
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        try:
            if self._client is not None:
                response = await self._client.get(
                    endpoint, headers=headers, timeout=min(self.timeout_seconds, 10.0),
                    follow_redirects=False,
                )
            else:
                async with httpx.AsyncClient(
                    timeout=min(self.timeout_seconds, 10.0), follow_redirects=False,
                ) as client:
                    response = await client.get(endpoint, headers=headers)
            response.raise_for_status()
            payload = response.json()
            rows = payload.get("data", []) if isinstance(payload, dict) else []
            if not isinstance(rows, list):
                return []
            model_ids = {
                row.get("id") for row in rows
                if isinstance(row, dict) and isinstance(row.get("id"), str)
                and 0 < len(row["id"]) <= 200
            }
            return sorted(model_ids)[:100]
        except (httpx.HTTPError, ValueError, TypeError):
            return []

    async def generate(self, request: ModelRequest) -> ModelResponse:
        if not self.supports(request.capability):
            raise ProviderRequestError(
                f"Provider {self.provider_id} does not support {request.capability.value}"
            )
        messages = []
        if request.system_instruction:
            messages.append({"role": "system", "content": request.system_instruction})
        if request.messages is not None:
            messages.extend(message.model_dump() for message in request.messages)
        else:
            messages.append({"role": "user", "content": request.prompt})
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = {
            "model": self.model_id,
            "messages": messages,
            "max_tokens": request.max_output_tokens,
            "stream": False,
        }

        async def send(client: httpx.AsyncClient) -> httpx.Response:
            endpoint = (
                f"{self.base_url}/chat/completions"
                if urlsplit(self.base_url).path.rstrip("/").endswith("/v1")
                else f"{self.base_url}/v1/chat/completions"
            )
            try:
                response = await client.post(endpoint, headers=headers, json=payload)
                response.raise_for_status()
                return response
            except httpx.HTTPStatusError as error:
                # Include only status and allowlisted structured identifiers. Never
                # expose provider messages, response bodies, prompts, or credentials.
                status = error.response.status_code
                reason = error.response.reason_phrase or "Unknown"
                metadata = _safe_provider_error_metadata(error.response)
                raise ProviderRequestError(
                    f"Inference request to {self.provider_id} (model {self.model_id}) "
                    f"failed: HTTP {status} {reason}{metadata}"
                ) from error
            except httpx.HTTPError as error:
                raise ProviderRequestError(
                    f"Inference request to {self.provider_id} failed: {type(error).__name__}"
                ) from error

        if self._client is not None:
            response = await send(self._client)
        else:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                response = await send(client)
        try:
            data = response.json()
            text = data["choices"][0]["message"]["content"]
            if not isinstance(text, str):
                raise TypeError("message content is not text")
            usage = data.get("usage") or {}
            return ModelResponse(
                text=text,
                provider_id=self.provider_id,
                model_id=self.model_id,
                input_tokens=usage.get("prompt_tokens"),
                output_tokens=usage.get("completion_tokens"),
            )
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise ProviderRequestError(
                "Inference provider returned an invalid chat-completions payload"
            ) from error
