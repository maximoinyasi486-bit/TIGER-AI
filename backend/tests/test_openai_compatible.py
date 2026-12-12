import httpx
import pytest

from backend.app.openai_compatible import OpenAICompatibleProvider, ProviderRequestError
from backend.app.providers import ChatMessage, ModelCapability, ModelRequest


@pytest.mark.asyncio
async def test_openai_compatible_adapter_sends_chat_request_and_parses_usage():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["authorization"] = request.headers.get("authorization")
        seen["payload"] = __import__("json").loads(request.content)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "A real adapter response"}}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 7},
        })

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OpenAICompatibleProvider(
        "http://127.0.0.1:11434/v1", "qwen2.5:3b",
        api_key="local-secret", provider_id="ollama", client=client,
    )
    try:
        result = await provider.generate(ModelRequest(
            prompt="Plan this task", system_instruction="Be precise", max_output_tokens=321,
        ))
    finally:
        await client.aclose()

    assert result.text == "A real adapter response"
    assert result.provider_id == "ollama"
    assert result.model_id == "qwen2.5:3b"
    assert result.input_tokens == 12
    assert result.output_tokens == 7
    assert seen["url"] == "http://127.0.0.1:11434/v1/chat/completions"
    assert seen["authorization"] == "Bearer local-secret"
    assert seen["payload"]["messages"] == [
        {"role": "system", "content": "Be precise"},
        {"role": "user", "content": "Plan this task"},
    ]
    assert seen["payload"]["max_tokens"] == 321


def test_adapter_rejects_unsafe_or_invalid_configuration():
    with pytest.raises(ValueError, match="HTTP"):
        OpenAICompatibleProvider("file:///etc/passwd", "model")
    with pytest.raises(ValueError, match="credentials"):
        OpenAICompatibleProvider("https://user:pass@example.com", "model")
    with pytest.raises(ValueError, match="model"):
        OpenAICompatibleProvider("http://localhost:11434/v1", " ")
    with pytest.raises(ValueError, match="HTTPS"):
        OpenAICompatibleProvider("http://model.example/v1", "model", api_key="secret")
    with pytest.raises(ValueError, match="port"):
        OpenAICompatibleProvider("http://localhost:not-a-port/v1", "model")
    with pytest.raises(ValueError, match="Provider ID"):
        OpenAICompatibleProvider("http://localhost:11434/v1", "model", provider_id="bad id")
    with pytest.raises(ValueError, match="must not contain the API key"):
        OpenAICompatibleProvider(
            "https://provider.example/v1", "safe-model", api_key="embedded-secret",
            provider_id="embedded-secret",
        )


def test_remote_http_without_credentials_and_local_http_are_supported():
    assert OpenAICompatibleProvider("http://localhost:11434/v1", "model").is_available
    assert OpenAICompatibleProvider("http://model.example/v1", "model").is_available


@pytest.mark.asyncio
async def test_adapter_rejects_unsupported_capability_without_network():
    provider = OpenAICompatibleProvider("http://localhost:11434/v1", "model")
    assert provider.supports(ModelCapability.TEXT_GENERATION)
    assert not provider.supports(ModelCapability.VISION)
    with pytest.raises(ProviderRequestError, match="does not support"):
        await provider.generate(ModelRequest(
            prompt="Describe this image", capability=ModelCapability.VISION,
        ))


@pytest.mark.asyncio
async def test_adapter_reports_status_but_redacts_provider_message_and_credentials():
    def handler(request):
        return httpx.Response(401, json={"error": {
            "message": "invalid token do-not-leak",
            "code": "invalid_api_key",
            "type": "authentication_error",
        }})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OpenAICompatibleProvider(
        "https://provider.example/v1", "test-model",
        api_key="do-not-leak", client=client,
    )
    try:
        with pytest.raises(ProviderRequestError) as error:
            await provider.generate(ModelRequest(prompt="hello"))
    finally:
        await client.aclose()
    message = str(error.value)
    assert "HTTP 401" in message
    assert "model test-model" in message
    assert "code=invalid_api_key" in message
    assert "type=authentication_error" in message
    assert "do-not-leak" not in message
    assert "invalid token" not in message


@pytest.mark.asyncio
async def test_adapter_ignores_untrusted_provider_error_fields():
    def handler(request):
        return httpx.Response(400, json={"error": {
            "message": "private prompt echoed by provider",
            "code": "model_not_supported",
            "param": "model",
            "debug": "secret-value",
        }})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OpenAICompatibleProvider(
        "https://provider.example/v1", "private-model", client=client,
    )
    try:
        with pytest.raises(ProviderRequestError) as error:
            await provider.generate(ModelRequest(prompt="private prompt"))
    finally:
        await client.aclose()
    message = str(error.value)
    assert "HTTP 400" in message
    assert "code=model_not_supported" in message
    assert "param=model" in message
    assert "private prompt" not in message
    assert "secret-value" not in message


