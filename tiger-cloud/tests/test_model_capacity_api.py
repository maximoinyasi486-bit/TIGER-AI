import json
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import tiger_cloud.app as app_module
from tiger_cloud.domain import ModelRegistryRecord
from tiger_cloud.host_capacity import GPUDevice, HostCapacityReport
from tiger_cloud.sql_repository import SqlAlchemyRepository


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({
        "tenant-a-token": "tenant-a", "tenant-b-token": "tenant-b",
    }))
    repo = SqlAlchemyRepository(f"sqlite:///{tmp_path / 'capacity-api.db'}", create_schema=True)
    now = datetime.now(timezone.utc)
    repo.register_model(ModelRegistryRecord(
        model_id="coder-large", tenant_id="tenant-a", model_name="Coder Large",
        provider="ollama", required_ram_mb=4096, required_vram_mb=8000,
        capabilities=["chat", "code"], status="registered", created_at=now,
    ))
    repo.register_model_host(
        host_id="host-a", tenant_id="tenant-a", node_id="gpu-node-a",
        credential_hash="a" * 64, created_at=now,
    )
    repo.activate_model_host(host_id="host-a", tenant_id="tenant-a")
    report = HostCapacityReport(
        node_id="gpu-node-a", observed_at=now, cpu_count=32,
        ram_total_mb=65536, ram_available_mb=48000,
        disk_total_gb=500, disk_free_gb=300,
        gpus=[GPUDevice(name="test-gpu", vram_total_mb=16000, vram_free_mb=12000)],
        gpu_runtime="cuda", runtime_ready=True,
    )
    assert repo.record_model_host_heartbeat(
        tenant_id="tenant-a", credential_hash="a" * 64, report=report,
    )
    monkeypatch.setattr(app_module, "repository", repo)
    yield TestClient(app_module.app)
    repo.close()


def auth(token="tenant-a-token"):
    return {"Authorization": f"Bearer {token}"}


def placement_payload(**overrides):
    payload = {
        "model_id": "coder-large", "required_ram_mb": 4096,
        "required_vram_mb": 8000, "required_cpu_count": 4,
        "required_disk_gb": 50, "require_gpu": True,
    }
    payload.update(overrides)
    return payload


def test_tenant_can_reserve_list_and_release_model_capacity(client):
    reserved = client.post(
        "/api/v1/model-hosts/gpu-node-a/reservations",
        json=placement_payload(), headers=auth(),
    )
    assert reserved.status_code == 201
    reservation_id = reserved.json()["reservation_id"]
    assert reserved.json()["node_id"] == "gpu-node-a"
    assert reserved.json()["expires_at"] is not None
    renewed = client.post(
        f"/api/v1/model-hosts/reservations/{reservation_id}/renew",
        headers=auth(),
    )
    assert renewed.status_code == 200
    assert renewed.json()["renewed"] is True
    assert renewed.json()["expires_at"] is not None
    denied_renewal = client.post(
        f"/api/v1/model-hosts/reservations/{reservation_id}/renew",
        headers=auth("tenant-b-token"),
    )
    assert denied_renewal.status_code == 404
    own = client.get("/api/v1/model-hosts/reservations", headers=auth())
    other = client.get("/api/v1/model-hosts/reservations", headers=auth("tenant-b-token"))
    assert len(own.json()) == 1
    assert other.json() == []
    assert client.delete(
        f"/api/v1/model-hosts/reservations/{reservation_id}",
        headers=auth("tenant-b-token"),
    ).status_code == 404
    released = client.delete(
        f"/api/v1/model-hosts/reservations/{reservation_id}", headers=auth(),
    )
    assert released.status_code == 200
    assert released.json() == {"released": True}


def test_capacity_api_rejects_unregistered_or_underprovisioned_model(client):
    missing = client.post(
        "/api/v1/model-hosts/gpu-node-a/reservations",
        json=placement_payload(model_id="not-registered"), headers=auth(),
    )
    assert missing.status_code == 404
    too_small = client.post(
        "/api/v1/model-hosts/gpu-node-a/reservations",
        json=placement_payload(required_vram_mb=1024), headers=auth(),
    )
    assert too_small.status_code == 422


def test_capacity_api_requires_tenant_authentication(client):
    response = client.post(
        "/api/v1/model-hosts/gpu-node-a/reservations",
        json=placement_payload(),
    )
    assert response.status_code == 401
