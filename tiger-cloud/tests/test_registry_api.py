import pytest
from fastapi.testclient import TestClient

from tiger_cloud.app import app
from tiger_cloud.registry import registry


@pytest.fixture(autouse=True)
def reset_registry(monkeypatch):
    registry._services.clear()
    registry._deployments.clear()\n    registry._audit_events.clear()
    monkeypatch.setenv("TIGER_CLOUD_API_TOKEN", "test-secret-token")


@pytest.fixture
def client():
    return TestClient(app)


def headers():
    return {"Authorization": "Bearer test-secret-token"}


def test_control_routes_require_auth(client):
    response = client.get("/api/v1/services")
    assert response.status_code == 401


def test_control_routes_fail_closed_without_configured_token(client, monkeypatch):
    monkeypatch.delenv("TIGER_CLOUD_API_TOKEN")
    response = client.get("/api/v1/services")
    assert response.status_code == 503


def test_register_service_and_create_deployment(client):
    response = client.post(
        "/api/v1/services",
        json={"service_id": "model-runtime", "name": "Model Runtime"},
        headers=headers(),
    )
    assert response.status_code == 201
    response = client.post(
        "/api/v1/deployments",
        json={"deployment_id": "deploy-001", "service_id": "model-runtime", "revision": "abc123"},
        headers=headers(),
    )
    assert response.status_code == 201
    assert response.json()["state"] == "requested"\n    audit = client.get("/api/v1/audit-events", headers=headers())\n    assert audit.status_code == 200\n    assert [event["event_type"] for event in audit.json()] == ["deployment.created", "service.registered"]


def test_deployment_state_machine_rejects_skipped_transition(client):
    client.post(
        "/api/v1/services",
        json={"service_id": "api", "name": "API"},
        headers=headers(),
    )
    client.post(
        "/api/v1/deployments",
        json={"deployment_id": "d-1", "service_id": "api"},
        headers=headers(),
    )
    invalid = client.post(
        "/api/v1/deployments/d-1/transitions",
        json={"state": "healthy"},
        headers=headers(),
    )
    assert invalid.status_code == 409
    for state in ["validating", "building", "deploying", "healthy"]:
        response = client.post(
            "/api/v1/deployments/d-1/transitions",
            json={"state": state},
            headers=headers(),
        )
        assert response.status_code == 200
        assert response.json()["state"] == state
