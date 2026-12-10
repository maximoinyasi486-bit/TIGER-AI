import hashlib

import httpx
import pytest

from tiger_cloud.model_engine import (
    InferenceRequest, ModelManifest, ModelRuntimeError, OpenAICompatibleRuntime,
    select_compatible_model, verify_model_checksum,
)


def manifest(model_id="small", ram=2048, vram=0, capabilities=None):
    return ModelManifest(
        model_id=model_id, license="Apache-2.0", context_length=4096,
        checksum_sha256="a" * 64, minimum_ram_mb=ram, minimum_vram_mb=vram,
        capabilities=capabilities or ["chat", "coding"],
    )


def test_manifest_rejects_invalid_checksum():
    with pytest.raises(ValueError):
        ModelManifest(
            model_id="broken", license="Apache-2.0", context_length=4096,
            checksum_sha256="bad", minimum_ram_mb=1024,
        )


def test_model_selection_obeys_memory_and_capability():
    choices = select_compatible_model(
        [manifest("large", 8192), manifest("small", 2048), manifest("gpu", 1024, 2048)],
        available_ram_mb=4096, available_vram_mb=0, capability="coding",
    )
    assert [item.model_id for item in choices] == ["small"]


def test_checksum_streaming(tmp_path):
    artifact = tmp_path / "model.gguf"
    artifact.write_bytes(b"model weights")
    digest = hashlib.sha256(b"model weights").hexdigest()
    assert verify_model_checksum(str(artifact), digest)
    assert not verify_model_checksum(str(artifact), "0" * 64)


def test_openai_compatible_runtime_success_and_auth_header():
    def handler(request):
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer local-secret"
        return httpx.Response(200, json={"choices": [{"message": {"content": "print(1)",}, "finish_reason": "stop"}]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    runtime = OpenAICompatibleRuntime(
        base_url="http://model.internal", model_id="qwen-coder",
        api_key="local-secret", client=client,
    )
    result = runtime.generate(InferenceRequest(prompt="write python"))
    assert result.text == "print(1)"
    assert result.model_id == "qwen-coder"
    assert result.finish_reason == "stop"


def test_runtime_redacts_http_error_body_and_credentials():
    def handler(request):
        return httpx.Response(402, text="secret=do-not-leak")
    runtime = OpenAICompatibleRuntime(
        base_url="http://model.internal", model_id="qwen", api_key="hidden",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    with pytest.raises(ModelRuntimeError) as error:
        runtime.generate(InferenceRequest(prompt="hello"))
    assert "do-not-leak" not in str(error.value)
    assert "hidden" not in str(error.value)


def test_runtime_rejects_non_http_url():
    with pytest.raises(ValueError):
        OpenAICompatibleRuntime(base_url="file:///tmp", model_id="qwen")


def test_runtime_health_probe_uses_authenticated_models_endpoint():
    def handler(request):
        assert request.method == "GET"
        assert request.url.path == "/v1/models"
        assert request.headers["authorization"] == "Bearer health-secret"
        return httpx.Response(200, json={"data": []})

    runtime = OpenAICompatibleRuntime(
        base_url="http://model.internal", model_id="qwen",
        api_key="health-secret",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    assert runtime.check_health() is True


def test_runtime_health_probe_returns_false_without_leaking_provider_error():
    def handler(request):
        return httpx.Response(503, text="internal host details and secret")
    runtime = OpenAICompatibleRuntime(
        base_url="http://model.internal", model_id="qwen",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    assert runtime.check_health() is False


def test_inference_request_enforces_prompt_and_token_bounds():
    with pytest.raises(ValueError):
        InferenceRequest(prompt="")
    with pytest.raises(ValueError):
        InferenceRequest(prompt="hello", max_tokens=5000)
