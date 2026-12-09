from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.task_store import SQLiteTaskStore
def setup_client(tmp_path,monkeypatch):
 monkeypatch.setenv("TIGER_AI_AUTH_SECRET","test-secret-value-with-at-least-32-bytes")
 app.state.task_store=SQLiteTaskStore(tmp_path/"auth.sqlite3")
 return TestClient(app)
def register(c,email):
 r=c.post("/auth/register",json={"email":email,"password":"correct-horse-battery-staple"})
 assert r.status_code==201
 return {"Authorization":"Bearer "+r.json()["access_token"]}
def test_register_login_and_me(tmp_path,monkeypatch):
 c=setup_client(tmp_path,monkeypatch)
 with c:
  h=register(c,"first@example.com")
  assert c.get("/auth/me",headers=h).status_code==200
  assert c.post("/auth/login",json={"email":"FIRST@example.com","password":"correct-horse-battery-staple"}).status_code==200
  assert c.post("/auth/login",json={"email":"first@example.com","password":"wrong-password"}).status_code==401
def test_workspace_task_isolation(tmp_path,monkeypatch):
 c=setup_client(tmp_path,monkeypatch)
 with c:
  alice=register(c,"alice@example.com");bob=register(c,"bob@example.com")
  task=c.post("/tasks",headers=alice,json={"goal":"Alice private task"});assert task.status_code==201
  tid=task.json()["task_id"]
  assert len(c.get("/tasks",headers=alice).json())==1
  assert c.get("/tasks",headers=bob).json()==[]
  assert c.get(f"/tasks/{tid}",headers=bob).status_code==404
  assert c.get(f"/tasks/{tid}/events",headers=bob).status_code==404
  assert c.post(f"/tasks/{tid}/cancel",headers=bob).status_code==404
def test_duplicate_registration_is_rejected(tmp_path,monkeypatch):
 c=setup_client(tmp_path,monkeypatch)
 with c:
  register(c,"duplicate@example.com")
  assert c.post("/auth/register",json={"email":"DUPLICATE@example.com","password":"correct-horse-battery-staple"}).status_code==409
def test_logout_revokes_existing_bearer_token(tmp_path,monkeypatch):
 c=setup_client(tmp_path,monkeypatch)
 with c:
  old=register(c,"logout@example.com")
  assert c.get("/auth/me",headers=old).status_code==200
  assert c.post("/auth/logout",headers=old).status_code==204
  assert c.get("/auth/me",headers=old).status_code==401
  assert c.get("/tasks",headers=old).status_code==401
  renewed=c.post("/auth/login",json={"email":"logout@example.com","password":"correct-horse-battery-staple"})
  assert renewed.status_code==200
  assert c.get("/auth/me",headers={"Authorization":"Bearer "+renewed.json()["access_token"]}).status_code==200
