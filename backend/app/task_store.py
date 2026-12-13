from __future__ import annotations
"""SQLite/PostgreSQL persistence for accounts, workspaces, tasks, events and checkpoints."""
import json,sqlite3
from datetime import datetime,timezone
from pathlib import Path
from uuid import UUID,uuid4
from .tasking import TaskCheckpoint,TaskRecord,TaskStatus,transition_task
from .planning import TaskPlan
from .approvals import ApprovalRequest,ApprovalStatus
from .database import connect_database
class TaskNotFoundError(LookupError): pass
class UserAlreadyExistsError(LookupError): pass
class CheckpointNotFoundError(LookupError): pass
class PlanNotFoundError(LookupError): pass
class ApprovalNotFoundError(LookupError): pass
class TaskQuotaExceeded(LookupError): pass
class SQLiteTaskStore:
 def __init__(self,database_path):
  self.database_path=str(database_path)
  if not self.database_path.startswith(("postgres://","postgresql://","postgresql+psycopg://")):
   Path(self.database_path).parent.mkdir(parents=True,exist_ok=True)
  with self._connect() as c:
   c.execute("CREATE TABLE IF NOT EXISTS users(user_id TEXT PRIMARY KEY,email TEXT NOT NULL UNIQUE COLLATE NOCASE,password_hash TEXT NOT NULL,created_at TEXT NOT NULL,token_version INTEGER NOT NULL DEFAULT 0)")
   user_cols={x["name"] for x in c.execute("PRAGMA table_info(users)")}
   if "token_version" not in user_cols:c.execute("ALTER TABLE users ADD COLUMN token_version INTEGER NOT NULL DEFAULT 0")
   if "email_verified" not in user_cols:c.execute("ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0")
   c.execute("""CREATE TABLE IF NOT EXISTS email_verification_tokens(
    token_id TEXT PRIMARY KEY,user_id TEXT NOT NULL,email TEXT NOT NULL,token_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,expires_at TEXT NOT NULL,used_at TEXT,revoked_at TEXT,
    FOREIGN KEY(user_id) REFERENCES users(user_id))""")
   c.execute("CREATE INDEX IF NOT EXISTS idx_email_verification_user ON email_verification_tokens(user_id,created_at)")
   c.execute("CREATE TABLE IF NOT EXISTS workspaces(workspace_id TEXT PRIMARY KEY,owner_user_id TEXT NOT NULL UNIQUE,created_at TEXT NOT NULL,FOREIGN KEY(owner_user_id) REFERENCES users(user_id))")
   c.execute("CREATE TABLE IF NOT EXISTS tasks(task_id TEXT PRIMARY KEY,payload TEXT NOT NULL,created_at TEXT NOT NULL,owner_user_id TEXT,workspace_id TEXT)")
   cols={x["name"] for x in c.execute("PRAGMA table_info(tasks)")}
   if "owner_user_id" not in cols:c.execute("ALTER TABLE tasks ADD COLUMN owner_user_id TEXT")
   if "workspace_id" not in cols:c.execute("ALTER TABLE tasks ADD COLUMN workspace_id TEXT")
   if "lease_owner" not in cols:c.execute("ALTER TABLE tasks ADD COLUMN lease_owner TEXT")
   if "lease_expires_at" not in cols:c.execute("ALTER TABLE tasks ADD COLUMN lease_expires_at TEXT")
   if "attempt_count" not in cols:c.execute("ALTER TABLE tasks ADD COLUMN attempt_count INTEGER NOT NULL DEFAULT 0")
   c.execute("CREATE INDEX IF NOT EXISTS idx_tasks_lease_expiry ON tasks(lease_expires_at)")
   c.execute("CREATE TABLE IF NOT EXISTS task_events(event_id INTEGER PRIMARY KEY AUTOINCREMENT,task_id TEXT NOT NULL,event_type TEXT NOT NULL,payload TEXT NOT NULL,created_at TEXT NOT NULL,FOREIGN KEY(task_id) REFERENCES tasks(task_id))")
   c.execute("CREATE INDEX IF NOT EXISTS idx_task_events_task ON task_events(task_id,event_id)")
   c.execute("CREATE INDEX IF NOT EXISTS idx_tasks_owner_workspace ON tasks(owner_user_id,workspace_id,created_at)")
   c.execute("""CREATE TABLE IF NOT EXISTS workspace_task_usage(
    workspace_id TEXT NOT NULL, period TEXT NOT NULL, task_count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(workspace_id,period))""")
   c.execute("CREATE TABLE IF NOT EXISTS task_checkpoints(checkpoint_id TEXT PRIMARY KEY,task_id TEXT NOT NULL,sequence INTEGER NOT NULL,state_json TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(task_id,sequence),FOREIGN KEY(task_id) REFERENCES tasks(task_id))")
   c.execute("CREATE INDEX IF NOT EXISTS idx_checkpoints_task_sequence ON task_checkpoints(task_id,sequence)")
   c.execute("CREATE TABLE IF NOT EXISTS task_plans(task_id TEXT PRIMARY KEY,owner_user_id TEXT NOT NULL,workspace_id TEXT NOT NULL,plan_json TEXT NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,FOREIGN KEY(task_id) REFERENCES tasks(task_id))")
   c.execute("CREATE TABLE IF NOT EXISTS task_approvals(approval_id TEXT PRIMARY KEY,task_id TEXT NOT NULL,owner_user_id TEXT NOT NULL,workspace_id TEXT NOT NULL,step_id TEXT NOT NULL,tool_name TEXT NOT NULL,title TEXT NOT NULL,arguments_json TEXT NOT NULL,status TEXT NOT NULL,created_at TEXT NOT NULL,resolved_at TEXT,FOREIGN KEY(task_id) REFERENCES tasks(task_id))")
   c.execute("CREATE INDEX IF NOT EXISTS idx_approvals_owner_status ON task_approvals(owner_user_id,workspace_id,status,created_at)")
   c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_approvals_one_pending_per_task ON task_approvals(task_id) WHERE status='pending'")
   c.execute("CREATE TABLE IF NOT EXISTS project_memory(memory_id TEXT PRIMARY KEY,owner_user_id TEXT NOT NULL,workspace_id TEXT NOT NULL,memory_key TEXT NOT NULL,value TEXT NOT NULL,category TEXT NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,expires_at TEXT NOT NULL,UNIQUE(owner_user_id,workspace_id,memory_key),FOREIGN KEY(owner_user_id) REFERENCES users(user_id),FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id))")
   c.execute("CREATE INDEX IF NOT EXISTS idx_project_memory_expiry ON project_memory(owner_user_id,workspace_id,expires_at)")
   c.execute("""
    CREATE TABLE IF NOT EXISTS failure_logs(
     failure_id TEXT PRIMARY KEY,
     task_id TEXT,
     owner_user_id TEXT,
     workspace_id TEXT,
     stage TEXT NOT NULL,
     error_type TEXT NOT NULL,
     error_message TEXT NOT NULL,
     traceback_text TEXT,
     created_at TEXT NOT NULL,
     status TEXT NOT NULL DEFAULT 'open'
    )
   """)
   c.execute("CREATE INDEX IF NOT EXISTS idx_failure_logs_created ON failure_logs(created_at)")
   c.execute("CREATE INDEX IF NOT EXISTS idx_failure_logs_task ON failure_logs(task_id)")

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
   c.execute("""CREATE TABLE IF NOT EXISTS user_settings(owner_user_id TEXT NOT NULL,workspace_id TEXT NOT NULL,settings_json TEXT NOT NULL,updated_at TEXT NOT NULL,PRIMARY KEY(owner_user_id,workspace_id),FOREIGN KEY(owner_user_id) REFERENCES users(user_id),FOREIGN KEY(workspace_id) REFERENCES workspaces(workspace_id))""")
   c.execute("""CREATE TABLE IF NOT EXISTS settings_audit_events(event_id TEXT PRIMARY KEY,owner_user_id TEXT NOT NULL,workspace_id TEXT NOT NULL,event_type TEXT NOT NULL,created_at TEXT NOT NULL)""")
   c.execute("CREATE INDEX IF NOT EXISTS idx_settings_audit_owner ON settings_audit_events(owner_user_id,workspace_id,created_at)")


 def _connect(self):
  return connect_database(self.database_path)
 def get_settings(self,uid,wid):
  with self._connect() as c: row=c.execute("SELECT settings_json,updated_at FROM user_settings WHERE owner_user_id=? AND workspace_id=?",(str(uid),str(wid))).fetchone()
  return {"preferences":json.loads(row["settings_json"]),"updated_at":row["updated_at"]} if row else {"preferences":{},"updated_at":None}
 def save_settings(self,uid,wid,settings,updated_at):
  encoded=json.dumps(settings,separators=(",",":"),sort_keys=True)
  with self._connect() as c:
   c.execute("INSERT INTO user_settings(owner_user_id,workspace_id,settings_json,updated_at) VALUES(?,?,?,?) ON CONFLICT(owner_user_id,workspace_id) DO UPDATE SET settings_json=excluded.settings_json,updated_at=excluded.updated_at",(str(uid),str(wid),encoded,updated_at))
   c.execute("INSERT INTO settings_audit_events(event_id,owner_user_id,workspace_id,event_type,created_at) VALUES(?,?,?,?,?)",(str(uuid4()),str(uid),str(wid),"settings.general.updated",updated_at))
  return {"preferences":settings,"updated_at":updated_at}
 def create_user(self,email,password_hash,created_at):
  uid,wid=uuid4(),uuid4()
  with self._connect() as c:
   try:c.execute("INSERT INTO users(user_id,email,password_hash,created_at) VALUES(?,?,?,?)",(str(uid),email.strip().lower(),password_hash,created_at))
   except Exception as e:
    if not isinstance(e,sqlite3.IntegrityError) and getattr(e,"sqlstate",None)!="23505":raise
    raise UserAlreadyExistsError(email) from e
   c.execute("INSERT INTO workspaces VALUES(?,?,?)",(str(wid),str(uid),created_at))
  return uid,wid
 def get_user_by_email(self,email):
  with self._connect() as c:r=c.execute("SELECT u.user_id,u.email,u.password_hash,u.token_version,w.workspace_id FROM users u JOIN workspaces w ON w.owner_user_id=u.user_id WHERE u.email=? COLLATE NOCASE",(email.strip(),)).fetchone()
  return dict(r) if r else None
 def user_exists(self,uid,wid):
  with self._connect() as c:return c.execute("SELECT 1 FROM users u JOIN workspaces w ON w.owner_user_id=u.user_id WHERE u.user_id=? AND w.workspace_id=?",(str(uid),str(wid))).fetchone() is not None
 def get_token_version(self,uid,wid):
  with self._connect() as c:r=c.execute("SELECT u.token_version FROM users u JOIN workspaces w ON w.owner_user_id=u.user_id WHERE u.user_id=? AND w.workspace_id=?",(str(uid),str(wid))).fetchone()
  return None if r is None else int(r["token_version"])
 def get_account_identity(self,uid,wid):
  with self._connect() as c:r=c.execute("SELECT u.email,u.email_verified FROM users u JOIN workspaces w ON w.owner_user_id=u.user_id WHERE u.user_id=? AND w.workspace_id=?",(str(uid),str(wid))).fetchone()
  return None if r is None else {"email":r["email"],"email_verified":bool(r["email_verified"])}
 def set_account_email(self,uid,wid,email):
  with self._connect() as c:
   cur=c.execute("UPDATE users SET email=?,email_verified=0 WHERE user_id=? AND EXISTS(SELECT 1 FROM workspaces WHERE owner_user_id=? AND workspace_id=?)",(email.strip().lower(),str(uid),str(uid),str(wid)))
   if cur.rowcount:
    now=datetime.now(timezone.utc).isoformat()
    c.execute("UPDATE email_verification_tokens SET revoked_at=? WHERE user_id=? AND used_at IS NULL AND revoked_at IS NULL",(now,str(uid)))
   return cur.rowcount==1
 def issue_email_verification(self,uid,wid,email,token_hash,created_at,expires_at,cooldown_seconds=60):
  with self._connect() as c:
   c.execute("BEGIN IMMEDIATE")
   account=c.execute("SELECT email,email_verified FROM users WHERE user_id=? AND EXISTS(SELECT 1 FROM workspaces WHERE owner_user_id=? AND workspace_id=?)",(str(uid),str(uid),str(wid))).fetchone()
   if account is None:return "missing"
   if account["email_verified"]:return "verified"
   if account["email"].strip().casefold()!=email.strip().casefold():return "mismatch"
   recent=c.execute("SELECT created_at FROM email_verification_tokens WHERE user_id=? ORDER BY created_at DESC LIMIT 1",(str(uid),)).fetchone()
   if recent:
    try: age=(datetime.fromisoformat(created_at)-datetime.fromisoformat(recent["created_at"])).total_seconds()
    except ValueError: age=cooldown_seconds
    if age<cooldown_seconds:return "rate_limited"
   c.execute("UPDATE email_verification_tokens SET revoked_at=? WHERE user_id=? AND used_at IS NULL AND revoked_at IS NULL",(created_at,str(uid)))
   c.execute("INSERT INTO email_verification_tokens(token_id,user_id,email,token_hash,created_at,expires_at) VALUES(?,?,?,?,?,?)",(str(uuid4()),str(uid),email,token_hash,created_at,expires_at))
   return "issued"
 def consume_email_verification(self,uid,wid,token_hash,now):
  with self._connect() as c:
   c.execute("BEGIN IMMEDIATE")
   row=c.execute("SELECT token_id,email,expires_at,used_at,revoked_at FROM email_verification_tokens WHERE token_hash=? AND user_id=?",(token_hash,str(uid))).fetchone()
   if row is None:return "invalid"
   if row["used_at"] is not None:return "used"
   if row["revoked_at"] is not None:return "revoked"
   if row["expires_at"]<=now:
    c.execute("UPDATE email_verification_tokens SET revoked_at=? WHERE token_id=?",(now,row["token_id"]))
    return "expired"
   marked=c.execute("UPDATE email_verification_tokens SET used_at=? WHERE token_id=? AND used_at IS NULL AND revoked_at IS NULL AND expires_at>?",(now,row["token_id"],now))
   if marked.rowcount!=1:
    current=c.execute("SELECT used_at,revoked_at,expires_at FROM email_verification_tokens WHERE token_id=?",(row["token_id"],)).fetchone()
    if current and current["used_at"] is not None:return "used"
    if current and current["revoked_at"] is not None:return "revoked"
    return "expired"
   cur=c.execute("UPDATE users SET email_verified=1 WHERE user_id=? AND email=? AND EXISTS(SELECT 1 FROM workspaces WHERE owner_user_id=? AND workspace_id=?)",(str(uid),row["email"],str(uid),str(wid)))
   if cur.rowcount!=1:
    c.execute("UPDATE email_verification_tokens SET used_at=NULL,revoked_at=? WHERE token_id=?",(now,row["token_id"]))
    return "mismatch"
   return "verified"
 def revoke_user_tokens(self,uid,wid):
  with self._connect() as c:
   cur=c.execute("UPDATE users SET token_version=token_version+1 WHERE user_id=? AND EXISTS(SELECT 1 FROM workspaces WHERE owner_user_id=? AND workspace_id=?)",(str(uid),str(uid),str(wid)))
   if cur.rowcount==0:return None
   return int(c.execute("SELECT token_version FROM users WHERE user_id=?",(str(uid),)).fetchone()["token_version"])
 def create(self,task,owner_id,workspace_id,monthly_task_quota=None):
  task=task.model_copy(update={"owner_id":owner_id,"workspace_id":workspace_id});p=task.model_dump_json()
  period=task.created_at.astimezone(timezone.utc).strftime("%Y-%m")
  with self._connect() as c:
   c.execute("BEGIN IMMEDIATE")
   c.execute("INSERT INTO workspace_task_usage(workspace_id,period,task_count) VALUES(?,?,0) ON CONFLICT(workspace_id,period) DO NOTHING",(str(workspace_id),period))
   if monthly_task_quota is None:
    c.execute("UPDATE workspace_task_usage SET task_count=task_count+1 WHERE workspace_id=? AND period=?",(str(workspace_id),period))
   else:
    reserved=c.execute("UPDATE workspace_task_usage SET task_count=task_count+1 WHERE workspace_id=? AND period=? AND task_count<?",(str(workspace_id),period,monthly_task_quota))
    if reserved.rowcount != 1: raise TaskQuotaExceeded("Monthly task creation quota reached")
   c.execute("INSERT INTO tasks(task_id,payload,created_at,owner_user_id,workspace_id) VALUES(?,?,?,?,?)",(str(task.task_id),p,task.created_at.isoformat(),str(owner_id),str(workspace_id)))
   c.execute("INSERT INTO task_events(task_id,event_type,payload,created_at) VALUES(?,?,?,?)",(str(task.task_id),"task.created",p,task.created_at.isoformat()))
  return task
 def task_usage(self,workspace_id,period):
  with self._connect() as c:
   row=c.execute("SELECT task_count FROM workspace_task_usage WHERE workspace_id=? AND period=?",(str(workspace_id),period)).fetchone()
  return int(row["task_count"]) if row else 0
 def get(self,tid,uid,wid):
  with self._connect() as c:r=c.execute("SELECT payload FROM tasks WHERE task_id=? AND owner_user_id=? AND workspace_id=?",(str(tid),str(uid),str(wid))).fetchone()
  if r is None:raise TaskNotFoundError(str(tid))
  return TaskRecord.model_validate_json(r["payload"])
 def list(self,uid,wid,limit=50):
  with self._connect() as c:rows=c.execute("SELECT payload FROM tasks WHERE owner_user_id=? AND workspace_id=? ORDER BY created_at DESC LIMIT ?",(str(uid),str(wid),limit)).fetchall()
  return [TaskRecord.model_validate_json(x["payload"]) for x in rows]
 def update(self,task,event_type,uid,wid):
  p=task.model_dump_json()
  with self._connect() as c:
   if task.status in {TaskStatus.QUEUED,TaskStatus.SUCCEEDED,TaskStatus.FAILED,TaskStatus.CANCELLED}:
    cur=c.execute("UPDATE tasks SET payload=?,lease_owner=NULL,lease_expires_at=NULL WHERE task_id=? AND owner_user_id=? AND workspace_id=?",(p,str(task.task_id),str(uid),str(wid)))
   else:
    cur=c.execute("UPDATE tasks SET payload=? WHERE task_id=? AND owner_user_id=? AND workspace_id=?",(p,str(task.task_id),str(uid),str(wid)))
   if cur.rowcount==0:raise TaskNotFoundError(str(task.task_id))
   c.execute("INSERT INTO task_events(task_id,event_type,payload,created_at) VALUES(?,?,?,?)",(str(task.task_id),event_type,p,task.updated_at.isoformat()))
  return task
 def claim_next_task(self,worker_id,lease_seconds=60,require_plan=False):
  """Atomically claim queued work; plan workers can skip tasks not yet planned."""
  from datetime import datetime,timedelta,timezone
  now=datetime.now(timezone.utc);expires=(now+timedelta(seconds=lease_seconds)).isoformat()
  with self._connect() as c:
   c.execute("BEGIN IMMEDIATE")
   row=c.execute("SELECT t.payload FROM tasks t WHERE json_extract(t.payload,'$.status')=? AND (?=0 OR EXISTS(SELECT 1 FROM task_plans p WHERE p.task_id=t.task_id AND p.owner_user_id=t.owner_user_id AND p.workspace_id=t.workspace_id)) ORDER BY t.created_at,t.task_id LIMIT 1",(TaskStatus.QUEUED.value,1 if require_plan else 0)).fetchone()
   if row is None:return None
   task=TaskRecord.model_validate_json(row["payload"])
   claimed=transition_task(task,TaskStatus.PLANNING)
   payload=claimed.model_dump_json()
   cur=c.execute("UPDATE tasks SET payload=?,lease_owner=?,lease_expires_at=?,attempt_count=attempt_count+1 WHERE task_id=? AND json_extract(payload,'$.status')=?",(payload,str(worker_id),expires,str(task.task_id),TaskStatus.QUEUED.value))
   if cur.rowcount!=1:return None
   c.execute("INSERT INTO task_events(task_id,event_type,payload,created_at) VALUES(?,?,?,?)",(str(task.task_id),"task.claimed",payload,claimed.updated_at.isoformat()))
   return claimed
 def heartbeat_task(self,task_id,worker_id,lease_seconds=60):
  """Extend only a still-live lease owned by this worker (fencing expired workers)."""
  from datetime import datetime,timedelta,timezone
  now=datetime.now(timezone.utc);expires=(now+timedelta(seconds=lease_seconds)).isoformat()
  with self._connect() as c:
   cur=c.execute("UPDATE tasks SET lease_expires_at=? WHERE task_id=? AND lease_owner=? AND lease_expires_at>? AND json_extract(payload,'$.status') IN (?,?)",(expires,str(task_id),str(worker_id),now.isoformat(),TaskStatus.PLANNING.value,TaskStatus.RUNNING.value))
   return cur.rowcount==1
 def update_leased(self,task,event_type,uid,wid,worker_id):
  """Persist a worker transition only while its unexpired lease is still owned."""
  from datetime import datetime,timedelta,timezone
  now=datetime.now(timezone.utc);p=task.model_dump_json()
  terminal=task.status in {TaskStatus.QUEUED,TaskStatus.SUCCEEDED,TaskStatus.FAILED,TaskStatus.CANCELLED}
  with self._connect() as c:
   c.execute("BEGIN IMMEDIATE")
   cur=c.execute("UPDATE tasks SET payload=?,lease_owner=?,lease_expires_at=? WHERE task_id=? AND owner_user_id=? AND workspace_id=? AND lease_owner=? AND lease_expires_at>? AND json_extract(payload,'$.status') IN (?,?)",(p,None if terminal else str(worker_id),None if terminal else (now+timedelta(seconds=60)).isoformat(),str(task.task_id),str(uid),str(wid),str(worker_id),now.isoformat(),TaskStatus.PLANNING.value,TaskStatus.RUNNING.value))
   if cur.rowcount!=1:raise TaskNotFoundError("Worker lease lost; stale worker is fenced")
   c.execute("INSERT INTO task_events(task_id,event_type,payload,created_at) VALUES(?,?,?,?)",(str(task.task_id),event_type,p,task.updated_at.isoformat()))
  return task
 def recover_expired_tasks(self,now=None):
  """Requeue expired work only when a durable checkpoint exists; otherwise fail safely."""
  from datetime import datetime,timezone
  now=now or datetime.now(timezone.utc)
  recovered=[]
  with self._connect() as c:
   c.execute("BEGIN IMMEDIATE")
   rows=c.execute("SELECT task_id,payload FROM tasks WHERE lease_owner IS NOT NULL AND lease_expires_at<=? AND json_extract(payload,'$.status') IN (?,?) ORDER BY lease_expires_at",(now.isoformat(),TaskStatus.PLANNING.value,TaskStatus.RUNNING.value)).fetchall()
   for row in rows:
    task=TaskRecord.model_validate_json(row["payload"])
    cp=c.execute("SELECT checkpoint_id FROM task_checkpoints WHERE task_id=? ORDER BY sequence DESC LIMIT 1",(row["task_id"],)).fetchone()
    if cp:
     recovered_task=transition_task(task,TaskStatus.FAILED)
     recovered_task=transition_task(recovered_task,TaskStatus.QUEUED).model_copy(update={"resume_checkpoint_id":UUID(cp["checkpoint_id"])})
     event="task.lease_expired_requeued"
    else:
     recovered_task=transition_task(task,TaskStatus.FAILED)
     event="task.lease_expired_failed_no_checkpoint"
    payload=recovered_task.model_dump_json()
    c.execute("UPDATE tasks SET payload=?,lease_owner=NULL,lease_expires_at=NULL WHERE task_id=? AND lease_expires_at<=?",(payload,row["task_id"],now.isoformat()))
    c.execute("INSERT INTO task_events(task_id,event_type,payload,created_at) VALUES(?,?,?,?)",(row["task_id"],event,payload,recovered_task.updated_at.isoformat()))
    recovered.append(recovered_task)
  return recovered
 def events(self,tid,uid,wid,after_event_id=0,limit=50):
  with self._connect() as c:
   exists=c.execute("SELECT 1 FROM tasks WHERE task_id=? AND owner_user_id=? AND workspace_id=?",(str(tid),str(uid),str(wid))).fetchone()
   if exists is None:raise TaskNotFoundError(str(tid))
   rows=c.execute("SELECT event_id,event_type,payload,created_at FROM task_events WHERE task_id=? AND event_id>? ORDER BY event_id LIMIT ?",(str(tid),after_event_id,limit+1)).fetchall()
  has_more=len(rows)>limit;rows=rows[:limit]
  return {"events":[dict(x) for x in rows],"next_cursor":rows[-1]["event_id"] if rows else None,"has_more":has_more}
 def create_checkpoint(self,tid,uid,wid,state,created_at,worker_id=None):
  with self._connect() as c:
   if worker_id is not None:
    c.execute("BEGIN IMMEDIATE")
    live=c.execute("SELECT 1 FROM tasks WHERE task_id=? AND owner_user_id=? AND workspace_id=? AND lease_owner=? AND lease_expires_at>? AND json_extract(payload,'$.status')=?",(str(tid),str(uid),str(wid),str(worker_id),datetime.now(timezone.utc).isoformat(),TaskStatus.RUNNING.value)).fetchone()
    if live is None:raise TaskNotFoundError("Worker lease lost; checkpoint write fenced")
   row=c.execute("SELECT 1 FROM tasks WHERE task_id=? AND owner_user_id=? AND workspace_id=?",(str(tid),str(uid),str(wid))).fetchone()
   if row is None:raise TaskNotFoundError(str(tid))
   seq=int(c.execute("SELECT COALESCE(MAX(sequence),0)+1 AS n FROM task_checkpoints WHERE task_id=?",(str(tid),)).fetchone()["n"])
   cp=TaskCheckpoint(task_id=tid,sequence=seq,state=state,created_at=created_at)
   c.execute("INSERT INTO task_checkpoints VALUES(?,?,?,?,?)",(str(cp.checkpoint_id),str(tid),seq,json.dumps(state,separators=(",",":"),ensure_ascii=False),created_at.isoformat()))
   c.execute("INSERT INTO task_events(task_id,event_type,payload,created_at) VALUES(?,?,?,?)",(str(tid),"task.checkpoint.created",cp.model_dump_json(),created_at.isoformat()))
  return cp
 def list_checkpoints(self,tid,uid,wid,limit=20):
  with self._connect() as c:
   row=c.execute("SELECT 1 FROM tasks WHERE task_id=? AND owner_user_id=? AND workspace_id=?",(str(tid),str(uid),str(wid))).fetchone()
   if row is None:raise TaskNotFoundError(str(tid))
   rows=c.execute("SELECT checkpoint_id,task_id,sequence,state_json,created_at FROM task_checkpoints WHERE task_id=? ORDER BY sequence DESC LIMIT ?",(str(tid),limit)).fetchall()
  return [TaskCheckpoint(checkpoint_id=x["checkpoint_id"],task_id=x["task_id"],sequence=x["sequence"],state=json.loads(x["state_json"]),created_at=x["created_at"]) for x in rows]
 def latest_checkpoint(self,tid,uid,wid):
  checkpoints=self.list_checkpoints(tid,uid,wid,1)
  if not checkpoints:raise CheckpointNotFoundError(str(tid))
  return checkpoints[0]
 def get_checkpoint(self,checkpoint_id,tid,uid,wid):
  with self._connect() as c:
   row=c.execute("SELECT cp.checkpoint_id,cp.task_id,cp.sequence,cp.state_json,cp.created_at FROM task_checkpoints cp JOIN tasks t ON t.task_id=cp.task_id WHERE cp.checkpoint_id=? AND cp.task_id=? AND t.owner_user_id=? AND t.workspace_id=?",(str(checkpoint_id),str(tid),str(uid),str(wid))).fetchone()
  if row is None:raise CheckpointNotFoundError(str(checkpoint_id))
  return TaskCheckpoint(checkpoint_id=row["checkpoint_id"],task_id=row["task_id"],sequence=row["sequence"],state=json.loads(row["state_json"]),created_at=row["created_at"])

 def consume_approval(self,tid,uid,wid,step_id,tool_name,arguments):
  """Consume an exact, owner-approved tool action once before dispatch."""
  now=datetime.now(timezone.utc)
  encoded=json.dumps(arguments,separators=(",",":"),sort_keys=True,ensure_ascii=False)
  with self._connect() as c:
   c.execute("BEGIN IMMEDIATE")
   row=c.execute("SELECT approval_id FROM task_approvals WHERE task_id=? AND owner_user_id=? AND workspace_id=? AND step_id=? AND tool_name=? AND arguments_json=? AND status=? ORDER BY created_at DESC LIMIT 1",(str(tid),str(uid),str(wid),str(step_id),tool_name,encoded,ApprovalStatus.APPROVED.value)).fetchone()
   if row is None:return False
   cur=c.execute("UPDATE task_approvals SET status=?,resolved_at=? WHERE approval_id=? AND status=?",(ApprovalStatus.CONSUMED.value,now.isoformat(),row["approval_id"],ApprovalStatus.APPROVED.value))
   if cur.rowcount!=1:return False
   c.execute("INSERT INTO task_events(task_id,event_type,payload,created_at) VALUES(?,?,?,?)",(str(tid),"task.approval.consumed",json.dumps({"approval_id":row["approval_id"],"step_id":str(step_id),"tool_name":tool_name}),now.isoformat()))
   return True
 def save_plan(self,plan,uid,wid,created_at):
  """Persist a validated plan only while its task remains queued."""
  payload=plan.model_dump_json()
  with self._connect() as c:
   c.execute("BEGIN IMMEDIATE")
   task=c.execute("SELECT payload FROM tasks WHERE task_id=? AND owner_user_id=? AND workspace_id=?",(str(plan.task_id),str(uid),str(wid))).fetchone()
   if task is None:raise TaskNotFoundError(str(plan.task_id))
   record=TaskRecord.model_validate_json(task["payload"])
   if record.status!=TaskStatus.QUEUED:raise ValueError("A plan can only be saved while the task is queued")
   existing=c.execute("SELECT created_at FROM task_plans WHERE task_id=?",(str(plan.task_id),)).fetchone()
   first_created=existing["created_at"] if existing else created_at.isoformat()
   c.execute("INSERT INTO task_plans(task_id,owner_user_id,workspace_id,plan_json,created_at,updated_at) VALUES(?,?,?,?,?,?) ON CONFLICT(task_id) DO UPDATE SET plan_json=excluded.plan_json,updated_at=excluded.updated_at",(str(plan.task_id),str(uid),str(wid),payload,first_created,created_at.isoformat()))
   c.execute("INSERT INTO task_events(task_id,event_type,payload,created_at) VALUES(?,?,?,?)",(str(plan.task_id),"task.plan.created",payload,created_at.isoformat()))
  return plan
 def get_plan(self,tid,uid,wid):
  with self._connect() as c:
   row=c.execute("SELECT plan_json FROM task_plans WHERE task_id=? AND owner_user_id=? AND workspace_id=?",(str(tid),str(uid),str(wid))).fetchone()
  if row is None:raise PlanNotFoundError("Task plan not found")
  return TaskPlan.model_validate_json(row["plan_json"])

 @staticmethod
 def _redact_approval_arguments(value):
  sensitive=("password","secret","token","authorization","api_key","private_key")
  if isinstance(value,dict):
   return {str(key):("[REDACTED]" if any(part in str(key).lower() for part in sensitive) else SQLiteTaskStore._redact_approval_arguments(item)) for key,item in value.items()}
  if isinstance(value,list):return [SQLiteTaskStore._redact_approval_arguments(item) for item in value]
  return value
 def create_approval_request(self,task,approval,worker_id,created_at):
  """Atomically pause a leased task and create a redacted pending approval."""
  if not approval.step_id or not approval.tool_name:raise ValueError("Approval request is missing its plan step or tool")
  raw_arguments=approval.arguments
  arguments=self._redact_approval_arguments(raw_arguments)
  arguments_json=json.dumps(raw_arguments,separators=(",",":"),sort_keys=True,ensure_ascii=False)
  if len(arguments_json.encode("utf-8"))>65536:raise ValueError("Approval arguments exceed 64 KiB")
  request=ApprovalRequest(task_id=task.task_id,step_id=approval.step_id,tool_name=approval.tool_name,title=approval.title or approval.tool_name,arguments=arguments,status=ApprovalStatus.PENDING,created_at=created_at)
  payload=task.model_dump_json()
  with self._connect() as c:
   c.execute("BEGIN IMMEDIATE")
   now=datetime.now(timezone.utc).isoformat()
   live=c.execute("SELECT 1 FROM tasks WHERE task_id=? AND owner_user_id=? AND workspace_id=? AND lease_owner=? AND lease_expires_at>? AND json_extract(payload,'$.status')=?",(str(task.task_id),str(task.owner_id),str(task.workspace_id),str(worker_id),now,TaskStatus.RUNNING.value)).fetchone()
   if live is None:raise TaskNotFoundError("Worker lease lost before approval could be requested")
   c.execute("INSERT INTO task_approvals VALUES(?,?,?,?,?,?,?,?,?,?,?)",(str(request.approval_id),str(task.task_id),str(task.owner_id),str(task.workspace_id),str(request.step_id),request.tool_name,request.title,arguments_json,request.status.value,created_at.isoformat(),None))
   cur=c.execute("UPDATE tasks SET payload=?,lease_owner=NULL,lease_expires_at=NULL WHERE task_id=? AND lease_owner=?",(payload,str(task.task_id),str(worker_id)))
   if cur.rowcount!=1:raise TaskNotFoundError("Worker lease lost while pausing for approval")
   c.execute("INSERT INTO task_events(task_id,event_type,payload,created_at) VALUES(?,?,?,?)",(str(task.task_id),"task.waiting_approval",payload,created_at.isoformat()))
   c.execute("INSERT INTO task_events(task_id,event_type,payload,created_at) VALUES(?,?,?,?)",(str(task.task_id),"approval.requested",request.model_dump_json(),created_at.isoformat()))
  return request
 def list_approvals(self,uid,wid,limit=50,pending_only=True):
  with self._connect() as c:
   if pending_only:
    rows=c.execute("SELECT * FROM task_approvals WHERE owner_user_id=? AND workspace_id=? AND status=? ORDER BY created_at DESC LIMIT ?",(str(uid),str(wid),ApprovalStatus.PENDING.value,limit)).fetchall()
   else:
    rows=c.execute("SELECT * FROM task_approvals WHERE owner_user_id=? AND workspace_id=? ORDER BY created_at DESC LIMIT ?",(str(uid),str(wid),limit)).fetchall()
  return [ApprovalRequest(approval_id=row["approval_id"],task_id=row["task_id"],step_id=row["step_id"],tool_name=row["tool_name"],title=row["title"],arguments=self._redact_approval_arguments(json.loads(row["arguments_json"])),status=row["status"],created_at=row["created_at"],resolved_at=row["resolved_at"]) for row in rows]
 def resolve_approval(self,approval_id,uid,wid,approved,now=None):
  """Resolve one pending approval and safely requeue or cancel its waiting task."""
  now=now or datetime.now(timezone.utc)
  with self._connect() as c:
   c.execute("BEGIN IMMEDIATE")
   row=c.execute("SELECT * FROM task_approvals WHERE approval_id=? AND owner_user_id=? AND workspace_id=?",(str(approval_id),str(uid),str(wid))).fetchone()
   if row is None:raise ApprovalNotFoundError(str(approval_id))
   if row["status"]!=ApprovalStatus.PENDING.value:raise ValueError("Approval request has already been resolved")
   task_row=c.execute("SELECT payload FROM tasks WHERE task_id=? AND owner_user_id=? AND workspace_id=?",(row["task_id"],str(uid),str(wid))).fetchone()
   if task_row is None:raise TaskNotFoundError(row["task_id"])
   task=TaskRecord.model_validate_json(task_row["payload"])
   if task.status!=TaskStatus.WAITING_APPROVAL:raise ValueError("Task is no longer waiting for approval")
   if approved:
    cp_row=c.execute("SELECT checkpoint_id FROM task_checkpoints WHERE task_id=? ORDER BY sequence DESC LIMIT 1",(row["task_id"],)).fetchone()
    if cp_row is None:raise CheckpointNotFoundError("Approval task has no recovery checkpoint")
    task=transition_task(task,TaskStatus.QUEUED).model_copy(update={"resume_checkpoint_id":UUID(cp_row["checkpoint_id"])})
    event="task.approval.approved"
   else:
    task=transition_task(task,TaskStatus.CANCELLED)
    event="task.approval.rejected"
   payload=task.model_dump_json()
   c.execute("UPDATE tasks SET payload=?,lease_owner=NULL,lease_expires_at=NULL WHERE task_id=?",(payload,str(task.task_id)))
   status=ApprovalStatus.APPROVED if approved else ApprovalStatus.REJECTED
   c.execute("UPDATE task_approvals SET status=?,resolved_at=? WHERE approval_id=?",(status.value,now.isoformat(),str(approval_id)))
   c.execute("INSERT INTO task_events(task_id,event_type,payload,created_at) VALUES(?,?,?,?)",(str(task.task_id),event,payload,now.isoformat()))
   if not approved:c.execute("INSERT INTO task_events(task_id,event_type,payload,created_at) VALUES(?,?,?,?)",(str(task.task_id),"task.cancelled",payload,now.isoformat()))
   return ApprovalRequest(approval_id=row["approval_id"],task_id=row["task_id"],step_id=row["step_id"],tool_name=row["tool_name"],title=row["title"],arguments=self._redact_approval_arguments(json.loads(row["arguments_json"])),status=status,created_at=row["created_at"],resolved_at=now)


 def save_memory(self,memory,uid,wid):
  """Upsert one user-confirmed memory without crossing workspace boundaries."""
  from .memory import ProjectMemory
  now=datetime.now(timezone.utc)
  payload=memory.model_copy(update={"updated_at":now})
  with self._connect() as c:
   exists=c.execute("SELECT 1 FROM workspaces WHERE owner_user_id=? AND workspace_id=?",(str(uid),str(wid))).fetchone()
   if exists is None:raise TaskNotFoundError("Workspace not found")
   c.execute("INSERT INTO project_memory(memory_id,owner_user_id,workspace_id,memory_key,value,category,created_at,updated_at,expires_at) VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(owner_user_id,workspace_id,memory_key) DO UPDATE SET value=excluded.value,category=excluded.category,updated_at=excluded.updated_at,expires_at=excluded.expires_at",(str(payload.memory_id),str(uid),str(wid),payload.key,payload.value,payload.category,payload.created_at.isoformat(),payload.updated_at.isoformat(),payload.expires_at.isoformat()))
   row=c.execute("SELECT * FROM project_memory WHERE owner_user_id=? AND workspace_id=? AND memory_key=?",(str(uid),str(wid),payload.key)).fetchone()
  return ProjectMemory(memory_id=row["memory_id"],key=row["memory_key"],value=row["value"],category=row["category"],created_at=row["created_at"],updated_at=row["updated_at"],expires_at=row["expires_at"])

 def list_memory(self,uid,wid,limit=100):
  now=datetime.now(timezone.utc).isoformat()
  with self._connect() as c:
   c.execute("DELETE FROM project_memory WHERE owner_user_id=? AND workspace_id=? AND expires_at<=?",(str(uid),str(wid),now))
   rows=c.execute("SELECT * FROM project_memory WHERE owner_user_id=? AND workspace_id=? ORDER BY updated_at DESC LIMIT ?",(str(uid),str(wid),limit)).fetchall()
  from .memory import ProjectMemory
  return [ProjectMemory(memory_id=x["memory_id"],key=x["memory_key"],value=x["value"],category=x["category"],created_at=x["created_at"],updated_at=x["updated_at"],expires_at=x["expires_at"]) for x in rows]

 def delete_memory(self,memory_id,uid,wid):
  with self._connect() as c:
   cur=c.execute("DELETE FROM project_memory WHERE memory_id=? AND owner_user_id=? AND workspace_id=?",(str(memory_id),str(uid),str(wid)))
   return cur.rowcount==1

 def clear_memory(self,uid,wid):
  with self._connect() as c:
   cur=c.execute("DELETE FROM project_memory WHERE owner_user_id=? AND workspace_id=?",(str(uid),str(wid)))
   return cur.rowcount



 def _redact_failure_text(self, value):
  import re
  text = str(value or "")
  text = re.sub(
   r'(?i)(Authorization\s*:\s*)(?:(?:Bearer|Basic)\s+)?[^\s,;]+(?:\s+[A-Za-z0-9._~+/=-]+)?',
   lambda m: m.group(1) + '[REDACTED]',
   text,
  )
  pattern = r"""(?i)(["']?(?:password|secret|token|api[_-]?key|private[_-]?key)["']?\s*[:=]\s*)(?:"[^"]*"|'[^']*'|[^\s,;}]+)"""
  text = re.sub(pattern, lambda m: m.group(1) + '"[REDACTED]"', text)
  text = re.sub(
   r'(?i)\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+',
   lambda m: m.group(1) + ' [REDACTED]',
   text,
  )
  return text[:20000]

 def record_failure(
  self, stage, error, task_id=None, owner_id=None,
  workspace_id=None, traceback_text=None, created_at=None
 ):
  """Persist a sanitized diagnostic failure."""
  failure_id = uuid4()
  error_type = type(error).__name__ if isinstance(error, BaseException) else "Error"
  message = self._redact_failure_text(error)
  trace = self._redact_failure_text(traceback_text) if traceback_text else None
  timestamp = created_at or datetime.now(timezone.utc)
  if isinstance(timestamp, datetime):
   timestamp = timestamp.isoformat()

  with self._connect() as c:
   c.execute(
    "INSERT INTO failure_logs(failure_id,task_id,owner_user_id,workspace_id,stage,error_type,error_message,traceback_text,created_at,status) VALUES(?,?,?,?,?,?,?,?,?,?)",
    (
     str(failure_id), str(task_id) if task_id else None,
     str(owner_id) if owner_id else None,
     str(workspace_id) if workspace_id else None,
     self._redact_failure_text(stage)[:120],
     error_type[:120], message, trace, str(timestamp), "open",
    ),
   )
  return failure_id

 def list_failures(self, owner_id, workspace_id, limit=50):
  """List failures belonging only to the requested workspace."""
  limit = max(1, min(int(limit), 200))
  with self._connect() as c:
   rows = c.execute(
    "SELECT * FROM failure_logs WHERE owner_user_id=? AND workspace_id=? ORDER BY created_at DESC LIMIT ?",
    (str(owner_id), str(workspace_id), limit),
   ).fetchall()
  return [dict(row) for row in rows]

 def update_failure_status(self, failure_id, owner_id, workspace_id, status):
  """Update a failure only inside its owning workspace."""
  allowed = {"open", "investigating", "resolved", "ignored"}
  if status not in allowed:
   raise ValueError("Invalid failure status")
  with self._connect() as c:
   cur = c.execute(
    "UPDATE failure_logs SET status=? WHERE failure_id=? AND owner_user_id=? AND workspace_id=?",
    (status, str(failure_id), str(owner_id), str(workspace_id)),
   )
  return cur.rowcount == 1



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
    title=content.strip().replace("\\n"," ")[:80] or "New chat"
   c.execute("UPDATE conversations SET title=?,updated_at=? WHERE conversation_id=? AND owner_user_id=? AND workspace_id=?",(title,now,str(conversation_id),str(owner_id),str(workspace_id)))
  return message

 def list_conversation_messages(self,conversation_id,owner_id,workspace_id,limit=100):
  with self._connect() as c:
   rows=c.execute("SELECT message_id,conversation_id,role,content,provider_id,model_id,created_at FROM conversation_messages WHERE conversation_id=? AND owner_user_id=? AND workspace_id=? ORDER BY created_at DESC,message_id DESC LIMIT ?",(str(conversation_id),str(owner_id),str(workspace_id),int(limit))).fetchall()
  return [dict(row) for row in reversed(rows)]


class PostgresTaskStore(SQLiteTaskStore):
 """PostgreSQL runtime implementation of the task/account store interface."""

 def __init__(self, database_url: str):
  if not database_url.startswith(("postgres://", "postgresql://", "postgresql+psycopg://")):
   raise ValueError("PostgresTaskStore requires a PostgreSQL connection URL")
  super().__init__(database_url)
