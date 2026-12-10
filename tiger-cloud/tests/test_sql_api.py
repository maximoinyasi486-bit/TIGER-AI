import tiger_cloud.app as app_module
from fastapi.testclient import TestClient

from tiger_cloud.sql_repository import SqlAlchemyRepository


def test_api_uses_configured_durable_repository(monkeypatch, tmp_path):
    repository = SqlAlchemyRepository(f"sqlite:///{tmp_path / 'api.db'}", create_schema=True)
    monkeypatch.setattr(app_module, "repository", repository)
    monkeypatch.setenv("TIGER_CLOUD_API_TOKEN", "api-test-token")
    client = TestClient(app_module.app)
    headers = {"Authorization": "Bearer api-test-token"}
    try:
        created = client.post("/api/v1/services", json={"service_id": "worker", "name": "Worker"}, headers=headers)
        assert created.status_code == 201
        listed = client.get("/api/v1/services", headers=headers)
        assert listed.status_code == 200
        assert listed.json()[0]["service_id"] == "worker"
        heartbeat = client.post("/api/v1/services/worker/heartbeat", headers=headers)
        assert heartbeat.status_code == 200
        assert heartbeat.json()["last_heartbeat"] is not None
        updated = client.put("/api/v1/services/worker", json={"name": "Worker v2", "labels": {"tier": "backend"}}, headers=headers)
        assert updated.status_code == 200
        assert updated.json()["name"] == "Worker v2"
        retired = client.delete("/api/v1/services/worker", headers=headers)
        assert retired.status_code == 200
        assert retired.json()["status"] == "retired"
        audit = client.get("/api/v1/audit-events", headers=headers)
        assert audit.status_code == 200
        assert [event["event_type"] for event in audit.json()] == ["service.retired", "service.updated", "service.heartbeat", "service.registered"]
    finally:
        repository.close()


def test_readiness_checks_configured_sql_repository(monkeypatch, tmp_path):
    repository = SqlAlchemyRepository(f"sqlite:///{tmp_path / 'ready.db'}", create_schema=True)
    monkeypatch.setattr(app_module, "repository", repository)
    monkeypatch.setenv("TIGER_CLOUD_API_TOKEN", "ready-token")
    try:
        response = TestClient(app_module.app).get("/ready")
        assert response.status_code == 200
        assert response.json()["status"] == "ready"
    finally:
        repository.close()
