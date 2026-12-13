from pathlib import Path
import shutil

sp = Path("backend/app/task_store.py")
mp = Path("backend/app/main.py")
tp = Path("backend/tests/test_conversations.py")
store, main = sp.read_text(), mp.read_text()

checks = {
    "store schema": '   c.execute("CREATE INDEX IF NOT EXISTS idx_failure_logs_task ON failure_logs(task_id)")' in store,
    "store class": "\nclass PostgresTaskStore(SQLiteTaskStore):" in store,
    "task route": '@app.post("/tasks",response_model=TaskRecord,status_code=201,tags=["tasks"])' in main,
    "provider import": "from .providers import ModelRouter,NoModelProviderError" in main,
}
for name, ok in checks.items():
    print(f"{name}: {'OK' if ok else 'MISSING'}")
if not all(checks.values()):
    raise SystemExit("STOP: source anchors differ; no project files changed.")
if "def create_conversation(" in store or '@app.post("/conversations"' in main:
    raise SystemExit("STOP: conversation implementation already exists.")

schema = '''
   c.execute("""CREATE TABLE IF NOT EXISTS conversations(
    conversation_id TEXT PRIMARY KEY,
    owner_user_id TEXT NOT NULL,
    workspace_id TEXT NOT NULL,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
   )""")
   c.execute("CREATE INDEX IF NOT EXISTS idx_conversations_owner_updated ON conversations(owner_user_id,workspace_id,updated_at)")
   c.execute("""CREATE TABLE IF NOT EXISTS conversation_messages(
    message_id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    owner_user_id TEXT NOT NULL,
    workspace_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    provider_id TEXT,
    model_id TEXT,
    created_at TEXT NOT NULL
   )""")
   c.execute("CREATE INDEX IF NOT EXISTS idx_conversation_messages_history ON conversation_messages(conversation_id,owner_user_id,workspace_id,created_at)")
'''

