from fastapi.testclient import TestClient
import pytest
from backend.app.main import app
from backend.app.task_store import SQLiteTaskStore

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("TIGER_AI_AUTH_SECRET", "test-secret-value-with-at-least-32-bytes")
    app.state.task_store = SQLiteTaskStore(tmp_path / "settings.sqlite3")
    with TestClient(app) as test_client:
        yield test_client
    del app.state.task_store

def register(client, email):
    response = client.post("/auth/register", json={"email": email, "password": "correct-horse-battery-staple"})
    return {"Authorization": "Bearer " + response.json()["access_token"]}

def test_settings_require_auth_and_return_safe_defaults(client):
    assert client.get("/settings/general").status_code == 401
    response = client.get("/settings/general", headers=register(client, "settings@example.com"))
    assert response.status_code == 200
    assert response.json()["preferences"] == {"theme": "dark", "language": "en", "timezone": "UTC", "enter_to_send": True}
    assert response.json()["session"]["secrets_exposed"] is False

def test_settings_save_reload_and_isolate_workspaces(client, tmp_path):
    headers = register(client, "owner@example.com")
    other = register(client, "other@example.com")
    payload = {"theme": "light", "language": "sw", "timezone": "Africa/Dar_es_Salaam", "enter_to_send": False}
    saved = client.put("/settings/general", headers=headers, json=payload)
    assert saved.status_code == 200 and saved.json()["preferences"] == payload
    reopened = SQLiteTaskStore(tmp_path / "settings.sqlite3")
    assert reopened.get_settings(
        client.get("/auth/me", headers=headers).json()["user_id"],
        client.get("/auth/me", headers=headers).json()["workspace_id"],
    )["preferences"] == payload
    with reopened._connect() as connection:
        audit = connection.execute("SELECT event_type FROM settings_audit_events").fetchone()
    assert audit["event_type"] == "settings.general.updated"
    assert client.get("/settings/general", headers=other).json()["preferences"]["theme"] == "dark"

def test_settings_reject_invalid_timezone_and_fields(client):
    headers = register(client, "validation@example.com")
    assert client.put("/settings/general", headers=headers, json={"theme":"dark", "language":"en", "timezone":"Mars/Olympus", "enter_to_send":True}).status_code == 422
    assert client.put("/settings/general", headers=headers, json={"theme":"dark", "language":"en", "timezone":"UTC", "enter_to_send":True, "api_key":"secret"}).status_code == 422
