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
