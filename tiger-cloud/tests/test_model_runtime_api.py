import json

import pytest
from fastapi.testclient import TestClient

import tiger_cloud.app as app_module
from tiger_cloud.model_runtime import GenerationRequest, GenerationResult, RuntimeProbeResult


class StubRuntime:
    async def probe(self) -> RuntimeProbeResult:
        return RuntimeProbeResult(
            status="ready", runtime="ollama",
            models=["qwen-coder:latest"],
            capabilities=["generate", "stream"],
        )

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        return GenerationResult(model=request.model, response="def add(a, b): return a + b")

    async def stream(self, request: GenerationRequest):
        yield "first "
        yield "second"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({"model-test-token": "tenant-model-test"}))
    monkeypatch.setattr(app_module, "model_runtime", StubRuntime())
    return TestClient(app_module.app)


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
    assert response.json()["model"] == "qwen-coder"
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
    assert response.json() == {
        "status": "ready",
        "runtime": "ollama",
        "models": ["qwen-coder:latest"],
        "capabilities": ["generate", "stream"],
    }
    assert "url" not in response.json()
