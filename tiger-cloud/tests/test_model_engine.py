import asyncio
import hashlib
import json

import httpx
import pytest

from tiger_cloud.model_cache import ModelArtifactCache, ModelArtifactError, model_artifact_cache_from_env
from tiger_cloud.model_manifest import ModelFormat, ModelManifest, ResourceSnapshot, select_compatible_model
from tiger_cloud.model_runtime import GenerationCancelled, ModelRuntimeError, OllamaRuntime, ollama_runtime_from_env


def manifest(**overrides):
    values = {
        "model_id": "qwen-coder-small",
        "runtime_model_id": "qwen-coder:latest",
        "model_name": "Qwen Coder Small",
        "revision": "rev-1",
        "license": "Apache-2.0",
        "model_format": ModelFormat.GGUF,
        "quantization": "Q4_K_M",
        "context_length": 8192,
        "checksum_sha256": "a" * 64,
        "artifact_size_bytes": 7,
        "required_ram_mb": 4096,
        "required_cpu_cores": 2,
        "required_vram_mb": 0,
        "runtime_compatibility": ["ollama"],
        "capabilities": ["chat", "code"],
        "source_url": "https://models.example.invalid/qwen.gguf",
        "provenance": "test fixture",
    }
    values.update(overrides)
    return ModelManifest(**values)


def test_model_manifest_validates_checksum_and_resource_selection():
    small = manifest(model_id="small", selection_priority=1)
    large = manifest(
        model_id="large", required_ram_mb=8192, required_cpu_cores=4,
        context_length=32768, selection_priority=2,
    )
    resources = ResourceSnapshot(available_ram_mb=6144, available_vram_mb=0, cpu_cores=4, runtime="ollama")
    assert select_compatible_model([large, small], resources, capability="code").model_id == "small"
    assert select_compatible_model([small], resources, capability="image") is None
    with pytest.raises(ValueError, match="hexadecimal"):
        manifest(checksum_sha256="g" * 64)


