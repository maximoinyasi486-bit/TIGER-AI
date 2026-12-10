import json

import pytest
from fastapi.testclient import TestClient

from tiger_cloud.app import app
from tiger_cloud.registry import registry


@pytest.fixture(autouse=True)
def reset_registry(monkeypatch):
    registry._services.clear()
    registry._deployments.clear()
    registry._deployment_jobs.clear()
    registry._audit_events.clear()
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({
        "tenant-a-token": "tenant-a", "tenant-b-token": "tenant-b"
    }))


@pytest.fixture
def client():
    return TestClient(app)


def headers(token="tenant-a-token"):
    return {"Authorization": f"Bearer {token}"}


def test_control_routes_require_auth(client):
    assert client.get("/api/v1/services").status_code == 401


def test_control_routes_fail_closed_without_tenant_token_map(client, monkeypatch):
    monkeypatch.delenv("TIGER_CLOUD_TENANT_TOKENS")
    assert client.get("/api/v1/services").status_code == 503


def test_invalid_tenant_identity_configuration_fails_closed(client, monkeypatch):
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({"bad-token": "tenant with spaces"}))
    response = client.get("/api/v1/services", headers=headers("bad-token"))
    assert response.status_code == 503


def test_register_service_and_create_deployment(client):
    response = client.post("/api/v1/services", json={
        "service_id": "model-runtime", "name": "Model Runtime", "tenant_id": "spoofed"
    }, headers=headers())
    assert response.status_code == 201
    assert response.json()["tenant_id"] == "tenant-a"
    response = client.post("/api/v1/deployments", json={
        "deployment_id": "deploy-001", "service_id": "model-runtime", "revision": "abc123"
    }, headers=headers())
    assert response.status_code == 201
    assert response.json()["tenant_id"] == "tenant-a"
    assert response.json()["state"] == "requested"
    audit = client.get("/api/v1/audit-events", headers=headers())
    assert audit.status_code == 200
    assert [event["event_type"] for event in audit.json()] == ["deployment.created", "service.registered"]


def test_tenant_cannot_list_or_use_another_tenants_resources(client):
    assert client.post("/api/v1/services", json={"service_id": "private-api", "name": "Private API"},
                       headers=headers()).status_code == 201
    assert client.get("/api/v1/services", headers=headers("tenant-b-token")).json() == []
    cross_tenant = client.post("/api/v1/deployments", json={
        "deployment_id": "cross-tenant", "service_id": "private-api"
    }, headers=headers("tenant-b-token"))
    assert cross_tenant.status_code == 404
    assert client.get("/api/v1/audit-events", headers=headers("tenant-b-token")).json() == []


def test_tenant_cannot_transition_another_tenants_deployment(client):
    client.post("/api/v1/services", json={"service_id": "api", "name": "API"}, headers=headers())
    client.post("/api/v1/deployments", json={"deployment_id": "d-1", "service_id": "api"}, headers=headers())
    denied = client.post("/api/v1/deployments/d-1/transitions", json={"state": "validating"},
                         headers=headers("tenant-b-token"))
    assert denied.status_code == 404


def test_deployment_state_machine_rejects_skipped_transition(client):
    client.post("/api/v1/services", json={"service_id": "api", "name": "API"}, headers=headers())
    client.post("/api/v1/deployments", json={"deployment_id": "d-1", "service_id": "api"}, headers=headers())
    invalid = client.post("/api/v1/deployments/d-1/transitions", json={"state": "healthy"}, headers=headers())
    assert invalid.status_code == 409
    for state in ["validating", "building", "deploying", "healthy"]:
        response = client.post("/api/v1/deployments/d-1/transitions", json={"state": state}, headers=headers())
        assert response.status_code == 200
        assert response.json()["state"] == state


def test_tenant_can_list_only_own_deployments(client):
    client.post("/api/v1/services", json={"service_id": "svc-a", "name": "Service A"}, headers=headers())
    client.post("/api/v1/deployments", json={"deployment_id": "dep-a", "service_id": "svc-a"}, headers=headers())
    own = client.get("/api/v1/deployments", headers=headers())
    other = client.get("/api/v1/deployments", headers=headers("tenant-b-token"))
    assert own.status_code == 200
    assert [item["deployment_id"] for item in own.json()] == ["dep-a"]
    assert other.status_code == 200
    assert other.json() == []


def test_deployment_job_queue_api_is_tenant_scoped(client):
    client.post("/api/v1/services", json={"service_id": "queue-svc", "name": "Queue Service"}, headers=headers())
    client.post("/api/v1/deployments", json={"deployment_id": "queue-deploy", "service_id": "queue-svc"}, headers=headers())
    queued = client.post(
        "/api/v1/deployments/queue-deploy/jobs",
        json={"payload": {"revision": "abc123"}, "max_attempts": 2},
        headers=headers(),
    )
    assert queued.status_code == 201
    assert queued.json()["state"] == "queued"
    own = client.get("/api/v1/deployment-jobs", headers=headers())
    other = client.get("/api/v1/deployment-jobs", headers=headers("tenant-b-token"))
    assert len(own.json()) == 1
    assert own.json()[0]["payload"] == {"revision": "abc123"}
    assert other.json() == []


def test_deployment_job_queue_api_requires_existing_tenant_deployment(client):
    response = client.post(
        "/api/v1/deployments/not-owned/jobs", json={}, headers=headers("tenant-b-token"),
    )
    assert response.status_code == 404
