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


def test_model_artifact_store_downloads_verifies_and_deletes(tmp_path, monkeypatch):
    from collections import namedtuple
    from tiger_cloud.model_engine import ModelArtifactStore

    Usage = namedtuple("Usage", "total used free")
    monkeypatch.setattr("tiger_cloud.model_engine.shutil.disk_usage", lambda _: Usage(10**9, 0, 10**9))
    payload = b"quantized-model"
    digest = hashlib.sha256(payload).hexdigest()

    def handler(request):
        assert request.url.host == "models.example.org"
        assert request.url.scheme == "https"
        return httpx.Response(200, content=payload)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    store = ModelArtifactStore(
        str(tmp_path), allowed_hosts={"models.example.org"},
        max_artifact_bytes=1024, client=client,
    )
    path = store.download(
        model_id="small-coder", url="https://models.example.org/models/small.gguf",
        expected_sha256=digest,
    )
    assert path.read_bytes() == payload
    assert path.stat().st_mode & 0o777 == 0o600
    assert store.delete("small-coder") is True
    assert store.delete("small-coder") is False


def test_model_artifact_store_rejects_untrusted_url_and_redirect(tmp_path, monkeypatch):
    from collections import namedtuple
    from tiger_cloud.model_engine import ModelArtifactError, ModelArtifactStore

    Usage = namedtuple("Usage", "total used free")
    monkeypatch.setattr("tiger_cloud.model_engine.shutil.disk_usage", lambda _: Usage(10**9, 0, 10**9))
    client = httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(302, headers={"Location": "https://evil.example/file"})
    ))
    store = ModelArtifactStore(
        str(tmp_path), allowed_hosts={"models.example.org"},
        max_artifact_bytes=1024, client=client,
    )
    with pytest.raises(ModelArtifactError):
        store.download(model_id="bad", url="http://models.example.org/file", expected_sha256="a" * 64)
    with pytest.raises(ModelArtifactError):
        store.download(model_id="bad", url="https://evil.example/file", expected_sha256="a" * 64)
    with pytest.raises(ModelArtifactError):
        store.download(
            model_id="bad", url="https://models.example.org/file",
            expected_sha256="a" * 64,
        )


def test_model_artifact_store_rejects_checksum_mismatch_and_path_traversal(tmp_path, monkeypatch):
    from collections import namedtuple
    from tiger_cloud.model_engine import ModelArtifactError, ModelArtifactStore

    Usage = namedtuple("Usage", "total used free")
    monkeypatch.setattr("tiger_cloud.model_engine.shutil.disk_usage", lambda _: Usage(10**9, 0, 10**9))
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=b"bad")))
    store = ModelArtifactStore(
        str(tmp_path), allowed_hosts={"models.example.org"},
        max_artifact_bytes=1024, client=client,
    )
    with pytest.raises(ModelArtifactError):
        store.download(
            model_id="../escape", url="https://models.example.org/file",
            expected_sha256="a" * 64,
        )
    with pytest.raises(ModelArtifactError):
        store.download(
            model_id="bad-checksum", url="https://models.example.org/file",
            expected_sha256="a" * 64,
        )
    assert list(tmp_path.glob(".download-*")) == []


def test_model_artifact_store_enforces_download_size_and_disk_quota(tmp_path, monkeypatch):
    from collections import namedtuple
    from tiger_cloud.model_engine import ModelArtifactError, ModelArtifactStore

    Usage = namedtuple("Usage", "total used free")
    monkeypatch.setattr("tiger_cloud.model_engine.shutil.disk_usage", lambda _: Usage(10, 9, 1))
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=b"x" * 20)))
    store = ModelArtifactStore(
        str(tmp_path), allowed_hosts={"models.example.org"},
        max_artifact_bytes=1024, client=client,
    )
    with pytest.raises(ModelArtifactError, match="Insufficient free disk"):
        store.download(
            model_id="quota", url="https://models.example.org/file",
            expected_sha256=hashlib.sha256(b"x" * 20).hexdigest(),
        )


def test_streaming_runtime_yields_text_deltas_and_closes_upstream_on_cancel():
    from tiger_cloud.model_engine import OpenAICompatibleRuntime

    class TrackingStream(httpx.SyncByteStream):
        def __init__(self):
            self.closed = False

        def __iter__(self):
            yield b'data: {"choices":[{"delta":{"content":"first"}}]}\n\n'
            yield b'data: {"choices":[{"delta":{"content":"second"}}]}\n\n'

        def close(self):
            self.closed = True

    stream = TrackingStream()
    client = httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, stream=stream)
    ))
    runtime = OpenAICompatibleRuntime(
        base_url="http://model.internal", model_id="qwen", client=client,
    )
    generator = runtime.generate_stream(InferenceRequest(prompt="stream this"))
    assert next(generator) == "first"
    generator.close()
    assert stream.closed is True