def test_ollama_runtime_streams_content_and_health_without_leaking_errors():
    async def handler(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": []})
        payload = json.loads(request.content)
        assert payload["model"] == "qwen-coder:latest"
        assert payload["options"]["num_ctx"] == 8192
        return httpx.Response(200, content=(
            b'{"message":{"content":"hello"},"done":false}\n'
            b'{"message":{"content":" world"},"done":true}\n'
        ))

    runtime = OllamaRuntime(
        "http://ollama:11434", allow_insecure_http=True,
        transport=httpx.MockTransport(handler),
    )

    async def run():
        chunks = [chunk async for chunk in runtime.stream_chat(
            manifest(), [{"role": "user", "content": "write code"}],
            max_tokens=128, timeout_seconds=30,
        )]
        return await runtime.health(), chunks

    healthy, chunks = asyncio.run(run())
    assert healthy is True
    assert chunks == ["hello", " world"]


def test_ollama_runtime_rejects_non_loopback_http_and_cancellation():
    with pytest.raises(ValueError, match="HTTPS"):
        OllamaRuntime("http://public.example.com:11434")

    runtime = OllamaRuntime("http://localhost:11434")
    cancel = asyncio.Event()
    cancel.set()

    async def run():
        return [chunk async for chunk in runtime.stream_chat(
            manifest(), [{"role": "user", "content": "hello"}],
            max_tokens=32, timeout_seconds=5, cancel_event=cancel,
        )]

    with pytest.raises(GenerationCancelled):
        asyncio.run(run())


def test_ollama_runtime_redacts_provider_error_body():
    async def handler(request):
        return httpx.Response(500, text="secret-token=do-not-leak")

    runtime = OllamaRuntime("http://localhost:11434", transport=httpx.MockTransport(handler))

    async def run():
        return [chunk async for chunk in runtime.stream_chat(
            manifest(), [{"role": "user", "content": "hello"}],
            max_tokens=32, timeout_seconds=5,
        )]

    with pytest.raises(ModelRuntimeError) as error:
        asyncio.run(run())
    assert "500" in str(error.value)
    assert "secret-token" not in str(error.value)


def test_model_artifact_cache_downloads_verifies_and_deletes(tmp_path):
    body = b"model!"
    digest = hashlib.sha256(body).hexdigest()
    model = manifest(checksum_sha256=digest, artifact_size_bytes=len(body))

    async def handler(request):
        assert request.url.scheme == "https"
        return httpx.Response(200, content=body)

    cache = ModelArtifactCache(
        tmp_path / "cache", max_cache_bytes=1024, max_artifact_bytes=512, allowed_hosts={"models.example.invalid"},
        transport=httpx.MockTransport(handler),
    )

    async def run():
        return await cache.download(model)

    path = asyncio.run(run())
    assert path.read_bytes() == body
    assert cache.get_cached(model) == path
    assert path.stat().st_mode & 0o777 == 0o600
    assert cache.delete(model) is True
    assert cache.delete(model) is False


def test_model_artifact_cache_rejects_checksum_and_quota_failures(tmp_path):
    body = b"incorrect"
    model = manifest(checksum_sha256="b" * 64, artifact_size_bytes=len(body))

    async def handler(request):
        return httpx.Response(200, content=body)

    cache = ModelArtifactCache(
        tmp_path / "cache", max_cache_bytes=64, max_artifact_bytes=32, allowed_hosts={"models.example.invalid"},
        transport=httpx.MockTransport(handler),
    )

    async def run():
        return await cache.download(model)

    with pytest.raises(ModelArtifactError, match="checksum"):
        asyncio.run(run())
    assert list((tmp_path / "cache").glob("*.gguf")) == []
    too_large = manifest(artifact_size_bytes=128)
    with pytest.raises(ModelArtifactError, match="per-artifact quota"):
        asyncio.run(cache.download(too_large))


def test_model_artifact_cache_requires_https_source(tmp_path):
    model = manifest(source_url="http://models.example.invalid/model.gguf")
    cache = ModelArtifactCache(tmp_path / "cache", max_cache_bytes=1024, max_artifact_bytes=512, allowed_hosts={"models.example.invalid"})
    with pytest.raises(ModelArtifactError, match="HTTPS"):
        asyncio.run(cache.download(model))


def test_model_artifact_cache_requires_host_allowlist(tmp_path):
    model = manifest()
    cache = ModelArtifactCache(tmp_path / "cache", max_cache_bytes=1024, max_artifact_bytes=512)
    with pytest.raises(ModelArtifactError, match="allowlist"):
        asyncio.run(cache.download(model))


def test_model_runtime_and_cache_environment_factories(monkeypatch, tmp_path):
    monkeypatch.setenv("TIGER_CLOUD_OLLAMA_BASE_URL", "https://ollama.example.invalid")
    runtime = ollama_runtime_from_env()
    assert runtime.base_url == "https://ollama.example.invalid"
    monkeypatch.setenv("TIGER_CLOUD_MODEL_CACHE_DIR", str(tmp_path / "models"))
    monkeypatch.setenv("TIGER_CLOUD_MODEL_CACHE_MAX_BYTES", "2048")
    monkeypatch.setenv("TIGER_CLOUD_MODEL_MAX_ARTIFACT_BYTES", "1024")
    monkeypatch.setenv("TIGER_CLOUD_MODEL_ALLOWED_HOSTS", "huggingface.co,cdn-lfs.huggingface.co")
    cache = model_artifact_cache_from_env()
    assert cache.max_cache_bytes == 2048
    assert cache.allowed_hosts == {"huggingface.co", "cdn-lfs.huggingface.co"}


def test_ollama_runtime_rejects_malformed_messages_and_incomplete_streams():
    runtime = OllamaRuntime("http://localhost:11434")
    async def invalid_input():
        return [chunk async for chunk in runtime.stream_chat(
            manifest(), [{"role": ["user"], "content": "hello"}],
            max_tokens=32, timeout_seconds=5,
        )]
    with pytest.raises(ValueError, match="messages"):
        asyncio.run(invalid_input())

    async def handler(request):
        return httpx.Response(200, content=b'{"message":{"content":"partial"},"done":false}\\n')
    incomplete = OllamaRuntime("http://localhost:11434", transport=httpx.MockTransport(handler))
    async def collect():
        return [chunk async for chunk in incomplete.stream_chat(
            manifest(), [{"role": "user", "content": "hello"}],
            max_tokens=32, timeout_seconds=5,
        )]
    with pytest.raises(ModelRuntimeError, match="ended before completion"):
        asyncio.run(collect())
