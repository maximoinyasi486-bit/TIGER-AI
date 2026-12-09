import pytest
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.task_store import SQLiteTaskStore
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
 assert client.get("/tasks",headers=headers).json()[0]["task_id"]==task["task_id"]
 assert client.get(f"/tasks/{task['task_id']}",headers=headers).json()["task_id"]==task["task_id"]
def test_task_events_persist_and_survive_store_reopen(tmp_path,client):
 headers=auth(client);task=client.post("/tasks",headers=headers,json={"goal":"Persist my task"}).json()
 reopened=SQLiteTaskStore(tmp_path/"tasks.sqlite3")
 from uuid import UUID
 assert reopened.get(UUID(task["task_id"]),__import__("uuid").UUID(task["owner_id"]),__import__("uuid").UUID(task["workspace_id"])).goal=="Persist my task"
 events=client.get(f"/tasks/{task['task_id']}/events",headers=headers).json()
 assert [event["event_type"] for event in events]==["task.created"]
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
