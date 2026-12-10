import os

from fastapi.testclient import TestClient

from tiger_cloud import app as app_module
from tiger_cloud.model_engine import InferenceResult


class FakeRuntime:
    def generate(self, request):
        return InferenceResult(model_id="test-model", text="hello from model", latency_ms=3)


def test_model_inference_api_is_authenticated_and_returns_safe_metadata(monkeypatch):
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", '{"test-token":"tenant-a"}')
    monkeypatch.setattr(app_module, "model_runtime", FakeRuntime())
    client = TestClient(app_module.app)
    assert client.post("/api/v1/models/infer", json={"prompt": "hello"}).status_code == 401
    response = client.post(
        "/api/v1/models/infer", headers={"Authorization": "Bearer test-token"},
        json={"prompt": "hello"},
    )
    assert response.status_code == 200
    assert response.json() == {
        "model_id": "test-model", "text": "hello from model",
        "latency_ms": 3, "finish_reason": None,
    }


def test_model_inference_api_fails_closed_without_runtime(monkeypatch):
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", '{"test-token":"tenant-a"}')
    monkeypatch.setattr(app_module, "model_runtime", None)
    client = TestClient(app_module.app)
    response = client.post(
        "/api/v1/models/infer", headers={"Authorization": "Bearer test-token"},
        json={"prompt": "hello"},
    )
    assert response.status_code == 503


def test_model_health_endpoint_reports_private_runtime_readiness(monkeypatch):
    class ReachableRuntime(FakeRuntime):
        def check_health(self):
            return True

    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", '{"test-token":"tenant-a"}')
    monkeypatch.setattr(app_module, "model_runtime", ReachableRuntime())
    client = TestClient(app_module.app)
    assert client.get("/api/v1/models/health").status_code == 401
    response = client.get(
        "/api/v1/models/health",
        headers={"Authorization": "Bearer test-token"},
    )
    assert response.status_code == 200
    assert response.json() == {
        "configured": True, "reachable": True, "status": "ready",
    }


def test_model_health_endpoint_does_not_claim_unconfigured_runtime_is_ready(monkeypatch):
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", '{"test-token":"tenant-a"}')
    monkeypatch.setattr(app_module, "model_runtime", None)
    client = TestClient(app_module.app)
    response = client.get(
        "/api/v1/models/health",
        headers={"Authorization": "Bearer test-token"},
    )
    assert response.status_code == 200
    assert response.json() == {
        "configured": False, "reachable": False, "status": "not_configured",
    }


def test_streaming_inference_api_is_authenticated_and_emits_sse_frames(monkeypatch):
    class StreamingRuntime(FakeRuntime):
        def generate_stream(self, request):
            yield "hello"
            yield " world"

    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", '{"test-token":"tenant-a"}')
    monkeypatch.setattr(app_module, "model_runtime", StreamingRuntime())
    client = TestClient(app_module.app)
    assert client.post(
        "/api/v1/models/infer/stream", json={"prompt": "hello"}
    ).status_code == 401
    response = client.post(
        "/api/v1/models/infer/stream",
        headers={"Authorization": "Bearer test-token"},
        json={"prompt": "hello"},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert 'data: {"text": "hello"}' in response.text
    assert 'data: {"text": " world"}' in response.text
    assert "data: [DONE]" in response.text


def test_streaming_inference_api_returns_safe_error_event(monkeypatch):
    from tiger_cloud.model_engine import ModelRuntimeError

    class BrokenStreamingRuntime(FakeRuntime):
        def generate_stream(self, request):
            raise ModelRuntimeError("sensitive provider details")
            yield "unreachable"

    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", '{"test-token":"tenant-a"}')
    monkeypatch.setattr(app_module, "model_runtime", BrokenStreamingRuntime())
    client = TestClient(app_module.app)
    response = client.post(
        "/api/v1/models/infer/stream",
        headers={"Authorization": "Bearer test-token"},
        json={"prompt": "hello"},
    )
    assert response.status_code == 200
    assert "Model streaming failed" in response.text
    assert "sensitive provider details" not in response.text