def test_streaming_runtime_redacts_upstream_http_errors():
    client = httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(502, text="sensitive internal detail")
    ))
    runtime = OpenAICompatibleRuntime(
        base_url="http://model.internal", model_id="qwen", client=client,
    )
    with pytest.raises(ModelRuntimeError, match="Model streaming failed"):
        list(runtime.generate_stream(InferenceRequest(prompt="hello")))


def test_model_artifact_store_enforces_total_cache_quota(tmp_path, monkeypatch):
    from collections import namedtuple
    from tiger_cloud.model_engine import ModelArtifactError, ModelArtifactStore

    Usage = namedtuple("Usage", "total used free")
    monkeypatch.setattr("tiger_cloud.model_engine.shutil.disk_usage", lambda _: Usage(10**9, 0, 10**9))
    payload = b"first-model"

    def handler(request):
        return httpx.Response(200, content=payload)

    store = ModelArtifactStore(
        str(tmp_path), allowed_hosts={"models.example.org"},
        max_artifact_bytes=100, max_cache_bytes=105, 
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    store.download(
        model_id="one", url="https://models.example.org/one",
        expected_sha256=hashlib.sha256(payload).hexdigest(),
    )
    with pytest.raises(ModelArtifactError, match="cache quota"):
        store.download(
            model_id="two", url="https://models.example.org/two",
            expected_sha256=hashlib.sha256(payload).hexdigest(),
        )


def test_model_artifact_store_rejects_malformed_port(tmp_path):
    from tiger_cloud.model_engine import ModelArtifactError, ModelArtifactStore

    store = ModelArtifactStore(
        str(tmp_path), allowed_hosts={"models.example.org"}, max_artifact_bytes=1024,
    )
    with pytest.raises(ModelArtifactError):
        store.download(
            model_id="bad-port", url="https://models.example.org:invalid/file",
            expected_sha256="a" * 64,
        )


def test_resource_telemetry_respects_container_cpu_ram_and_disk_limits(tmp_path, monkeypatch):
    from collections import namedtuple
    from tiger_cloud.model_engine import collect_host_resources

    cgroup = tmp_path / "cgroup"
    cgroup.mkdir()
    (cgroup / "memory.max").write_text(str(2 * 1024 * 1024 * 1024))
    (cgroup / "memory.current").write_text(str(1536 * 1024 * 1024))
    (cgroup / "cpu.max").write_text("150000 100000")
    meminfo = tmp_path / "meminfo"
    meminfo.write_text("MemTotal:       8192000 kB\nMemAvailable:   4096000 kB\n")
    Usage = namedtuple("Usage", "total used free")
    monkeypatch.setattr("tiger_cloud.model_engine.shutil.disk_usage", lambda _: Usage(10**9, 0, 512 * 1024 * 1024))
    monkeypatch.setattr("tiger_cloud.model_engine.os.cpu_count", lambda: 8)

    resources = collect_host_resources(
        str(tmp_path), proc_meminfo=str(meminfo), cgroup_root=str(cgroup),
    )
    assert resources.cpu_count == 2
    assert resources.ram_total_mb == 2048
    assert resources.ram_available_mb == 512
    assert resources.disk_free_mb == 512
    assert resources.gpu_detected is False
    assert resources.vram_total_mb is None


def test_resource_telemetry_does_not_invent_gpu_or_memory_values(tmp_path, monkeypatch):
    from collections import namedtuple
    from tiger_cloud.model_engine import collect_host_resources

    meminfo = tmp_path / "empty-meminfo"
    meminfo.write_text("")
    Usage = namedtuple("Usage", "total used free")
    monkeypatch.setattr("tiger_cloud.model_engine.shutil.disk_usage", lambda _: Usage(100, 0, 50))
    resources = collect_host_resources(
        str(tmp_path), proc_meminfo=str(meminfo), cgroup_root=str(tmp_path / "missing"),
    )
    assert resources.ram_total_mb >= 1
    assert resources.ram_available_mb >= 0
    assert resources.gpu_detected is False
    assert resources.vram_available_mb is None


def test_model_selection_uses_measured_host_ram_and_unknown_vram_as_zero():
    from tiger_cloud.model_engine import HostResources, select_models_for_host

    resources = HostResources(
        cpu_count=2, ram_total_mb=4096, ram_available_mb=1536,
        disk_free_mb=10000, gpu_detected=False,
    )
    selected = select_models_for_host(
        [manifest("small", 1024), manifest("too-large", 2048), manifest("gpu", 512, 512)],
        resources, capability="coding",
    )
    assert [item.model_id for item in selected] == ["small"]
