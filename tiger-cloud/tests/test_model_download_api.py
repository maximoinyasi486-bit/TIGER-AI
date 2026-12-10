import hashlib
import json

import httpx
import pytest
from fastapi.testclient import TestClient

import tiger_cloud.app as app_module
from tiger_cloud.model_artifacts import ModelArtifactCache
from tiger_cloud.model_download import AllowlistedModelDownloader
from tiger_cloud.model_runtime import ModelManifest


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({"download-token": "tenant-download"}))
    cache = ModelArtifactCache(tmp_path / "cache", max_bytes=1024)
    payload = b"downloaded-model"
    downloader = AllowlistedModelDownloader(
        cache,
        allowed_hosts={"huggingface.co"},
        transport=httpx.MockTransport(lambda request: httpx.Response(200, content=payload)),
    )
    monkeypatch.setattr(app_module, "model_downloader", downloader)
    return TestClient(app_module.app), payload


def test_acquire_endpoint_downloads_verified_model_for_authenticated_tenant(client):
    api, payload = client
    manifest = ModelManifest(
        model_id="download-test", revision="r1", license="Apache-2.0",
        model_format="gguf", context_length=4096,
        checksum_sha256=hashlib.sha256(payload).hexdigest(),
        required_ram_mb=1024, required_vram_mb=0,
        runtime="llama.cpp", capabilities=("code",),
    )
    response = api.post(
        "/api/v1/models/acquire",
        json={"manifest": manifest.model_dump(), "source_url": "https://huggingface.co/org/model.gguf"},
        headers={"Authorization": "Bearer download-token"},
    )
    assert response.status_code == 200
    assert response.json()["size_bytes"] == len(payload)


def test_acquire_endpoint_requires_auth(client):
    api, payload = client
    manifest = ModelManifest(
        model_id="download-test", revision="r1", license="Apache-2.0",
        model_format="gguf", context_length=4096,
        checksum_sha256=hashlib.sha256(payload).hexdigest(),
        required_ram_mb=1024, required_vram_mb=0,
        runtime="llama.cpp", capabilities=("code",),
    )
    response = api.post(
        "/api/v1/models/acquire",
        json={"manifest": manifest.model_dump(), "source_url": "https://huggingface.co/org/model.gguf"},
    )
    assert response.status_code == 401
