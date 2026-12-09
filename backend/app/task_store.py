from __future__ import annotations
"""SQLite persistence for accounts, workspaces, tasks, events and checkpoints."""
import json,sqlite3
from datetime import datetime,timezone
from pathlib import Path
from uuid import UUID,uuid4
from .tasking import ApprovalRequest,ApprovalStatus,TaskCheckpoint,TaskRecord,TaskStatus,transition_task
from .planning import TaskPlan
from .approvals import ApprovalRequest,ApprovalStatus
class TaskNotFoundError(LookupError): pass
class UserAlreadyExistsError(LookupError): pass
class CheckpointNotFoundError(LookupError): pass
class PlanNotFoundError(LookupError): pass
class ApprovalNotFoundError(LookupError): pass
class SQLiteTaskStore:
 def __init__(self,database_path):
  self.database_path=str(database_path);Path(self.database_path).parent.mkdir(parents=True,exist_ok=True)
  with self._connect() as c:
   c.execute("CREATE TABLE IF NOT EXISTS users(user_id TEXT PRIMARY KEY,email TEXT NOT NULL UNIQUE COLLATE NOCASE,password_hash TEXT NOT NULL,created_at TEXT NOT NULL,token_version INTEGER NOT NULL DEFAULT 0)")
   user_cols={x["name"] for x in c.execute("PRAGMA table_info(users)")}
   if "token_version" not in user_cols:c.execute("ALTER TABLE users ADD COLUMN token_version INTEGER NOT NULL DEFAULT 0")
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
   c.execute("CREATE TABLE IF NOT EXISTS task_checkpoints(checkpoint_id TEXT PRIMARY KEY,task_id TEXT NOT NULL,sequence INTEGER NOT NULL,state_json TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(task_id,sequence),FOREIGN KEY(task_id) REFERENCES tasks(task_id))")
   c.execute("CREATE INDEX IF NOT EXISTS idx_checkpoints_task_sequence ON task_checkpoints(task_id,sequence)")
   c.execute("CREATE TABLE IF NOT EXISTS task_plans(task_id TEXT PRIMARY KEY,owner_user_id TEXT NOT NULL,workspace_id TEXT NOT NULL,plan_json TEXT NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,FOREIGN KEY(task_id) REFERENCES tasks(task_id))")
   c.execute("CREATE TABLE IF NOT EXISTS task_approvals(approval_id TEXT PRIMARY KEY,task_id TEXT NOT NULL,owner_user_id TEXT NOT NULL,workspace_id TEXT NOT NULL,step_id TEXT NOT NULL,tool_name TEXT NOT NULL,title TEXT NOT NULL,arguments_json TEXT NOT NULL,status TEXT NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,decided_by TEXT,FOREIGN KEY(task_id) REFERENCES tasks(task_id))")
   c.execute("CREATE INDEX IF NOT EXISTS idx_task_approvals_scope ON task_approvals(task_id,owner_user_id,workspace_id,status)")
   c.execute("CREATE TABLE IF NOT EXISTS task_approvals(approval_id TEXT PRIMARY KEY,task_id TEXT NOT NULL,owner_user_id TEXT NOT NULL,workspace_id TEXT NOT NULL,step_id TEXT NOT NULL,tool_name TEXT NOT NULL,title TEXT NOT NULL,arguments_json TEXT NOT NULL,status TEXT NOT NULL,created_at TEXT NOT NULL,resolved_at TEXT,FOREIGN KEY(task_id) REFERENCES tasks(task_id))")
   c.execute("CREATE INDEX IF NOT EXISTS idx_approvals_owner_status ON task_approvals(owner_user_id,workspace_id,status,created_at)")
   c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_approvals_one_pending_per_task ON task_approvals(task_id) WHERE status='pending'")
 def _connect(self):
  c=sqlite3.connect(self.database_path,timeout=10);c.row_factory=sqlite3.Row;c.execute("PRAGMA foreign_keys=ON");return c
 def create_user(self,email,password_hash,created_at):
  uid,wid=uuid4(),uuid4()
  with self._connect() as c:
   try:c.execute("INSERT INTO users(user_id,email,password_hash,created_at) VALUES(?,?,?,?)",(str(uid),email.strip().lower(),password_hash,created_at))
   except sqlite3.IntegrityError as e:raise UserAlreadyExistsError(email) from e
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
 def revoke_user_tokens(self,uid,wid):
  with self._connect() as c:
   cur=c.execute("UPDATE users SET token_version=token_version+1 WHERE user_id=? AND EXISTS(SELECT 1 FROM workspaces WHERE owner_user_id=? AND workspace_id=?)",(str(uid),str(uid),str(wid)))
   if cur.rowcount==0:return None
   return int(c.execute("SELECT token_version FROM users WHERE user_id=?",(str(uid),)).fetchone()["token_version"])
 def create(self,task,owner_id,workspace_id):
  task=task.model_copy(update={"owner_id":owner_id,"workspace_id":workspace_id});p=task.model_dump_json()
  with self._connect() as c:
   c.execute("INSERT INTO tasks(task_id,payload,created_at,owner_user_id,workspace_id) VALUES(?,?,?,?,?)",(str(task.task_id),p,task.created_at.isoformat(),str(owner_id),str(workspace_id)))
   c.execute("INSERT INTO task_events(task_id,event_type,payload,created_at) VALUES(?,?,?,?)",(str(task.task_id),"task.created",p,task.created_at.isoformat()))
  return task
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
 def claim_next_task(self,worker_id,lease_seconds=60):
  """Atomically claim a queued task and establish a time-limited worker lease."""
  from datetime import datetime,timedelta,timezone
  now=datetime.now(timezone.utc);expires=(now+timedelta(seconds=lease_seconds)).isoformat()
  with self._connect() as c:
   c.execute("BEGIN IMMEDIATE")
   row=c.execute("SELECT payload FROM tasks WHERE json_extract(payload,'$.status')=? ORDER BY created_at,task_id LIMIT 1",(TaskStatus.QUEUED.value,)).fetchone()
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
  terminal=task.status in {TaskStatus.SUCCEEDED,TaskStatus.FAILED,TaskStatus.CANCELLED}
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

 def request_approval(self,tid,uid,wid,worker_id,tool_name,step_id,title,arguments):
  """Atomically pause a live task and persist a scoped approval request."""
  from datetime import datetime,timezone
  now=datetime.now(timezone.utc)
  with self._connect() as c:
   c.execute("BEGIN IMMEDIATE")
   row=c.execute("SELECT payload,lease_owner,lease_expires_at FROM tasks WHERE task_id=? AND owner_user_id=? AND workspace_id=?",(str(tid),str(uid),str(wid))).fetchone()
   if row is None:raise TaskNotFoundError(str(tid))
   if row["lease_owner"]!=str(worker_id) or not row["lease_expires_at"] or row["lease_expires_at"]<=now.isoformat():
    raise TaskNotFoundError("Worker lease lost before approval request")
   task=TaskRecord.model_validate_json(row["payload"])
   if task.status!=TaskStatus.RUNNING:raise ValueError("Only a running task can request approval")
   pending=c.execute("SELECT approval_id FROM task_approvals WHERE task_id=? AND status=?",(str(tid),ApprovalStatus.PENDING.value)).fetchone()
   if pending:raise ValueError("Task already has a pending approval request")
   checkpoint=c.execute("SELECT checkpoint_id FROM task_checkpoints WHERE task_id=? ORDER BY sequence DESC LIMIT 1",(str(tid),)).fetchone()
   checkpoint_id=UUID(checkpoint["checkpoint_id"]) if checkpoint else task.resume_checkpoint_id
   waiting=transition_task(task,TaskStatus.WAITING_APPROVAL).model_copy(update={"resume_checkpoint_id":checkpoint_id})
   approval=ApprovalRequest(task_id=tid,step_id=str(step_id),tool_name=tool_name,title=title,arguments=arguments,created_at=now,updated_at=now)
   c.execute("INSERT INTO task_approvals VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",(str(approval.approval_id),str(tid),str(uid),str(wid),approval.step_id,approval.tool_name,approval.title,json.dumps(approval.arguments,separators=(",",":"),sort_keys=True,ensure_ascii=False),approval.status.value,now.isoformat(),now.isoformat(),None))
   payload=waiting.model_dump_json()
   cur=c.execute("UPDATE tasks SET payload=?,lease_owner=NULL,lease_expires_at=NULL WHERE task_id=? AND owner_user_id=? AND workspace_id=? AND lease_owner=? AND lease_expires_at>?",(payload,str(tid),str(uid),str(wid),str(worker_id),now.isoformat()))
   if cur.rowcount!=1:raise TaskNotFoundError("Worker lease lost while creating approval")
   c.execute("INSERT INTO task_events(task_id,event_type,payload,created_at) VALUES(?,?,?,?)",(str(tid),"task.approval.requested",approval.model_dump_json(),now.isoformat()))
   c.execute("INSERT INTO task_events(task_id,event_type,payload,created_at) VALUES(?,?,?,?)",(str(tid),"task.waiting_approval",payload,now.isoformat()))
  return approval,waiting
 def list_approvals(self,tid,uid,wid):
  with self._connect() as c:
   exists=c.execute("SELECT 1 FROM tasks WHERE task_id=? AND owner_user_id=? AND workspace_id=?",(str(tid),str(uid),str(wid))).fetchone()
   if exists is None:raise TaskNotFoundError(str(tid))
   rows=c.execute("SELECT * FROM task_approvals WHERE task_id=? AND owner_user_id=? AND workspace_id=? ORDER BY created_at,approval_id",(str(tid),str(uid),str(wid))).fetchall()
  return [ApprovalRequest(approval_id=x["approval_id"],task_id=x["task_id"],step_id=x["step_id"],tool_name=x["tool_name"],title=x["title"],arguments=json.loads(x["arguments_json"]),status=x["status"],created_at=x["created_at"],updated_at=x["updated_at"],decided_by=x["decided_by"]) for x in rows]
 def decide_approval(self,tid,approval_id,uid,wid,approved):
  """Apply one owner decision and atomically queue or cancel the waiting task."""
  from datetime import datetime,timezone
  now=datetime.now(timezone.utc)
  with self._connect() as c:
   c.execute("BEGIN IMMEDIATE")
   row=c.execute("SELECT * FROM task_approvals WHERE approval_id=? AND task_id=? AND owner_user_id=? AND workspace_id=?",(str(approval_id),str(tid),str(uid),str(wid))).fetchone()
   if row is None:raise TaskNotFoundError(str(approval_id))
   if row["status"]!=ApprovalStatus.PENDING.value:raise ValueError("Approval request has already been decided")
   task_row=c.execute("SELECT payload FROM tasks WHERE task_id=? AND owner_user_id=? AND workspace_id=?",(str(tid),str(uid),str(wid))).fetchone()
   if task_row is None:raise TaskNotFoundError(str(tid))
   task=TaskRecord.model_validate_json(task_row["payload"])
   if task.status!=TaskStatus.WAITING_APPROVAL:raise ValueError("Task is not waiting for approval")
   status=ApprovalStatus.APPROVED if approved else ApprovalStatus.REJECTED
   if approved:
    cp=c.execute("SELECT checkpoint_id FROM task_checkpoints WHERE task_id=? ORDER BY sequence DESC LIMIT 1",(str(tid),)).fetchone()
    checkpoint_id=UUID(cp["checkpoint_id"]) if cp else task.resume_checkpoint_id
    updated_task=transition_task(task,TaskStatus.QUEUED).model_copy(update={"resume_checkpoint_id":checkpoint_id})
    task_event="task.approval.granted"
   else:
    updated_task=transition_task(task,TaskStatus.CANCELLED)
    task_event="task.approval.rejected"
   c.execute("UPDATE task_approvals SET status=?,updated_at=?,decided_by=? WHERE approval_id=? AND status=?",(status.value,now.isoformat(),str(uid),str(approval_id),ApprovalStatus.PENDING.value))
   payload=updated_task.model_dump_json()
   c.execute("UPDATE tasks SET payload=?,lease_owner=NULL,lease_expires_at=NULL WHERE task_id=? AND owner_user_id=? AND workspace_id=?",(payload,str(tid),str(uid),str(wid)))
   c.execute("INSERT INTO task_events(task_id,event_type,payload,created_at) VALUES(?,?,?,?)",(str(tid),task_event,row["approval_id"],now.isoformat()))
   c.execute("INSERT INTO task_events(task_id,event_type,payload,created_at) VALUES(?,?,?,?)",(str(tid),"task.queued_after_approval" if approved else "task.cancelled",payload,now.isoformat()))
   updated_approval=ApprovalRequest(approval_id=row["approval_id"],task_id=row["task_id"],step_id=row["step_id"],tool_name=row["tool_name"],title=row["title"],arguments=json.loads(row["arguments_json"]),status=status,created_at=row["created_at"],updated_at=now,decided_by=uid)
  return updated_approval,updated_task
 def consume_approval(self,tid,uid,wid,step_id,tool_name,arguments):
  """Consume a matching one-time approval before dispatching its tool."""
  from datetime import datetime,timezone
  now=datetime.now(timezone.utc)
  encoded=json.dumps(arguments,separators=(",",":"),sort_keys=True,ensure_ascii=False)
  with self._connect() as c:
   c.execute("BEGIN IMMEDIATE")
   row=c.execute("SELECT approval_id FROM task_approvals WHERE task_id=? AND owner_user_id=? AND workspace_id=? AND step_id=? AND tool_name=? AND arguments_json=? AND status=? ORDER BY created_at DESC LIMIT 1",(str(tid),str(uid),str(wid),str(step_id),tool_name,encoded,ApprovalStatus.APPROVED.value)).fetchone()
   if row is None:return False
   cur=c.execute("UPDATE task_approvals SET status=?,updated_at=? WHERE approval_id=? AND status=?",(ApprovalStatus.CONSUMED.value,now.isoformat(),row["approval_id"],ApprovalStatus.APPROVED.value))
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
  arguments=self._redact_approval_arguments(approval.arguments)
  arguments_json=json.dumps(arguments,separators=(",",":"),ensure_ascii=False)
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
  return [ApprovalRequest(approval_id=row["approval_id"],task_id=row["task_id"],step_id=row["step_id"],tool_name=row["tool_name"],title=row["title"],arguments=json.loads(row["arguments_json"]),status=row["status"],created_at=row["created_at"],resolved_at=row["resolved_at"]) for row in rows]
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
    cp_row=c.execute("SELECT * FROM task_checkpoints WHERE task_id=? ORDER BY sequence DESC LIMIT 1",(row["task_id"],)).fetchone()
    if cp_row is None:raise CheckpointNotFoundError("Approval task has no recovery checkpoint")
    state=json.loads(cp_row["state_json"])
    approved_steps=state.get("approved_steps",[])
    if not isinstance(approved_steps,list):raise ValueError("Checkpoint approval state is invalid")
    if row["step_id"] not in approved_steps:approved_steps.append(row["step_id"])
    state["approved_steps"]=approved_steps
    sequence=int(c.execute("SELECT COALESCE(MAX(sequence),0)+1 AS n FROM task_checkpoints WHERE task_id=?",(row["task_id"],)).fetchone()["n"])
    checkpoint=TaskCheckpoint(task_id=task.task_id,sequence=sequence,state=state,created_at=now)
    c.execute("INSERT INTO task_checkpoints VALUES(?,?,?,?,?)",(str(checkpoint.checkpoint_id),str(task.task_id),sequence,json.dumps(state,separators=(",",":"),ensure_ascii=False),now.isoformat()))
    task=transition_task(task,TaskStatus.QUEUED).model_copy(update={"resume_checkpoint_id":checkpoint.checkpoint_id})
    event="task.approval.approved"
    c.execute("INSERT INTO task_events(task_id,event_type,payload,created_at) VALUES(?,?,?,?)",(str(task.task_id),"task.checkpoint.created",checkpoint.model_dump_json(),now.isoformat()))
   else:
    task=transition_task(task,TaskStatus.CANCELLED)
    event="task.approval.rejected"
   payload=task.model_dump_json()
   c.execute("UPDATE tasks SET payload=?,lease_owner=NULL,lease_expires_at=NULL WHERE task_id=?",(payload,str(task.task_id)))
   status=ApprovalStatus.APPROVED if approved else ApprovalStatus.REJECTED
   c.execute("UPDATE task_approvals SET status=?,resolved_at=? WHERE approval_id=?",(status.value,now.isoformat(),str(approval_id)))
   c.execute("INSERT INTO task_events(task_id,event_type,payload,created_at) VALUES(?,?,?,?)",(str(task.task_id),event,payload,now.isoformat()))
   if not approved:c.execute("INSERT INTO task_events(task_id,event_type,payload,created_at) VALUES(?,?,?,?)",(str(task.task_id),"task.cancelled",payload,now.isoformat()))
   return ApprovalRequest(approval_id=row["approval_id"],task_id=row["task_id"],step_id=row["step_id"],tool_name=row["tool_name"],title=row["title"],arguments=json.loads(row["arguments_json"]),status=status,created_at=row["created_at"],resolved_at=now)
