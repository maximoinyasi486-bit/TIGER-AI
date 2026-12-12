import base64
import os

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.task_store import SQLiteTaskStore


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("TIGER_AI_AUTH_SECRET", "test-secret-value-with-at-least-32-bytes")
    monkeypatch.setenv(
        "TIGER_AI_CONNECTOR_ENCRYPTION_KEY",
        base64.urlsafe_b64encode(os.urandom(32)).decode(),
    )
    monkeypatch.setenv("TIGER_AI_DATABASE_PATH", str(tmp_path / "connectors-api.sqlite3"))
    app.state.task_store = SQLiteTaskStore(tmp_path / "connectors-api.sqlite3")
    if hasattr(app.state, "connector_store"):
        del app.state.connector_store
    with TestClient(app) as test_client:
        yield test_client
    for name in ("task_store", "connector_store"):
        if hasattr(app.state, name):
            delattr(app.state, name)


def register(client, email):
    response = client.post(
        "/auth/register",
        json={"email": email, "password": "correct-horse-battery-staple"},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def create_github(client, headers):
    return client.post(
        "/connectors",
        headers=headers,
        json={
            "provider": "github",
            "display_name": "My GitHub",
            "credential": "test-token-never-return-this",
            "scopes": ["repo", "read:user"],
        },
    )


def test_connector_api_requires_auth(client):
    assert client.get("/connectors").status_code == 401
    assert client.post("/connectors", json={}).status_code == 401
    assert client.get("/connectors/audit").status_code == 401


def test_create_list_and_audit_never_expose_credentials(client):
    headers = register(client, "connector-api@example.com")
    created = create_github(client, headers)
    assert created.status_code == 201, created.text
    data = created.json()
    assert data["provider"] == "github"
    assert data["status"] == "configured"
    assert "credential" not in data
    assert "encrypted_secret" not in data
    assert "test-token-never-return-this" not in created.text

    listed = client.get("/connectors", headers=headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["connector_id"] == data["connector_id"]
    assert "test-token-never-return-this" not in listed.text

    audit = client.get("/connectors/audit", headers=headers)
    assert audit.status_code == 200
    assert audit.json()[0]["action"] == "credential_created"
    assert "test-token-never-return-this" not in audit.text


def test_connectors_are_workspace_scoped(client):
    alice = register(client, "alice-connector@example.com")
    bob = register(client, "bob-connector@example.com")
    created = create_github(client, alice)
    assert created.status_code == 201, created.text
    connector_id = created.json()["connector_id"]

    assert client.get("/connectors", headers=bob).json() == []
    assert client.delete(f"/connectors/{connector_id}", headers=bob).status_code == 404
    assert client.post(f"/connectors/{connector_id}/check", headers=bob).status_code == 404


def test_github_check_marks_connected_only_after_success(client, monkeypatch):
    headers = register(client, "github-check@example.com")
    created = create_github(client, headers)
    assert created.status_code == 201, created.text
    connector_id = created.json()["connector_id"]

    class FakeResponse:
        status_code = 200

    class FakeAsyncClient:
        def __init__(self, **kwargs):
            assert kwargs["timeout"] == 10.0
            assert kwargs["follow_redirects"] is False

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url, headers):
            assert url == "https://api.github.com/user"
            assert headers["Authorization"] == "Bearer test-token-never-return-this"
            return FakeResponse()

    monkeypatch.setattr("backend.app.main.httpx.AsyncClient", FakeAsyncClient)

    checked = client.post(f"/connectors/{connector_id}/check", headers=headers)
    assert checked.status_code == 200, checked.text
    assert checked.json()["connected"] is True
    assert checked.json()["connector"]["status"] == "connected"
    assert "test-token-never-return-this" not in checked.text


def test_unsupported_provider_check_does_not_claim_connected(client):
    headers = register(client, "other-provider@example.com")
    created = client.post(
        "/connectors",
        headers=headers,
        json={
            "provider": "gitlab",
            "display_name": "GitLab",
            "credential": "test-gitlab-token",
        },
    )
    assert created.status_code == 201, created.text
    connector_id = created.json()["connector_id"]

    checked = client.post(f"/connectors/{connector_id}/check", headers=headers)
    assert checked.status_code == 501
    listed = client.get("/connectors", headers=headers).json()
    assert listed[0]["status"] == "configured"


def test_disconnect_erases_credential_and_updates_status(client):
    headers = register(client, "disconnect-connector@example.com")
    created = create_github(client, headers)
    assert created.status_code == 201, created.text
    connector_id = created.json()["connector_id"]

    disconnected = client.delete(f"/connectors/{connector_id}", headers=headers)
    assert disconnected.status_code == 200, disconnected.text
    assert disconnected.json()["status"] == "disconnected"

    checked = client.post(f"/connectors/{connector_id}/check", headers=headers)
    assert checked.status_code == 404


def test_create_connector_fails_closed_without_encryption_key(client, monkeypatch):
    headers = register(client, "missing-encryption-key@example.com")
    monkeypatch.delenv("TIGER_AI_CONNECTOR_ENCRYPTION_KEY", raising=False)

    response = create_github(client, headers)

    assert response.status_code == 503
    assert response.json()["detail"] == "Connector encryption is not configured"

    listed = client.get("/connectors", headers=headers)
    assert listed.status_code == 200
    assert listed.json() == []

    audit = client.get("/connectors/audit", headers=headers)
    assert audit.status_code == 200
    assert audit.json() == []
