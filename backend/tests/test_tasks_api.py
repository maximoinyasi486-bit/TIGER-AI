import pytest
from datetime import datetime,timezone
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.task_store import SQLiteTaskStore
from backend.app.tasking import TaskStatus,transition_task
@pytest.fixture
def client(tmp_path,monkeypatch):
 monkeypatch.setenv("TIGER_AI_AUTH_SECRET","test-secret-value-with-at-least-32-bytes")
 app.state.task_store=SQLiteTaskStore(tmp_path/"tasks.sqlite3")
 with TestClient(app) as c:yield c
 del app.state.task_store
def auth(c):
 r=c.post("/auth/register",json={"email":"tester@example.com","password":"correct-horse-battery-staple"})
 assert r.status_code==201
 return {"Authorization":"Bearer "+r.json()["access_token"]}
def test_create_list_and_retrieve_task(client):
 headers=auth(client)
 created=client.post("/tasks",headers=headers,json={"goal":"Research safe model options"})
 assert created.status_code==201
 task=created.json();assert task["status"]=="queued";assert task["goal"]=="Research safe model options"
 assert datetime.fromisoformat(task["updated_at"])>=datetime.fromisoformat(task["created_at"])
 assert client.get("/tasks",headers=headers).json()[0]["task_id"]==task["task_id"]
 assert client.get(f"/tasks/{task['task_id']}",headers=headers).json()["task_id"]==task["task_id"]
def test_task_events_persist_and_survive_store_reopen(tmp_path,client):
 headers=auth(client);task=client.post("/tasks",headers=headers,json={"goal":"Persist my task"}).json()
 reopened=SQLiteTaskStore(tmp_path/"tasks.sqlite3")
 from uuid import UUID
 assert reopened.get(UUID(task["task_id"]),UUID(task["owner_id"]),UUID(task["workspace_id"])).goal=="Persist my task"
 events=client.get(f"/tasks/{task['task_id']}/events",headers=headers).json()
 assert [event["event_type"] for event in events["events"]]==["task.created"]
 assert events["has_more"] is False
def test_event_history_uses_stable_cursor_pagination(client):
 headers=auth(client);task=client.post("/tasks",headers=headers,json={"goal":"Paginate my events"}).json()
 client.post(f"/tasks/{task['task_id']}/cancel",headers=headers)
 first=client.get(f"/tasks/{task['task_id']}/events?limit=1",headers=headers).json()
 assert len(first["events"])==1 and first["has_more"] is True
 second=client.get(f"/tasks/{task['task_id']}/events?limit=1&after_event_id={first['next_cursor']}",headers=headers).json()
 assert [x["event_type"] for x in second["events"]]==["task.cancelled"]
 assert second["has_more"] is False
def test_cancel_updates_task_timestamp(client):
 headers=auth(client);task=client.post("/tasks",headers=headers,json={"goal":"Timestamp changes"}).json()
 cancelled=client.post(f"/tasks/{task['task_id']}/cancel",headers=headers).json()
 assert datetime.fromisoformat(cancelled["updated_at"])>=datetime.fromisoformat(task["updated_at"])
def test_checkpoint_is_persisted_and_can_resume_failed_task(tmp_path,client):
 headers=auth(client);task=client.post("/tasks",headers=headers,json={"goal":"Resume from durable state"}).json();tid=task["task_id"]
 checkpoint=client.post(f"/tasks/{tid}/checkpoints",headers=headers,json={"state":{"step":3,"notes":["a","b"]}})
 assert checkpoint.status_code==201 and checkpoint.json()["sequence"]==1
 assert client.get(f"/tasks/{tid}/checkpoints",headers=headers).json()[0]["state"]["step"]==3
 store=app.state.task_store
 from uuid import UUID
 uid,wid=UUID(task["owner_id"]),UUID(task["workspace_id"])
 current=store.get(UUID(tid),uid,wid)
 for status in (TaskStatus.PLANNING,TaskStatus.RUNNING,TaskStatus.FAILED):
  current=transition_task(current,status);store.update(current,"test.transition",uid,wid)
 resumed=client.post(f"/tasks/{tid}/resume",headers=headers)
 assert resumed.status_code==200
 assert resumed.json()["status"]=="queued"
 assert resumed.json()["resume_checkpoint_id"]==checkpoint.json()["checkpoint_id"]
 reopened=SQLiteTaskStore(tmp_path/"tasks.sqlite3")
 assert reopened.latest_checkpoint(UUID(tid),uid,wid).state=={"step":3,"notes":["a","b"]}
def test_resume_requires_checkpoint_and_failed_state(client):
 headers=auth(client);task=client.post("/tasks",headers=headers,json={"goal":"No checkpoint"}).json()
 assert client.post(f"/tasks/{task['task_id']}/resume",headers=headers).status_code==409
def test_checkpoint_size_is_bounded(client):
 headers=auth(client);task=client.post("/tasks",headers=headers,json={"goal":"Bound checkpoint"}).json()
 response=client.post(f"/tasks/{task['task_id']}/checkpoints",headers=headers,json={"state":{"blob":"x"*66000}})
 assert response.status_code==413
def test_cancel_task_and_reject_second_cancel(client):
 headers=auth(client);task=client.post("/tasks",headers=headers,json={"goal":"Cancel me"}).json()
 assert client.post(f"/tasks/{task['task_id']}/cancel",headers=headers).json()["status"]=="cancelled"
 assert client.post(f"/tasks/{task['task_id']}/cancel",headers=headers).status_code==409
def test_unknown_task_returns_404(client):
 from uuid import uuid4
 assert client.get(f"/tasks/{uuid4()}",headers=auth(client)).status_code==404
def test_task_routes_require_authentication(client):
 assert client.post("/tasks",json={"goal":"no auth"}).status_code==401
 assert client.get("/tasks").status_code==401


def test_task_event_stream_requires_authentication(client):
    response = client.get("/tasks/00000000-0000-0000-0000-000000000001/events/stream")
    assert response.status_code == 401


def test_task_event_stream_replays_events_and_closes_for_terminal_task(client):
    from backend.app.auth import RegisterRequest
    from backend.app.tasking import TaskCreate, TaskStatus
    from backend.app.main import get_store

    registered = client.post("/auth/register", json={"email":"stream@example.com","password":"a-strong-password-123"})
    token = registered.json()["access_token"]
    headers = {"Authorization":"Bearer " + token}
    created = client.post("/tasks", headers=headers, json={"goal":"stream test"})
    task_id = created.json()["task_id"]
    cancelled = client.post(f"/tasks/{task_id}/cancel",headers=headers)
    assert cancelled.status_code == 200
    response = client.get(f"/tasks/{task_id}/events/stream",headers=headers)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "id: " in response.text
    assert "\nevent: task_event\ndata: " in response.text
    assert "\nevent: task_state\ndata: " in response.text
    assert '"status":"cancelled"' in response.text


def test_task_event_stream_is_workspace_scoped(client):
    first = client.post("/auth/register", json={"email":"stream-owner@example.com","password":"a-strong-password-123"})
    second = client.post("/auth/register", json={"email":"stream-other@example.com","password":"a-strong-password-123"})
    first_headers = {"Authorization":"Bearer " + first.json()["access_token"]}
    second_headers = {"Authorization":"Bearer " + second.json()["access_token"]}
    task = client.post("/tasks",headers=first_headers,json={"goal":"private stream"}).json()
    response = client.get(f"/tasks/{task['task_id']}/events/stream",headers=second_headers)
    assert response.status_code == 404
