import hashlib
import json

import pytest
from fastapi.testclient import TestClient

import tiger_cloud.app as app_module
from tiger_cloud.model_artifacts import ModelArtifactCache
from tiger_cloud.model_runtime import ModelManifest


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({
        "tenant-a-token": "tenant-a", "tenant-b-token": "tenant-b"
    }))
    monkeypatch.setattr(app_module, "model_cache", ModelArtifactCache(tmp_path / "cache", max_bytes=1024))
    return TestClient(app_module.app)


def auth(token="tenant-a-token"):
    return {"Authorization": f"Bearer {token}"}


def manifest(payload):
    return ModelManifest(
        model_id="coder-small", revision="rev-1", license="Apache-2.0",
        model_format="gguf", context_length=4096,
        checksum_sha256=hashlib.sha256(payload).hexdigest(),
        required_ram_mb=2048, required_vram_mb=0,
        runtime="llama.cpp", capabilities=("chat", "code"),
    )


def test_artifact_upload_requires_auth(client):
    response = client.put(
        "/api/v1/models/artifacts/coder-small/rev-1",
        content=b"weights",
        headers={"X-Model-Manifest": manifest(b"weights").model_dump_json()},
    )
    assert response.status_code == 401


def test_artifact_upload_verifies_manifest_and_scopes_by_tenant(client):
    payload = b"tiny-model-weights"
    headers = {**auth(), "X-Model-Manifest": manifest(payload).model_dump_json()}
    uploaded = client.put("/api/v1/models/artifacts/coder-small/rev-1", content=payload, headers=headers)
    assert uploaded.status_code == 200
    assert uploaded.json()["size_bytes"] == len(payload)
    denied_delete = client.delete("/api/v1/models/artifacts/coder-small/rev-1", headers=auth("tenant-b-token"))
    assert denied_delete.status_code == 200
    assert denied_delete.json() == {"deleted": False}
    deleted = client.delete("/api/v1/models/artifacts/coder-small/rev-1", headers=auth())
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True}


def test_artifact_upload_rejects_checksum_mismatch(client):
    headers = {**auth(), "X-Model-Manifest": manifest(b"expected").model_dump_json()}
    response = client.put(
        "/api/v1/models/artifacts/coder-small/rev-1",
        content=b"tampered",
        headers=headers,
    )
    assert response.status_code == 400
    assert "SHA-256" in response.json()["detail"]


def test_artifact_upload_rejects_manifest_identity_mismatch(client):
    payload = b"weights"
    bad = manifest(payload).model_copy(update={"model_id": "another-model"})
    response = client.put(
        "/api/v1/models/artifacts/coder-small/rev-1",
        content=payload,
        headers={**auth(), "X-Model-Manifest": bad.model_dump_json()},
    )
    assert response.status_code == 400