@pytest.mark.asyncio
async def test_adapter_reports_quota_and_connection_failures_without_private_details():
    async def run(handler):
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        provider = OpenAICompatibleProvider(
            "https://provider.example/v1", "model", api_key="do-not-leak", client=client,
        )
        try:
            await provider.generate(ModelRequest(prompt="private prompt"))
        finally:
            await client.aclose()

    def quota(request):
        return httpx.Response(429, json={"error": {
            "message": "quota exhausted for private prompt and do-not-leak",
            "code": "rate_limit_exceeded",
        }})

    with pytest.raises(ProviderRequestError, match="HTTP 429") as quota_error:
        await run(quota)
    assert "rate_limit_exceeded" in str(quota_error.value)
    assert "do-not-leak" not in str(quota_error.value)
    assert "private prompt" not in str(quota_error.value)

    def disconnected(request):
        raise httpx.ConnectError("private URL and do-not-leak", request=request)

    with pytest.raises(ProviderRequestError, match="ConnectError") as connection_error:
        await run(disconnected)
    assert "do-not-leak" not in str(connection_error.value)
    assert "private URL" not in str(connection_error.value)


@pytest.mark.asyncio
async def test_adapter_reports_timeout_without_retrying_or_leaking_request_data():
    calls = []

    def timeout(request):
        calls.append(request)
        raise httpx.ReadTimeout("private timeout detail", request=request)

    client = httpx.AsyncClient(transport=httpx.MockTransport(timeout))
    provider = OpenAICompatibleProvider(
        "https://provider.example/v1", "model", api_key="do-not-leak", client=client,
    )
    try:
        with pytest.raises(ProviderRequestError, match="ReadTimeout") as error:
            await provider.generate(ModelRequest(prompt="private prompt"))
    finally:
        await client.aclose()
    assert len(calls) == 1
    assert "do-not-leak" not in str(error.value)
    assert "private prompt" not in str(error.value)


@pytest.mark.asyncio
async def test_adapter_rejects_malformed_provider_payload():
    client = httpx.AsyncClient(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={"choices": []})
    ))
    provider = OpenAICompatibleProvider("https://provider.example", "model", client=client)
    try:
        with pytest.raises(ProviderRequestError, match="invalid chat-completions"):
            await provider.generate(ModelRequest(prompt="hello"))
    finally:
        await client.aclose()


def test_adapter_from_env_requires_explicit_endpoint_and_model(monkeypatch):
    monkeypatch.delenv("TIGER_AI_MODEL_BASE_URL", raising=False)
    monkeypatch.delenv("TIGER_AI_MODEL_NAME", raising=False)
    assert OpenAICompatibleProvider.from_env() is None

    monkeypatch.setenv("TIGER_AI_MODEL_BASE_URL", "http://localhost:11434/v1")
    monkeypatch.setenv("TIGER_AI_MODEL_NAME", "qwen2.5:3b")
    monkeypatch.delenv("TIGER_AI_MODEL_API_KEY", raising=False)
    provider = OpenAICompatibleProvider.from_env()
    assert provider is not None
    assert provider.model_id == "qwen2.5:3b"
    assert provider.api_key is None


@pytest.mark.asyncio
async def test_connectivity_probe_uses_model_list_endpoint_and_redacts_credentials():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["authorization"] = request.headers.get("authorization")
        return httpx.Response(200, json={"data": [{"id": "qwen2.5:3b"}]})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OpenAICompatibleProvider(
        "https://provider.example/v1",
        "qwen2.5:3b",
        api_key="probe-secret",
        timeout_seconds=30,
        client=client,
    )
    try:
        assert await provider.check_connectivity() == "reachable"
    finally:
        await client.aclose()

    assert seen["url"] == "https://provider.example/v1/models"
    assert seen["authorization"] == "Bearer probe-secret"