methods = '''
 def create_conversation(self,owner_id,workspace_id,title="New chat"):
  now=datetime.now(timezone.utc).isoformat()
  item={"conversation_id":str(uuid4()),"owner_user_id":str(owner_id),"workspace_id":str(workspace_id),"title":title.strip() or "New chat","created_at":now,"updated_at":now}
  with self._connect() as c:
   c.execute("INSERT INTO conversations(conversation_id,owner_user_id,workspace_id,title,created_at,updated_at) VALUES(?,?,?,?,?,?)",(item["conversation_id"],item["owner_user_id"],item["workspace_id"],item["title"],now,now))
  return item

 def get_conversation(self,conversation_id,owner_id,workspace_id):
  with self._connect() as c:
   row=c.execute("SELECT * FROM conversations WHERE conversation_id=? AND owner_user_id=? AND workspace_id=?",(str(conversation_id),str(owner_id),str(workspace_id))).fetchone()
  return dict(row) if row else None

 def list_conversations(self,owner_id,workspace_id,limit=50):
  with self._connect() as c:
   rows=c.execute("SELECT * FROM conversations WHERE owner_user_id=? AND workspace_id=? ORDER BY updated_at DESC LIMIT ?",(str(owner_id),str(workspace_id),int(limit))).fetchall()
  return [dict(row) for row in rows]

 def rename_conversation(self,conversation_id,owner_id,workspace_id,title):
  now=datetime.now(timezone.utc).isoformat()
  with self._connect() as c:
   cur=c.execute("UPDATE conversations SET title=?,updated_at=? WHERE conversation_id=? AND owner_user_id=? AND workspace_id=?",(title.strip(),now,str(conversation_id),str(owner_id),str(workspace_id)))
  return self.get_conversation(conversation_id,owner_id,workspace_id) if cur.rowcount else None

 def delete_conversation(self,conversation_id,owner_id,workspace_id):
  with self._connect() as c:
   c.execute("DELETE FROM conversation_messages WHERE conversation_id=? AND owner_user_id=? AND workspace_id=?",(str(conversation_id),str(owner_id),str(workspace_id)))
   cur=c.execute("DELETE FROM conversations WHERE conversation_id=? AND owner_user_id=? AND workspace_id=?",(str(conversation_id),str(owner_id),str(workspace_id)))
  return cur.rowcount == 1

 def add_conversation_message(self,conversation_id,owner_id,workspace_id,role,content,provider_id=None,model_id=None):
  now=datetime.now(timezone.utc).isoformat()
  message={"message_id":str(uuid4()),"conversation_id":str(conversation_id),"owner_user_id":str(owner_id),"workspace_id":str(workspace_id),"role":role,"content":content,"provider_id":provider_id,"model_id":model_id,"created_at":now}
  with self._connect() as c:
   exists=c.execute("SELECT title FROM conversations WHERE conversation_id=? AND owner_user_id=? AND workspace_id=?",(str(conversation_id),str(owner_id),str(workspace_id))).fetchone()
   if exists is None:
    return None
   c.execute("INSERT INTO conversation_messages(message_id,conversation_id,owner_user_id,workspace_id,role,content,provider_id,model_id,created_at) VALUES(?,?,?,?,?,?,?,?,?)",(message["message_id"],message["conversation_id"],message["owner_user_id"],message["workspace_id"],role,content,provider_id,model_id,now))
   title=exists["title"]
   if role=="user" and title=="New chat":
    title=content.strip().replace("\\\\n"," ")[:80] or "New chat"
   c.execute("UPDATE conversations SET title=?,updated_at=? WHERE conversation_id=? AND owner_user_id=? AND workspace_id=?",(title,now,str(conversation_id),str(owner_id),str(workspace_id)))
  return message

 def list_conversation_messages(self,conversation_id,owner_id,workspace_id,limit=100):
  with self._connect() as c:
   rows=c.execute("SELECT message_id,conversation_id,role,content,provider_id,model_id,created_at FROM conversation_messages WHERE conversation_id=? AND owner_user_id=? AND workspace_id=? ORDER BY created_at DESC,message_id DESC LIMIT ?",(str(conversation_id),str(owner_id),str(workspace_id),int(limit))).fetchall()
  return [dict(row) for row in reversed(rows)]

'''

routes = '''
class ConversationCreate(BaseModel):
 title: str = Field(default="New chat",min_length=1,max_length=200)

class ConversationRename(BaseModel):
 title: str = Field(min_length=1,max_length=200)

class ConversationMessageCreate(BaseModel):
 content: str = Field(min_length=1,max_length=20000)

@app.post("/conversations",status_code=201,tags=["conversations"])
async def create_conversation(payload:ConversationCreate,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 return store.create_conversation(user.user_id,user.workspace_id,payload.title)

@app.get("/conversations",tags=["conversations"])
async def list_conversations(request:Request,limit:int=Query(default=50,ge=1,le=100),user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 return store.list_conversations(user.user_id,user.workspace_id,limit)

@app.get("/conversations/{conversation_id}",tags=["conversations"])
async def get_conversation(conversation_id:UUID,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 item=store.get_conversation(conversation_id,user.user_id,user.workspace_id)
 if item is None:raise HTTPException(status_code=404,detail="Conversation not found")
 item["messages"]=store.list_conversation_messages(conversation_id,user.user_id,user.workspace_id)
 return item

@app.patch("/conversations/{conversation_id}",tags=["conversations"])
async def rename_conversation(conversation_id:UUID,payload:ConversationRename,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 item=store.rename_conversation(conversation_id,user.user_id,user.workspace_id,payload.title)
 if item is None:raise HTTPException(status_code=404,detail="Conversation not found")
 return item

@app.delete("/conversations/{conversation_id}",status_code=204,tags=["conversations"])
async def delete_conversation(conversation_id:UUID,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 if not store.delete_conversation(conversation_id,user.user_id,user.workspace_id):
  raise HTTPException(status_code=404,detail="Conversation not found")
 return None

@app.post("/conversations/{conversation_id}/messages",status_code=201,tags=["conversations"])
async def send_conversation_message(conversation_id:UUID,payload:ConversationMessageCreate,request:Request,user:UserRecord=Depends(require_user)):
 store=get_store(request);verify_active_user(user,store)
 if store.get_conversation(conversation_id,user.user_id,user.workspace_id) is None:
  raise HTTPException(status_code=404,detail="Conversation not found")
 user_message=store.add_conversation_message(conversation_id,user.user_id,user.workspace_id,"user",payload.content)
 history=store.list_conversation_messages(conversation_id,user.user_id,user.workspace_id,limit=40)
 try:
  provider=OpenAICompatibleProvider.from_env()
 except (ValueError,TypeError):
  raise HTTPException(status_code=503,detail="Model provider configuration is invalid; your message was saved")
 if provider is None:
  raise HTTPException(status_code=503,detail="No model provider is configured; your message was saved")
 prompt=json.dumps([{"role":m["role"],"content":m["content"]} for m in history],ensure_ascii=False)
 try:
  response=await ModelRouter([provider]).generate(ModelRequest(
   system_instruction="You are TIGER AI, a helpful and honest assistant. Answer clearly. Never claim to have performed actions you have not performed.",
   prompt=prompt,
   max_output_tokens=2048,
  ))
 except NoModelProviderError:
  raise HTTPException(status_code=503,detail="No available model provider; your message was saved")
 except ProviderRequestError:
  raise HTTPException(status_code=502,detail="Model inference failed; your message was saved")
 assistant=store.add_conversation_message(conversation_id,user.user_id,user.workspace_id,"assistant",response.text,response.provider_id,response.model_id)
 return {"user_message":user_message,"assistant_message":assistant}

'''

