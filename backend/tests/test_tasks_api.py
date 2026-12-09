import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.task_store import SQLiteTaskStore


@pytest.fixture
def client(tmp_path):
    app.state.task_store = SQLiteTaskStore(tmp_path / "tasks.sqlite3")
    with TestClient(app) as test_client:
        yield test_client
    del app.state.task_store


def test_create_list_and_retrieve_task(client):
    created = client.post("/tasks", json={"goal": "Research safe model options"})
    assert created.status_code == 201
    task = created.json()
    assert task["status"] == "queued"
    assert task["goal"] == "Research safe model options"
    assert client.get("/tasks").json()[0]["task_id"] == task["task_id"]
    assert client.get(f"/tasks/{task['task_id']}").json()["task_id"] == task["task_id"]


def test_task_events_are_persisted_and_survive_store_reopen(tmp_path, client):
    task = client.post("/tasks", json={"goal": "Persist my task"}).json()
    reopened = SQLiteTaskStore(tmp_path / "tasks.sqlite3")
    assert reopened.get(__import__("uuid").UUID(task["task_id"])).goal == "Persist my task"
    events = client.get(f"/tasks/{task['task_id']}/events").json()
    assert [event["event_type"] for event in events] == ["task.created"]


def test_cancel_task_and_reject_second_cancel(client):
    task = client.post("/tasks", json={"goal": "Cancel me"}).json()
    cancelled = client.post(f"/tasks/{task['task_id']}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert client.post(f"/tasks/{task['task_id']}/cancel").status_code == 409


def test_unknown_task_returns_404(client):
    from uuid import uuid4
    assert client.get(f"/tasks/{uuid4()}").status_code == 404
