import pytest
from fastapi.testclient import TestClient

from tiger_cloud.app import app
from tiger_cloud.registry import registry


@pytest.fixture(autouse=True)
def reset_registry(monkeypatch):
    registry._services.clear()
    registry._deployments.clear()
    registry._audit_events.clear()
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
    assert response.json()["state"] == "requested"
    audit = client.get("/api/v1/audit-events", headers=headers())
    assert audit.status_code == 200
    assert [event["event_type"] for event in audit.json()] == ["deployment.created", "service.registered"]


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


def test_service_can_be_updated_and_retired_but_not_reactivated(client):
    created = client.post(
        "/api/v1/services",
        json={"service_id": "catalog", "name": "Catalog"},
        headers=headers(),
    )
    assert created.status_code == 201
    updated = client.put(
        "/api/v1/services/catalog",
        json={"name": "Catalog API", "endpoint": "https://catalog.internal"},
        headers=headers(),
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Catalog API"
    retired = client.delete("/api/v1/services/catalog", headers=headers())
    assert retired.status_code == 200
    assert retired.json()["status"] == "retired"
    blocked = client.put(
        "/api/v1/services/catalog",
        json={"name": "Catalog API v2"},
        headers=headers(),
    )
    assert blocked.status_code == 409


def test_retired_service_cannot_receive_new_deployments(client):
    client.post(
        "/api/v1/services",
        json={"service_id": "old-service", "name": "Old"},
        headers=headers(),
    )
    client.delete("/api/v1/services/old-service", headers=headers())
    response = client.post(
        "/api/v1/deployments",
        json={"deployment_id": "deploy-old", "service_id": "old-service"},
        headers=headers(),
    )
    assert response.status_code == 404


def test_service_heartbeat_is_recorded_and_audited(client):
    created = client.post(
        "/api/v1/services",
        json={"service_id": "heartbeat-api", "name": "Heartbeat API"},
        headers=headers(),
    )
    assert created.status_code == 201
    response = client.post("/api/v1/services/heartbeat-api/heartbeat", headers=headers())
    assert response.status_code == 200
    assert response.json()["last_heartbeat"] is not None
    audit = client.get("/api/v1/audit-events", headers=headers())
    assert audit.status_code == 200
    assert audit.json()[0]["event_type"] == "service.heartbeat"


def test_retired_service_cannot_send_heartbeat(client):
    client.post("/api/v1/services", json={"service_id": "retired-api", "name": "Retired"}, headers=headers())
    client.delete("/api/v1/services/retired-api", headers=headers())
    response = client.post("/api/v1/services/retired-api/heartbeat", headers=headers())
    assert response.status_code == 404


def test_control_token_rotation_accepts_previous_key_during_overlap(client, monkeypatch):
    monkeypatch.setenv("TIGER_CLOUD_API_TOKEN", "new-token")
    monkeypatch.setenv("TIGER_CLOUD_API_PREVIOUS_TOKENS", '["old-token"]')
    response = client.get("/api/v1/services", headers={"Authorization": "Bearer old-token"})
    assert response.status_code == 200
    response = client.get("/api/v1/services", headers={"Authorization": "Bearer new-token"})
    assert response.status_code == 200


def test_invalid_token_rotation_configuration_fails_closed(client, monkeypatch):
    monkeypatch.setenv("TIGER_CLOUD_API_PREVIOUS_TOKENS", "not-json")
    response = client.get("/api/v1/services", headers=headers())
    assert response.status_code == 503
