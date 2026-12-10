import json

import httpx
import pytest
from pydantic import ValidationError

from tiger_cloud.model_runtime import (
    GenerationRequest,
    GenerationResult,
    ModelManifest,
    ModelRuntimeError,
    OllamaRuntime,
)


def manifest(**overrides):
    values = {
        "model_id": "coding-small-q4",
        "revision": "sha-pinned-revision",
        "license": "Apache-2.0",
        "model_format": "gguf",
        "quantization": "Q4_K_M",
        "context_length": 8192,
        "checksum_sha256": "a" * 64,
        "required_ram_mb": 4096,
        "required_vram_mb": 0,
        "runtime": "llama.cpp",
        "capabilities": ["chat", "code"],
    }
    values.update(overrides)
    return ModelManifest(**values)


def test_manifest_requires_license_checksum_and_resource_estimates():
    item = manifest()
    assert item.checksum_sha256 == "a" * 64
    with pytest.raises(ValidationError):
        manifest(checksum_sha256="not-a-checksum")
    with pytest.raises(ValidationError):
        ModelManifest(
            model_id="x", revision="r", license="", model_format="gguf",
            context_length=8192, checksum_sha256="a" * 64,
            required_ram_mb=1, runtime="llama.cpp",
        )


def test_manifest_rejects_unknown_fields():
    with pytest.raises(ValidationError):
        manifest(download_url="https://untrusted.invalid/model")


def test_runtime_requires_bounded_timeout_and_http_url():
    with pytest.raises(ValueError):
        OllamaRuntime("file:///tmp/runtime")
    with pytest.raises(ValueError):
        OllamaRuntime("http://localhost:11434", timeout_seconds=0.1)


@pytest.mark.asyncio
async def test_ollama_generate_maps_response_and_usage():
    def handler(request):
        assert request.url.path == "/api/generate"
        payload = json.loads(request.content)
        assert payload["stream"] is False
        assert payload["options"]["num_predict"] == 128
        return httpx.Response(200, json={
            "model": "qwen-coder", "response": "print(1 + 1)",
            "done": True, "prompt_eval_count": 12, "eval_count": 8,
            "total_duration": 1234,
        })

    runtime = OllamaRuntime("http://127.0.0.1:11434", transport=httpx.MockTransport(handler))
    result = await runtime.generate(GenerationRequest(model="qwen-coder", prompt="Write code", max_tokens=128))
    assert isinstance(result, GenerationResult)
    assert result.response == "print(1 + 1)"
    assert result.prompt_tokens == 12
    assert result.completion_tokens == 8


@pytest.mark.asyncio
async def test_ollama_stream_yields_chunks_and_stops_at_done():
    events = [
        {"response": "hello", "done": False},
        {"response": " world", "done": False},
        {"response": "", "done": True},
        {"response": "must-not-appear", "done": False},
    ]

    async def handler(request):
        assert json.loads(request.content)["stream"] is True
        body = "\n".join(json.dumps(event) for event in events) + "\n"
        return httpx.Response(200, text=body)

    runtime = OllamaRuntime("http://127.0.0.1:11434", transport=httpx.MockTransport(handler))
    chunks = [chunk async for chunk in runtime.stream(GenerationRequest(model="qwen", prompt="hi"))]
    assert chunks == ["hello", " world"]


@pytest.mark.asyncio
async def test_runtime_redacts_http_error_details():
    def handler(request):
        return httpx.Response(500, text="secret-token=do-not-leak")

    runtime = OllamaRuntime("http://127.0.0.1:11434", transport=httpx.MockTransport(handler))
    with pytest.raises(ModelRuntimeError) as error:
        await runtime.generate(GenerationRequest(model="qwen", prompt="hello"))
    assert "do-not-leak" not in str(error.value)



@pytest.mark.asyncio
async def test_runtime_probe_reports_models_and_supported_api_capabilities():
    def handler(request):
        assert request.method == "GET"
        assert request.url.path == "/api/tags"
        return httpx.Response(200, json={"models": [
            {"name": "qwen-coder:latest"},
            {"model": "llama-small:latest"},
            {"name": "qwen-coder:latest"},
            {"size": 123},
        ]})

    runtime = OllamaRuntime("http://127.0.0.1:11434", transport=httpx.MockTransport(handler))
    result = await runtime.probe()
    assert result.status == "ready"
    assert result.runtime == "ollama"
    assert result.models == ["llama-small:latest", "qwen-coder:latest"]
    assert result.capabilities == ["generate", "stream"]


@pytest.mark.asyncio
async def test_runtime_probe_sanitizes_unavailable_runtime_errors():
    def handler(request):
        return httpx.Response(503, text="private internal detail")

    runtime = OllamaRuntime("http://127.0.0.1:11434", transport=httpx.MockTransport(handler))
    with pytest.raises(ModelRuntimeError, match="model runtime probe failed"):
        await runtime.probe()


@pytest.mark.asyncio
async def test_ollama_create_model_uses_verified_absolute_gguf_path():
    def handler(request):
        assert request.method == "POST"
        assert request.url.path == "/api/create"
        payload = json.loads(request.content)
        assert payload["name"] == "tiger-0123456789abcdef"
        assert payload["stream"] is False
        assert payload["modelfile"] == "FROM /var/lib/tiger-cloud/models/tenant-a/coder/rev-1/model.gguf"
        return httpx.Response(200, json={"status": "success"})

    runtime = OllamaRuntime("http://127.0.0.1:11434", transport=httpx.MockTransport(handler))
    await runtime.create_model(
        "tiger-0123456789abcdef",
        "/var/lib/tiger-cloud/models/tenant-a/coder/rev-1/model.gguf",
    )


@pytest.mark.asyncio
async def test_ollama_create_model_redacts_runtime_failure():
    def handler(request):
        return httpx.Response(500, text="private path /secret/model.gguf")

    runtime = OllamaRuntime("http://127.0.0.1:11434", transport=httpx.MockTransport(handler))
    with pytest.raises(ModelRuntimeError, match="model runtime activation failed") as error:
        await runtime.create_model("tiger-safe", "/var/lib/models/model.gguf")
    assert "/secret" not in str(error.value)


def test_ollama_create_model_rejects_unsafe_name_and_path():
    runtime = OllamaRuntime("http://127.0.0.1:11434")
    import asyncio
    with pytest.raises(ValueError, match="name"):
        asyncio.run(runtime.create_model("../other-tenant", "/var/lib/models/model.gguf"))
    with pytest.raises(ValueError, match="path"):
        asyncio.run(runtime.create_model("tiger-safe", "/var/lib/models/../tenant-b/model.gguf"))
