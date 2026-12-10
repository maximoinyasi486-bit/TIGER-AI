import json
import asyncio
import hashlib

import pytest
from fastapi.testclient import TestClient

import tiger_cloud.app as app_module
from tiger_cloud.registry import InMemoryRegistry
from tiger_cloud.model_runtime import GenerationRequest, GenerationResult, RuntimeProbeResult, ModelManifest
from tiger_cloud.model_artifacts import ModelArtifactCache


class StubRuntime:
    def __init__(self):
        self.models = ["qwen-coder:latest"]
        self.created = []
        self.last_request = None

    async def create_model(self, model_name: str, model_file_path: str) -> None:
        self.created.append((model_name, model_file_path))
        self.models.append(model_name)

    async def probe(self) -> RuntimeProbeResult:
        return RuntimeProbeResult(
            status="ready", runtime="ollama",
            models=sorted(self.models),
            capabilities=["generate", "stream"],
        )

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        self.last_request = request
        return GenerationResult(model=request.model, response="def add(a, b): return a + b")

    async def stream(self, request: GenerationRequest):
        yield "first "
        yield "second"


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({"model-test-token": "tenant-model-test"}))
    monkeypatch.setenv("TIGER_CLOUD_MODEL_HOST_RAM_MB", "8192")
    monkeypatch.setenv("TIGER_CLOUD_MODEL_HOST_VRAM_MB", "0")
    runtime = StubRuntime()
    repository = InMemoryRegistry()
    cache = ModelArtifactCache(tmp_path / "model-cache", max_bytes=1024)
    payload = b"verified test model"
    manifest = ModelManifest(
        model_id="qwen-coder", revision="rev-1", license="Apache-2.0",
        model_format="gguf", context_length=4096,
        checksum_sha256=hashlib.sha256(payload).hexdigest(),
        required_ram_mb=2048, required_vram_mb=0, runtime="ollama",
        capabilities=("chat", "code"),
    )
    asyncio.run(cache.install(manifest, _chunks(payload), tenant_id="tenant-model-test"))
    monkeypatch.setattr(app_module, "model_runtime", runtime)
    monkeypatch.setattr(app_module, "repository", repository)
    monkeypatch.setattr(app_module, "model_cache", cache)
    client = TestClient(app_module.app)
    registration = client.post(
        "/api/v1/models",
        json={
            "manifest": {
                "model_id": "qwen-coder", "revision": "rev-1", "license": "Apache-2.0",
                "model_format": "gguf", "context_length": 4096,
                "checksum_sha256": hashlib.sha256(payload).hexdigest(), "required_ram_mb": 2048,
                "required_vram_mb": 0, "runtime": "ollama",
                "capabilities": ["chat", "code"],
            },
            "runtime_model_name": "qwen-coder:latest",
        },
        headers={"Authorization": "Bearer model-test-token"},
    )
    assert registration.status_code == 201
    activation = client.post("/api/v1/models/qwen-coder/activate", headers={"Authorization": "Bearer model-test-token"})
    assert activation.status_code == 200
    return client


async def _chunks(payload):
    yield payload


def auth():
    return {"Authorization": "Bearer model-test-token"}


def test_model_generate_requires_auth(client):
    response = client.post("/api/v1/models/generate", json={"model": "qwen", "prompt": "write code"})
    assert response.status_code == 401


def test_model_generate_returns_provider_neutral_result(client):
    response = client.post(
        "/api/v1/models/generate",
        json={"model": "qwen-coder", "prompt": "write a function"},
        headers=auth(),
    )
    assert response.status_code == 200
    assert response.json()["model"].startswith("tiger-")
    assert response.json()["response"].startswith("def add")


