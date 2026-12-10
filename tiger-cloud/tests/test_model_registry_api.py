from fastapi.testclient import TestClient

from tiger_cloud import app as app_module


def model_payload(model_id="qwen-small"):
    return {
        "model_id": model_id,
        "tenant_id": "spoofed-tenant",
        "model_name": "Qwen small quantized",
        "provider": "self-hosted",
        "revision": "v1",
        "license": "Apache-2.0",
        "model_format": "gguf",
        "quantization": "Q4_K_M",
        "context_length": 4096,
        "checksum_sha256": "a" * 64,
        "required_ram_mb": 2048,
        "required_vram_mb": 0,
        "capabilities": ["chat", "coding"],
        "status": "registered",
    }


def test_model_registry_api_enforces_tenant_scope_and_ignores_spoofed_tenant(monkeypatch):
    monkeypatch.setenv(
        "TIGER_CLOUD_TENANT_TOKENS",
        '{"token-a":"tenant-a","token-b":"tenant-b"}',
    )
    client = TestClient(app_module.app)
    response = client.post(
        "/api/v1/model-registry",
        headers={"Authorization": "Bearer token-a"},
        json=model_payload("registry-tenant-test"),
    )
    assert response.status_code == 201
    assert response.json()["tenant_id"] == "tenant-a"

    own = client.get(
        "/api/v1/model-registry",
        headers={"Authorization": "Bearer token-a"},
    )
    other = client.get(
        "/api/v1/model-registry",
        headers={"Authorization": "Bearer token-b"},
    )
    assert [item["model_id"] for item in own.json()] == ["registry-tenant-test"]
    assert other.json() == []

    hidden = client.get(
        "/api/v1/model-registry/registry-tenant-test",
        headers={"Authorization": "Bearer token-b"},
    )
    assert hidden.status_code == 404


def test_model_registry_api_requires_auth_and_valid_checksum(monkeypatch):
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", '{"token-a":"tenant-a"}')
    client = TestClient(app_module.app)
    assert client.get("/api/v1/model-registry").status_code == 401

    payload = model_payload("invalid-checksum-test")
    payload["checksum_sha256"] = "not-a-checksum"
    response = client.post(
        "/api/v1/model-registry",
        headers={"Authorization": "Bearer token-a"},
        json=payload,
    )
    assert response.status_code == 422


def test_model_registry_duplicate_is_rejected(monkeypatch):
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", '{"token-a":"tenant-a"}')
    client = TestClient(app_module.app)
    headers = {"Authorization": "Bearer token-a"}
    assert client.post(
        "/api/v1/model-registry", headers=headers,
        json=model_payload("registry-duplicate-test"),
    ).status_code == 201
    duplicate = client.post(
        "/api/v1/model-registry", headers=headers,
        json=model_payload("registry-duplicate-test"),
    )
    assert duplicate.status_code == 409
