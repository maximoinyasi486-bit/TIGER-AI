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
