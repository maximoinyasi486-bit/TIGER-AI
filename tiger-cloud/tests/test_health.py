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


def test_dashboard_serves_control_center():
    response = client.get("/dashboard")
    assert response.status_code == 200
    assert "TIGER CLOUD" in response.text
    assert "id=\"menu\"" in response.text
    assert "data-page=\"gpu\"" in response.text
    assert "/api/v1/deployments" in response.text
    assert "/api/v1/deployment-jobs?limit=100" in response.text
    assert 'id="deployment-jobs-table"' in response.text
    assert "/api/v1/audit-events?limit=100" in response.text
    assert "/api/v1/storage/usage" in response.text
    assert "/api/v1/storage/reconcile" in response.text
    assert 'id="storage-reconcile"' in response.text
    assert "id=\"deployment-table\"" in response.text
    assert "id=\"activity-table\"" in response.text
