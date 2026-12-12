
import pytest
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.task_store import SQLiteTaskStore
from backend.app.providers import ModelResponse

@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setenv("TIGER_AI_AUTH_SECRET","test-secret-value-with-at-least-32-bytes")
    app.state.task_store=SQLiteTaskStore(tmp_path/"conversations.sqlite3")
    with TestClient(app) as c:
        yield c
    del app.state.task_store

def register(client,email):
    r=client.post("/auth/register",json={"email":email,"password":"correct-horse-battery-staple"})
    assert r.status_code==201
    return {"Authorization":"Bearer "+r.json()["access_token"]}

def test_conversation_crud_and_history(client):
    h=register(client,"chat@example.com")
    created=client.post("/conversations",headers=h,json={})
    assert created.status_code==201
    item=created.json();cid=item["conversation_id"]
    store=app.state.task_store
    msg=store.add_conversation_message(cid,item["owner_user_id"],item["workspace_id"],"user","Hello TIGER")
    assert msg["role"]=="user"
    detail=client.get(f"/conversations/{cid}",headers=h)
    assert detail.status_code==200
    assert detail.json()["messages"][0]["content"]=="Hello TIGER"
    assert client.patch(f"/conversations/{cid}",headers=h,json={"title":"Project"}).json()["title"]=="Project"
    assert client.delete(f"/conversations/{cid}",headers=h).status_code==204
    assert client.get(f"/conversations/{cid}",headers=h).status_code==404

def test_conversations_are_workspace_scoped(client):
    a=register(client,"alice-chat@example.com")
    b=register(client,"bob-chat@example.com")
    item=client.post("/conversations",headers=a,json={}).json()
    cid=item["conversation_id"]
    assert client.get(f"/conversations/{cid}",headers=b).status_code==404
    assert client.patch(f"/conversations/{cid}",headers=b,json={"title":"Intrusion"}).status_code==404
    assert client.delete(f"/conversations/{cid}",headers=b).status_code==404

def test_message_is_saved_when_provider_missing(client,monkeypatch):
    h=register(client,"no-provider@example.com")
    item=client.post("/conversations",headers=h,json={}).json()
    monkeypatch.setattr("backend.app.main.OpenAICompatibleProvider.from_env",lambda:None)
    r=client.post(f"/conversations/{item['conversation_id']}/messages",headers=h,json={"content":"Hello"})
    assert r.status_code==503
    messages=client.get(f"/conversations/{item['conversation_id']}",headers=h).json()["messages"]
    assert len(messages)==1 and messages[0]["role"]=="user"

def test_chat_uses_model_router_and_saves_reply(client,monkeypatch):
    h=register(client,"model-chat@example.com")
    item=client.post("/conversations",headers=h,json={}).json()
    class FakeProvider:
        provider_id="test-provider"
        is_available=True
        def supports(self,capability):return True
        async def generate(self,request):
            assert request.prompt == "Hello TIGER"
            assert [(m.role,m.content) for m in request.messages] == [
                ("user","Hello TIGER")
            ]
            return ModelResponse(text="Hello from TIGER AI",provider_id=self.provider_id,model_id="test-model")
    monkeypatch.setattr("backend.app.main.OpenAICompatibleProvider.from_env",lambda:FakeProvider())
    r=client.post(f"/conversations/{item['conversation_id']}/messages",headers=h,json={"content":"Hello TIGER"})
    assert r.status_code==201,r.text
    assert r.json()["assistant_message"]["content"]=="Hello from TIGER AI"
    messages=client.get(f"/conversations/{item['conversation_id']}",headers=h).json()["messages"]
    assert [m["role"] for m in messages]==["user","assistant"]


def test_conversation_messages_survive_store_reopen(tmp_path,monkeypatch):
    monkeypatch.setenv("TIGER_AI_AUTH_SECRET","test-secret-value-with-at-least-32-bytes")
    database=tmp_path/"durable-conversations.sqlite3"
    app.state.task_store=SQLiteTaskStore(database)
    with TestClient(app) as client:
        headers=register(client,"durable-chat@example.com")
        item=client.post("/conversations",headers=headers,json={}).json()
        conversation_id=item["conversation_id"]
        store=app.state.task_store
        store.add_conversation_message(conversation_id,item["owner_user_id"],item["workspace_id"],"user","Persist this message")
    app.state.task_store=SQLiteTaskStore(database)
    try:
        with TestClient(app) as client:
            headers={"Authorization":headers["Authorization"]}
            detail=client.get(f"/conversations/{conversation_id}",headers=headers)
            assert detail.status_code==200
            assert detail.json()["messages"][0]["content"]=="Persist this message"
    finally:
        del app.state.task_store

def test_conversation_routes_require_auth(client):
    assert client.get("/conversations").status_code==401
    assert client.post("/conversations",json={}).status_code==401