@pytest.mark.asyncio
async def test_connectivity_probe_does_not_follow_redirects():
    seen = []

    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(302, headers={"Location": "https://other.example/models"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OpenAICompatibleProvider(
        "https://provider.example/v1", "model", client=client,
    )
    try:
        assert await provider.check_connectivity() == "unreachable"
    finally:
        await client.aclose()

    assert seen == ["https://provider.example/v1/models"]


@pytest.mark.asyncio
async def test_connectivity_probe_reports_http_errors_as_unreachable():
    def handler(request):
        raise httpx.ConnectError("private transport detail", request=request)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OpenAICompatibleProvider(
        "https://provider.example/v1", "model", client=client,
    )
    try:
        assert await provider.check_connectivity() == "unreachable"
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_list_available_models_returns_only_advertised_ids():
    def handler(request):
        return httpx.Response(200, json={"data": [
            {"id": "provider/model-a", "owned_by": "provider"},
            {"id": "provider/model-b", "metadata": {"secret": "never-return"}},
            {"owned_by": "provider"},
            "invalid",
        ]})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OpenAICompatibleProvider(
        "https://router.example/v1", "configured/model", api_key="secret", client=client,
    )
    try:
        assert await provider.list_available_models() == [
            "provider/model-a", "provider/model-b",
        ]
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_list_available_models_fails_closed_on_http_error_or_bad_json():
    async def run(response):
        client = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: response))
        provider = OpenAICompatibleProvider(
            "https://router.example/v1", "configured/model", client=client,
        )
        try:
            return await provider.list_available_models()
        finally:
            await client.aclose()

    assert await run(httpx.Response(403, json={"error": "forbidden"})) == []
    assert await run(httpx.Response(200, text="not-json")) == []

@pytest.mark.asyncio
async def test_tiger_cloud_openai_compatible_bridge_uses_tenant_model_and_bearer_token():
    """Match TIGER CLOUD's authenticated /v1 contract without requiring a live host."""
    import json

    seen = []

    def handler(request):
        seen.append({
            "method": request.method,
            "path": request.url.path,
            "authorization": request.headers.get("authorization"),
            "payload": json.loads(request.content) if request.content else None,
        })
        if request.method == "GET" and request.url.path == "/v1/models":
            return httpx.Response(200, json={
                "object": "list",
                "data": [{"id": "qwen-coder", "object": "model", "owned_by": "tiger-cloud"}],
            })
        if request.method == "POST" and request.url.path == "/v1/chat/completions":
            return httpx.Response(200, json={
                "id": "chatcmpl-tiger-cloud-test",
                "object": "chat.completion",
                "model": "qwen-coder",
                "choices": [{"index": 0, "message": {
                    "role": "assistant", "content": "TIGER CLOUD inference bridge verified",
                }, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 9, "completion_tokens": 6, "total_tokens": 15},
            })
        return httpx.Response(404, json={"error": "not found"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OpenAICompatibleProvider(
        "http://127.0.0.1:8001/v1",
        "qwen-coder",
        api_key="tenant-test-token",
        provider_id="tiger-cloud",
        client=client,
    )
    try:
        assert await provider.check_connectivity() == "reachable"
        assert await provider.list_available_models() == ["qwen-coder"]
        result = await provider.generate(ModelRequest(
            prompt="Verify the TIGER CLOUD connection",
            system_instruction="Reply briefly.",
            max_output_tokens=96,
        ))
    finally:
        await client.aclose()

    assert result.text == "TIGER CLOUD inference bridge verified"
    assert result.provider_id == "tiger-cloud"
    assert result.model_id == "qwen-coder"
    assert result.input_tokens == 9
    assert result.output_tokens == 6
    assert [item["path"] for item in seen] == [
        "/v1/models", "/v1/models", "/v1/chat/completions",
    ]
    assert all(item["authorization"] == "Bearer tenant-test-token" for item in seen)
    assert seen[-1]["payload"]["model"] == "qwen-coder"
    assert seen[-1]["payload"]["stream"] is False
    assert seen[-1]["payload"]["messages"] == [
        {"role": "system", "content": "Reply briefly."},
        {"role": "user", "content": "Verify the TIGER CLOUD connection"},
    ]


@pytest.mark.asyncio
async def test_openai_compatible_adapter_preserves_conversation_roles():
    seen = {}

    def handler(request):
        seen["payload"] = __import__("json").loads(request.content)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "I can help with that."}}],
        })

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OpenAICompatibleProvider(
        "http://127.0.0.1:11434/v1", "qwen2.5:3b", client=client
    )
    history = (
        ChatMessage(role="user", content="Hello"),
        ChatMessage(role="assistant", content="Hi!"),
        ChatMessage(role="user", content="What can you do?"),
    )

    try:
        result = await provider.generate(ModelRequest(
            prompt="What can you do?",
            messages=history,
            system_instruction="You are TIGER AI.",
        ))
    finally:
        await client.aclose()

    assert result.text == "I can help with that."
    assert seen["payload"]["messages"] == [
        {"role": "system", "content": "You are TIGER AI."},
        {"role": "user", "content": "Hello"},
        {"role": "assistant", "content": "Hi!"},
        {"role": "user", "content": "What can you do?"},
    ]
