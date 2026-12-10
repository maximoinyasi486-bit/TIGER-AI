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
        assert listed.json()[0]["service_id"] == "worker"\n        audit = client.get("/api/v1/audit-events", headers=headers)\n        assert audit.status_code == 200\n        assert audit.json()[0]["event_type"] == "service.registered"
    finally:
        repository.close()
