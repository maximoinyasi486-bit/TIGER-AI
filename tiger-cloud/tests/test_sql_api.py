import json

import tiger_cloud.app as app_module
from fastapi.testclient import TestClient

from tiger_cloud.sql_repository import SqlAlchemyRepository


def test_api_uses_configured_durable_repository(monkeypatch, tmp_path):
    repository = SqlAlchemyRepository(f"sqlite:///{tmp_path / 'api.db'}", create_schema=True)
    monkeypatch.setattr(app_module, "repository", repository)
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({"api-test-token": "api-tenant"}))
    client = TestClient(app_module.app)
    headers = {"Authorization": "Bearer api-test-token"}
    try:
        created = client.post("/api/v1/services", json={"service_id": "worker", "name": "Worker"}, headers=headers)
        assert created.status_code == 201
        assert created.json()["tenant_id"] == "api-tenant"
        listed = client.get("/api/v1/services", headers=headers)
        assert listed.status_code == 200
        assert listed.json()[0]["service_id"] == "worker"
        audit = client.get("/api/v1/audit-events", headers=headers)
        assert audit.status_code == 200
        assert audit.json()[0]["event_type"] == "service.registered"
        monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({"other-token": "other-tenant"}))
        other = {"Authorization": "Bearer other-token"}
        assert client.get("/api/v1/services", headers=other).json() == []
        assert client.get("/api/v1/audit-events", headers=other).json() == []
    finally:
        repository.close()


def test_sql_api_lists_deployments_with_tenant_scope(monkeypatch, tmp_path):
    repository = SqlAlchemyRepository(f"sqlite:///{tmp_path / 'deployments.db'}", create_schema=True)
    monkeypatch.setattr(app_module, "repository", repository)
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({
        "tenant-a-token": "tenant-a", "tenant-b-token": "tenant-b",
    }))
    client = TestClient(app_module.app)
    try:
        headers_a = {"Authorization": "Bearer tenant-a-token"}
        headers_b = {"Authorization": "Bearer tenant-b-token"}
        assert client.post("/api/v1/services", json={"service_id": "svc", "name": "Service"}, headers=headers_a).status_code == 201
        assert client.post("/api/v1/deployments", json={"deployment_id": "deploy-a", "service_id": "svc"}, headers=headers_a).status_code == 201
        own = client.get("/api/v1/deployments", headers=headers_a)
        other = client.get("/api/v1/deployments", headers=headers_b)
        assert own.status_code == 200
        assert [item["deployment_id"] for item in own.json()] == ["deploy-a"]
        assert other.status_code == 200
        assert other.json() == []
    finally:
        repository.close()


def test_sql_api_queues_and_lists_deployment_jobs_per_tenant(monkeypatch, tmp_path):
    repository = SqlAlchemyRepository(f"sqlite:///{tmp_path / 'deployment-jobs.db'}", create_schema=True)
    monkeypatch.setattr(app_module, "repository", repository)
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({
        "tenant-a-token": "tenant-a", "tenant-b-token": "tenant-b",
    }))
    client = TestClient(app_module.app)
    try:
        headers_a = {"Authorization": "Bearer tenant-a-token"}
        headers_b = {"Authorization": "Bearer tenant-b-token"}
        assert client.post("/api/v1/services", json={"service_id": "svc", "name": "Service"}, headers=headers_a).status_code == 201
        assert client.post("/api/v1/deployments", json={"deployment_id": "deploy-a", "service_id": "svc"}, headers=headers_a).status_code == 201
        queued = client.post("/api/v1/deployments/deploy-a/jobs", json={"payload": {"source": "git"}}, headers=headers_a)
        assert queued.status_code == 201
        assert client.get("/api/v1/deployment-jobs", headers=headers_a).json()[0]["state"] == "queued"
        assert client.get("/api/v1/deployment-jobs", headers=headers_b).json() == []
    finally:
        repository.close()


def test_artifact_attestation_api_is_authenticated_and_tenant_scoped(monkeypatch, tmp_path):
    from datetime import datetime, timezone

    repository = SqlAlchemyRepository(f"sqlite:///{tmp_path / 'artifact-attestations.db'}", create_schema=True)
    monkeypatch.setattr(app_module, "repository", repository)
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({
        "tenant-a-token": "tenant-a", "tenant-b-token": "tenant-b",
    }))
    client = TestClient(app_module.app)
    digest = "d" * 64
    record = {
        "tenant_id": "tenant-a", "artifact_sha256": digest, "size_bytes": 256,
        "content_type": "application/zip", "builder_id": "trusted-builder",
        "source_revision": "revision-123",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "key_id": "key-v2", "signature": "e" * 64,
    }
    try:
        repository.store_artifact_attestation(tenant_id="tenant-a", attestation=record)
        own = client.get(
            f"/api/v1/deployment-artifacts/{digest}/attestations",
            headers={"Authorization": "Bearer tenant-a-token"},
        )
        other = client.get(
            f"/api/v1/deployment-artifacts/{digest}/attestations",
            headers={"Authorization": "Bearer tenant-b-token"},
        )
        assert own.status_code == 200 and len(own.json()) == 1
        assert other.status_code == 200 and other.json() == []
        invalid = client.get(
            "/api/v1/deployment-artifacts/not-a-digest/attestations",
            headers={"Authorization": "Bearer tenant-a-token"},
        )
        assert invalid.status_code == 422
        unauthorized = client.get(f"/api/v1/deployment-artifacts/{digest}/attestations")
        assert unauthorized.status_code == 401
    finally:
        repository.close()