def test_model_stream_returns_server_sent_events(client):
    response = client.post(
        "/api/v1/models/stream",
        json={"model": "qwen-coder", "prompt": "write a function"},
        headers=auth(),
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert 'data: {"text": "first "}' in response.text
    assert 'data: {"text": "second"}' in response.text
    assert "event: done" in response.text


def test_model_endpoint_rejects_invalid_generation_limits(client):
    response = client.post(
        "/api/v1/models/generate",
        json={"model": "qwen", "prompt": "x", "max_tokens": 100000},
        headers=auth(),
    )
    assert response.status_code == 422



def test_model_probe_requires_auth(client):
    response = client.get("/api/v1/models/probe")
    assert response.status_code == 401


def test_model_probe_reports_models_and_capabilities_without_runtime_url(client):
    response = client.get("/api/v1/models/probe", headers=auth())
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["runtime"] == "ollama"
    assert len(body["models"]) == 1
    assert body["models"][0].startswith("tiger-")
    assert body["capabilities"] == ["generate", "stream"]
    assert "url" not in body


def test_model_generation_rejects_unregistered_model(client):
    response = client.post(
        "/api/v1/models/generate",
        json={"model": "not-owned", "prompt": "write code"},
        headers=auth(),
    )
    assert response.status_code == 404


def test_model_registry_is_tenant_scoped(client, monkeypatch):
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({
        "model-test-token": "tenant-model-test",
        "other-token": "tenant-other",
    }))
    own = client.get("/api/v1/models", headers=auth())
    other = client.get("/api/v1/models", headers={"Authorization": "Bearer other-token"})
    assert own.status_code == 200
    assert [item["model_id"] for item in own.json()] == ["qwen-coder"]
    assert other.status_code == 200
    assert other.json() == []


def test_model_generation_maps_public_id_to_private_runtime_name(client):
    response = client.post(
        "/api/v1/models/generate",
        json={"model": "qwen-coder", "prompt": "write a function"},
        headers=auth(),
    )
    assert response.status_code == 200
    assert response.json()["model"].startswith("tiger-")


def test_model_probe_hides_models_not_registered_to_requesting_tenant(client, monkeypatch):
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({
        "model-test-token": "tenant-model-test",
        "other-token": "tenant-other",
    }))
    response = client.get(
        "/api/v1/models/probe",
        headers={"Authorization": "Bearer other-token"},
    )
    assert response.status_code == 200
    assert response.json()["models"] == []


def test_generation_fails_closed_when_registered_model_is_not_loaded(client, monkeypatch):
    class EmptyRuntime(StubRuntime):
        async def probe(self):
            return RuntimeProbeResult(
                status="ready", runtime="ollama", models=[],
                capabilities=["generate", "stream"],
            )

    monkeypatch.setattr(app_module, "model_runtime", EmptyRuntime())
    response = client.post(
        "/api/v1/models/generate",
        json={"model": "qwen-coder", "prompt": "write code"},
        headers=auth(),
    )
    assert response.status_code == 503
    assert response.json()["detail"] == "registered model is not loaded in the model runtime"


def test_model_activation_requires_verified_tenant_artifact_and_marks_ready(client):
    repository = app_module.repository
    registered = repository.get_model("qwen-coder", tenant_id="tenant-model-test")
    repository.update_model(registered.model_copy(update={"status": "registered"}))

    response = client.post("/api/v1/models/qwen-coder/activate", headers=auth())
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "ready"
    assert result["model_name"].startswith("tiger-")
    created_name, created_path = app_module.model_runtime.created[-1]
    assert created_name == result["model_name"]
    assert created_path.endswith("/tenant-model-test/qwen-coder/rev-1/model.gguf")


def test_model_activation_fails_when_tenant_artifact_is_missing(client):
    asyncio.run(app_module.model_cache.delete("qwen-coder", "rev-1", tenant_id="tenant-model-test"))
    response = client.post("/api/v1/models/qwen-coder/activate", headers=auth())
    assert response.status_code == 409


