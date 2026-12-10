from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.openai_compatible import OpenAICompatibleProvider
from backend.app.task_store import SQLiteTaskStore


def setup_client(tmp_path, monkeypatch):
    monkeypatch.setenv("TIGER_AI_AUTH_SECRET", "test-secret-value-with-at-least-32-bytes")
    app.state.task_store = SQLiteTaskStore(tmp_path / "provider-status.sqlite3")
    return TestClient(app)


def register(client):
    response = client.post(
        "/auth/register",
        json={"email": "status@example.com", "password": "correct-horse-battery-staple"},
    )
    assert response.status_code == 201
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def test_provider_status_requires_authentication(tmp_path, monkeypatch):
    client = setup_client(tmp_path, monkeypatch)
    with client:
        response = client.get("/system/providers/status")
    assert response.status_code == 401


def test_provider_status_reports_missing_provider_without_faking_connectivity(
    tmp_path, monkeypatch
):
    monkeypatch.delenv("TIGER_AI_MODEL_BASE_URL", raising=False)
    monkeypatch.delenv("TIGER_AI_MODEL_NAME", raising=False)
    client = setup_client(tmp_path, monkeypatch)
    with client:
        headers = register(client)
        response = client.get("/system/providers/status", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["model_provider"] == {
        "configured": False,
        "provider_id": None,
        "model_id": None,
        "connectivity": "not_checked",
        "configuration_error": False,
        "available_models": [],
        "configured_model_listed": False,
    }
    assert body["capabilities"]["structured_planning"] == "configured_model_required"
    assert body["capabilities"]["research_synthesis"] is False
    assert body["secrets_exposed"] is False


def test_provider_status_probes_configured_model_without_exposing_secret(
    tmp_path, monkeypatch
):
    async def reachable(self):
        return "reachable"

    monkeypatch.setenv("TIGER_AI_MODEL_BASE_URL", "http://localhost:11434/v1")
    monkeypatch.setenv("TIGER_AI_MODEL_NAME", "local-small-model")
    monkeypatch.setenv("TIGER_AI_MODEL_PROVIDER_ID", "ollama-local")
    monkeypatch.setenv("TIGER_AI_MODEL_API_KEY", "must-never-be-returned")
    monkeypatch.setattr(OpenAICompatibleProvider, "check_connectivity", reachable)
    client = setup_client(tmp_path, monkeypatch)
    with client:
        headers = register(client)
        response = client.get("/system/providers/status", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["model_provider"]["configured"] is True
    assert body["model_provider"]["provider_id"] == "ollama-local"
    assert body["model_provider"]["model_id"] == "local-small-model"
    assert body["model_provider"]["connectivity"] == "reachable"
    assert "must-never-be-returned" not in response.text
    assert "localhost" not in response.text
    assert body["secrets_exposed"] is False


def test_provider_status_reports_unreachable_endpoint_without_leaking_configuration(
    tmp_path, monkeypatch
):
    async def unreachable(self):
        return "unreachable"

    monkeypatch.setenv("TIGER_AI_MODEL_BASE_URL", "http://127.0.0.1:1/v1")
    monkeypatch.setenv("TIGER_AI_MODEL_NAME", "local-small-model")
    monkeypatch.setattr(OpenAICompatibleProvider, "check_connectivity", unreachable)
    client = setup_client(tmp_path, monkeypatch)
    with client:
        headers = register(client)
        response = client.get("/system/providers/status", headers=headers)

    assert response.status_code == 200
    assert response.json()["model_provider"]["connectivity"] == "unreachable"
    assert "127.0.0.1" not in response.text


def test_provider_status_marks_invalid_configuration_without_leaking_details(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("TIGER_AI_MODEL_BASE_URL", "not-a-url")
    monkeypatch.setenv("TIGER_AI_MODEL_NAME", "local-small-model")
    client = setup_client(tmp_path, monkeypatch)
    with client:
        headers = register(client)
        response = client.get("/system/providers/status", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["model_provider"]["configured"] is False
    assert body["model_provider"]["configuration_error"] is True
    assert "not-a-url" not in response.text
