from fastapi.testclient import TestClient

from tiger_cloud.app import app

client = TestClient(app)


def test_health_reports_tiger_cloud():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["service"] == "tiger-cloud"


def test_versioned_api_root():
    response = client.get("/api/v1")
    assert response.status_code == 200
    assert response.json()["name"] == "TIGER CLOUD API"



def test_readiness_requires_authentication_configuration(monkeypatch):
    monkeypatch.delenv("TIGER_CLOUD_API_TOKEN", raising=False)
    response = client.get("/ready")
    assert response.status_code == 503


def test_readiness_reports_ready_when_repository_and_auth_are_configured(monkeypatch):
    monkeypatch.setenv("TIGER_CLOUD_API_TOKEN", "readiness-test-token")
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json()["status"] == "ready"


def test_readiness_rejects_invalid_tenant_token_configuration(monkeypatch):
    monkeypatch.delenv("TIGER_CLOUD_API_TOKEN", raising=False)
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", "invalid-json")
    response = client.get("/ready")
    assert response.status_code == 503