def test_registered_model_cannot_generate_until_activated(client):
    registered = app_module.repository.get_model("qwen-coder", tenant_id="tenant-model-test")
    app_module.repository.update_model(registered.model_copy(update={"status": "registered"}))
    response = client.post(
        "/api/v1/models/generate",
        json={"model": "qwen-coder", "prompt": "write code"},
        headers=auth(),
    )
    assert response.status_code == 404


def test_model_activation_rejects_model_exceeding_measured_ram_budget(client, monkeypatch):
    record = app_module.repository.get_model("qwen-coder", tenant_id="tenant-model-test")
    app_module.repository.update_model(record.model_copy(update={"status": "registered", "required_ram_mb": 16384}))
    monkeypatch.setenv("TIGER_CLOUD_MODEL_HOST_RAM_MB", "8192")
    before = len(app_module.model_runtime.created)
    response = client.post("/api/v1/models/qwen-coder/activate", headers=auth())
    assert response.status_code == 422
    assert "RAM requirement exceeds" in response.json()["detail"]
    assert len(app_module.model_runtime.created) == before


def test_model_activation_fails_closed_without_measured_host_ram_budget(client, monkeypatch):
    record = app_module.repository.get_model("qwen-coder", tenant_id="tenant-model-test")
    app_module.repository.update_model(record.model_copy(update={"status": "registered"}))
    monkeypatch.delenv("TIGER_CLOUD_MODEL_HOST_RAM_MB")
    response = client.post("/api/v1/models/qwen-coder/activate", headers=auth())
    assert response.status_code == 503
    assert "RAM budget is not configured" in response.json()["detail"]


def test_openai_compatible_models_endpoint_lists_only_ready_tenant_models(client):
    response = client.get("/v1/models", headers=auth())
    assert response.status_code == 200
    assert response.json()["object"] == "list"
    assert [item["id"] for item in response.json()["data"]] == ["qwen-coder"]


def test_openai_compatible_chat_completions_maps_tenant_model_and_messages(client):
    response = client.post(
        "/v1/chat/completions",
        headers=auth(),
        json={
            "model": "qwen-coder",
            "messages": [
                {"role": "system", "content": "You are a coding assistant."},
                {"role": "user", "content": "Write a function that adds two numbers."},
            ],
            "max_tokens": 128,
            "temperature": 0.1,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["object"] == "chat.completion"
    assert body["model"] == "qwen-coder"
    assert body["choices"][0]["message"]["content"].startswith("def add")
    assert app_module.model_runtime.last_request.model.startswith("tiger-")
    assert "USER: Write a function" in app_module.model_runtime.last_request.prompt
    assert app_module.model_runtime.last_request.system == "You are a coding assistant."


def test_openai_compatible_chat_stream_returns_standard_sse(client):
    response = client.post(
        "/v1/chat/completions",
        headers=auth(),
        json={
            "model": "qwen-coder",
            "messages": [{"role": "user", "content": "Say hello"}],
            "stream": True,
        },
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert '"object": "chat.completion.chunk"' in response.text
    assert "data: [DONE]" in response.text


def test_openai_compatible_chat_requires_tenant_authentication(client):
    response = client.post(
        "/v1/chat/completions",
        json={"model": "qwen-coder", "messages": [{"role": "user", "content": "hello"}]},
    )
    assert response.status_code == 401


def test_openai_compatible_chat_rejects_unowned_model(client):
    response = client.post(
        "/v1/chat/completions",
        headers=auth(),
        json={"model": "other-tenant-model", "messages": [{"role": "user", "content": "hello"}]},
    )
    assert response.status_code == 404


def test_openai_compatible_models_endpoint_hides_unactivated_registrations(client):
    registered = app_module.repository.get_model("qwen-coder", tenant_id="tenant-model-test")
    app_module.repository.update_model(registered.model_copy(update={"status": "registered"}))
    response = client.get("/v1/models", headers=auth())
    assert response.status_code == 200
    assert response.json()["data"] == []