# Verify all edits in memory before writing anything.
new_store = store.replace(checks and '   c.execute("CREATE INDEX IF NOT EXISTS idx_failure_logs_task ON failure_logs(task_id)")', '   c.execute("CREATE INDEX IF NOT EXISTS idx_failure_logs_task ON failure_logs(task_id)")\n' + schema, 1)
new_store = new_store.replace("\nclass PostgresTaskStore(SQLiteTaskStore):", "\n" + methods + "\nclass PostgresTaskStore(SQLiteTaskStore):", 1)
new_main = main.replace("from fastapi.middleware.cors import CORSMiddleware", "from fastapi.middleware.cors import CORSMiddleware\nfrom pydantic import BaseModel,Field", 1)
new_main = new_main.replace("from .providers import ModelRouter,NoModelProviderError", "from .providers import ModelRequest,ModelRouter,NoModelProviderError", 1)
new_main = new_main.replace('@app.post("/tasks",response_model=TaskRecord,status_code=201,tags=["tasks"])', routes + '@app.post("/tasks",response_model=TaskRecord,status_code=201,tags=["tasks"])', 1)

if new_store == store or new_main == main:
    raise SystemExit("STOP: an edit did not apply; no project files changed.")

shutil.copy2(sp, str(sp)+".chat-engine.bak")
shutil.copy2(mp, str(mp)+".chat-engine.bak")
sp.write_text(new_store)
mp.write_text(new_main)
tp.write_text(r'''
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
            assert "Hello TIGER" in request.prompt
            return ModelResponse(text="Hello from TIGER AI",provider_id=self.provider_id,model_id="test-model")
    monkeypatch.setattr("backend.app.main.OpenAICompatibleProvider.from_env",lambda:FakeProvider())
    r=client.post(f"/conversations/{item['conversation_id']}/messages",headers=h,json={"content":"Hello TIGER"})
    assert r.status_code==201,r.text
    assert r.json()["assistant_message"]["content"]=="Hello from TIGER AI"
    messages=client.get(f"/conversations/{item['conversation_id']}",headers=h).json()["messages"]
    assert [m["role"] for m in messages]==["user","assistant"]

def test_conversation_routes_require_auth(client):
    assert client.get("/conversations").status_code==401
    assert client.post("/conversations",json={}).status_code==401
''')
print("Conversation Engine implementation written.")
print("Backups created for task_store.py and main.py.")
