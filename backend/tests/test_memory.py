from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.memory import MemoryCreate, ProjectMemory
from backend.app.task_store import SQLiteTaskStore


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("TIGER_AI_AUTH_SECRET", "test-secret-value-with-at-least-32-bytes")
    app.state.task_store = SQLiteTaskStore(tmp_path / "memory.sqlite3")
    with TestClient(app) as test_client:
        yield test_client
    del app.state.task_store


def register(client, email):
    response = client.post("/auth/register", json={
        "email": email,
        "password": "correct-horse-battery-staple",
    })
    assert response.status_code == 201
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def test_memory_crud_and_retention(client):
    headers = register(client, "memory@example.com")
    created = client.post("/memory", headers=headers, json={
        "key": "active_project",
        "value": "Build TIGER AI with Manus and Codex capabilities",
        "category": "project",
        "retention_days": 30,
    })
    assert created.status_code == 201
    item = created.json()
    assert item["key"] == "active_project"
    assert item["category"] == "project"
    expires = datetime.fromisoformat(item["expires_at"])
    created_at = datetime.fromisoformat(item["created_at"])
    assert timedelta(days=29) < expires - created_at < timedelta(days=31)

    listed = client.get("/memory", headers=headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["memory_id"] == item["memory_id"]

    updated = client.post("/memory", headers=headers, json={
        "key": "active_project",
        "value": "Build TIGER AI and verify each phase",
        "category": "instruction",
        "retention_days": 60,
    })
    assert updated.status_code == 201
    assert updated.json()["memory_id"] == item["memory_id"]
    assert len(client.get("/memory", headers=headers).json()) == 1
    assert client.delete("/memory/" + item["memory_id"], headers=headers).status_code == 204
    assert client.get("/memory", headers=headers).json() == []


def test_memory_isolated_between_users_and_bulk_delete(client):
    alice = register(client, "alice-memory@example.com")
    bob = register(client, "bob-memory@example.com")
    created = client.post("/memory", headers=alice, json={
        "key": "private_note",
        "value": "Alice's private project context",
    }).json()
    assert client.get("/memory", headers=bob).json() == []
    assert client.delete("/memory/" + created["memory_id"], headers=bob).status_code == 404
    assert client.delete("/memory", headers=alice).json() == {"deleted": 1}
    assert client.get("/memory", headers=alice).json() == []


def test_memory_rejects_secret_like_keys_and_values():
    with pytest.raises(ValueError):
        MemoryCreate(key="provider_api_key", value="do not store")
    with pytest.raises(ValueError):
        MemoryCreate(key="note", value="Bearer abcdefghijklmnopqrstuvwxyz123456")
    with pytest.raises(ValueError):
        MemoryCreate(key="note", value="-----BEGIN PRIVATE KEY-----")


def test_memory_expired_records_are_removed_on_read(tmp_path):
    store = SQLiteTaskStore(tmp_path / "expiry.sqlite3")
    uid, wid = store.create_user("expiry@example.com", "hashed", datetime.now(timezone.utc).isoformat())
    now = datetime.now(timezone.utc)
    expired = ProjectMemory(
        key="old_context",
        value="This context has expired",
        category="fact",
        created_at=now - timedelta(days=5),
        updated_at=now - timedelta(days=5),
        expires_at=now - timedelta(days=1),
    )
    store.save_memory(expired, uid, wid)
    assert store.list_memory(uid, wid) == []
