"""Durable, workspace-scoped scheduled task definitions and execution records."""
from __future__ import annotations
import json
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .tasking import ExecutionBudget

class ScheduleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    goal: str = Field(min_length=1, max_length=10000)
    recurrence: Literal["once", "hourly", "daily", "weekly", "custom"]
    timezone: str = Field(min_length=1, max_length=64)
    run_at: datetime
    interval_minutes: int | None = Field(default=None, ge=5, le=525600)
    budget: ExecutionBudget = Field(default_factory=ExecutionBudget)
    @model_validator(mode="after")
    def validate_recurrence(self):
        try: ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError) as error: raise ValueError("Unknown IANA timezone") from error
        if self.run_at.tzinfo is None: raise ValueError("run_at must include a timezone offset")
        if self.recurrence == "custom" and self.interval_minutes is None: raise ValueError("custom recurrence requires interval_minutes")
        if self.recurrence != "custom" and self.interval_minutes is not None: raise ValueError("interval_minutes is only valid for custom recurrence")
        return self

def next_occurrence(schedule, after):
    zone=ZoneInfo(schedule["timezone"])
    candidate=datetime.fromisoformat(schedule["next_run_at"]).astimezone(zone)
    if schedule["recurrence"] == "once": return None
    after_utc=after.astimezone(timezone.utc)
    if schedule["recurrence"] in {"hourly", "custom"}:
        interval=timedelta(hours=1) if schedule["recurrence"] == "hourly" else timedelta(minutes=int(schedule["interval_minutes"]))
        candidate_utc=candidate.astimezone(timezone.utc)
        while candidate_utc <= after_utc: candidate_utc += interval
        return candidate_utc
    increment=timedelta(days=1) if schedule["recurrence"] == "daily" else timedelta(weeks=1)
    while candidate.astimezone(timezone.utc) <= after_utc:
        candidate += increment
        # Advance through a daylight-saving gap to the first valid local minute.
        normalized=candidate.astimezone(timezone.utc).astimezone(zone)
        while (normalized.year,normalized.month,normalized.day,normalized.hour,normalized.minute) != (candidate.year,candidate.month,candidate.day,candidate.hour,candidate.minute):
            candidate += timedelta(minutes=1)
            normalized=candidate.astimezone(timezone.utc).astimezone(zone)
        candidate=normalized
    return candidate.astimezone(timezone.utc)

class ScheduleStore:
    def __init__(self, database_url):
        from .database import connect_database
        self._connect=lambda: connect_database(str(database_url))
        with self._connect() as c:
            c.execute("CREATE TABLE IF NOT EXISTS scheduled_tasks(schedule_id TEXT PRIMARY KEY,owner_user_id TEXT NOT NULL,workspace_id TEXT NOT NULL,goal TEXT NOT NULL,recurrence TEXT NOT NULL,timezone TEXT NOT NULL,run_at TEXT NOT NULL,next_run_at TEXT,interval_minutes INTEGER,budget_json TEXT NOT NULL,status TEXT NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL)")
            c.execute("CREATE INDEX IF NOT EXISTS idx_scheduled_due ON scheduled_tasks(status,next_run_at)")
            c.execute("CREATE TABLE IF NOT EXISTS scheduled_task_audit(event_id TEXT PRIMARY KEY,owner_user_id TEXT NOT NULL,workspace_id TEXT NOT NULL,event_type TEXT NOT NULL,created_at TEXT NOT NULL)")
            c.execute("CREATE TABLE IF NOT EXISTS scheduled_task_executions(execution_id TEXT PRIMARY KEY,schedule_id TEXT NOT NULL,owner_user_id TEXT NOT NULL,workspace_id TEXT NOT NULL,task_id TEXT,status TEXT NOT NULL,attempts INTEGER NOT NULL DEFAULT 0,started_at TEXT,finished_at TEXT,log TEXT NOT NULL DEFAULT '',created_at TEXT NOT NULL,UNIQUE(schedule_id,created_at))")
            c.execute("CREATE INDEX IF NOT EXISTS idx_scheduled_exec_owner ON scheduled_task_executions(owner_user_id,workspace_id,created_at)")
    @staticmethod
    def _schedule(row):
        result=dict(row); result["budget"]=json.loads(result.pop("budget_json")); return result
    def list(self,owner,workspace):
        with self._connect() as c: rows=c.execute("SELECT * FROM scheduled_tasks WHERE owner_user_id=? AND workspace_id=? ORDER BY created_at DESC",(str(owner),str(workspace))).fetchall()
        return [self._schedule(r) for r in rows]
    def create(self,owner,workspace,data,now):
        sid=uuid4(); next_at=data.run_at.astimezone(timezone.utc).isoformat()
        with self._connect() as c:
            c.execute("INSERT INTO scheduled_tasks VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",(str(sid),str(owner),str(workspace),data.goal,data.recurrence,data.timezone,data.run_at.isoformat(),next_at,data.interval_minutes,data.budget.model_dump_json(),"active",now.isoformat(),now.isoformat()))
            c.execute("INSERT INTO scheduled_task_audit(event_id,owner_user_id,workspace_id,event_type,created_at) VALUES(?,?,?,?,?)",(str(uuid4()),str(owner),str(workspace),"schedule.created",now.isoformat()))
            row=c.execute("SELECT * FROM scheduled_tasks WHERE schedule_id=?",(str(sid),)).fetchone()
        return self._schedule(row)
    def get(self,sid,owner,workspace):
        with self._connect() as c: row=c.execute("SELECT * FROM scheduled_tasks WHERE schedule_id=? AND owner_user_id=? AND workspace_id=?",(str(sid),str(owner),str(workspace))).fetchone()
        return self._schedule(row) if row else None
    def update(self,sid,owner,workspace,data,now):
        next_at=data.run_at.astimezone(timezone.utc).isoformat()
        with self._connect() as c:
            cur=c.execute("UPDATE scheduled_tasks SET goal=?,recurrence=?,timezone=?,run_at=?,next_run_at=?,interval_minutes=?,budget_json=?,status='active',updated_at=? WHERE schedule_id=? AND owner_user_id=? AND workspace_id=?",(data.goal,data.recurrence,data.timezone,data.run_at.isoformat(),next_at,data.interval_minutes,data.budget.model_dump_json(),now.isoformat(),str(sid),str(owner),str(workspace)))
            if cur.rowcount!=1: return None
            row=c.execute("SELECT * FROM scheduled_tasks WHERE schedule_id=?",(str(sid),)).fetchone()
            c.execute("INSERT INTO scheduled_task_audit(event_id,owner_user_id,workspace_id,event_type,created_at) VALUES(?,?,?,?,?)",(str(uuid4()),str(owner),str(workspace),"schedule.updated",now.isoformat()))
        return self._schedule(row)
    def set_status(self,sid,owner,workspace,status,now,expected=None):
        with self._connect() as c:
            if expected is None:cur=c.execute("UPDATE scheduled_tasks SET status=?,updated_at=? WHERE schedule_id=? AND owner_user_id=? AND workspace_id=?",(status,now.isoformat(),str(sid),str(owner),str(workspace)))
            else:cur=c.execute("UPDATE scheduled_tasks SET status=?,updated_at=? WHERE schedule_id=? AND owner_user_id=? AND workspace_id=? AND status=?",(status,now.isoformat(),str(sid),str(owner),str(workspace),expected))
            if cur.rowcount==1:c.execute("INSERT INTO scheduled_task_audit(event_id,owner_user_id,workspace_id,event_type,created_at) VALUES(?,?,?,?,?)",(str(uuid4()),str(owner),str(workspace),"schedule."+status,now.isoformat()))
            return cur.rowcount==1
    def delete(self,sid,owner,workspace):
        with self._connect() as c:
            cur=c.execute("DELETE FROM scheduled_tasks WHERE schedule_id=? AND owner_user_id=? AND workspace_id=?",(str(sid),str(owner),str(workspace)))
            if cur.rowcount==1:c.execute("INSERT INTO scheduled_task_audit(event_id,owner_user_id,workspace_id,event_type,created_at) VALUES(?,?,?,?,?)",(str(uuid4()),str(owner),str(workspace),"schedule.deleted",datetime.now(timezone.utc).isoformat()))
            return cur.rowcount==1
    def history(self,sid,owner,workspace):
        with self._connect() as c: return [dict(r) for r in c.execute("SELECT * FROM scheduled_task_executions WHERE schedule_id=? AND owner_user_id=? AND workspace_id=? ORDER BY created_at DESC LIMIT 100",(str(sid),str(owner),str(workspace))).fetchall()]
    def claim_due(self,now):
        with self._connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("SELECT * FROM scheduled_tasks WHERE status='active' AND next_run_at<=? ORDER BY next_run_at LIMIT 1",(now.astimezone(timezone.utc).isoformat(),)).fetchone()
            if not row: return None
            schedule=self._schedule(row); eid=uuid4(); occurrence=schedule["next_run_at"]
            c.execute("INSERT INTO scheduled_task_executions(execution_id,schedule_id,owner_user_id,workspace_id,status,attempts,started_at,created_at) VALUES(?,?,?,?,?,?,?,?)",(str(eid),schedule["schedule_id"],schedule["owner_user_id"],schedule["workspace_id"],"queued",0,now.isoformat(),occurrence))
            nxt=next_occurrence(schedule,now)
            if nxt is None: c.execute("UPDATE scheduled_tasks SET status='completed',next_run_at=NULL,updated_at=? WHERE schedule_id=?",(now.isoformat(),schedule["schedule_id"]))
            else: c.execute("UPDATE scheduled_tasks SET next_run_at=?,updated_at=? WHERE schedule_id=?",(nxt.isoformat(),now.isoformat(),schedule["schedule_id"]))
            return {**schedule,"execution_id":str(eid),"scheduled_for":occurrence,"attempts":0}
    def record_attempt(self,eid,now):
        with self._connect() as c:
            c.execute("UPDATE scheduled_task_executions SET attempts=attempts+1,started_at=? WHERE execution_id=? AND status IN ('queued','retrying')",(now.isoformat(),str(eid)))
    def claim_stale_execution(self,now,stale_before,max_attempts=3):
        with self._connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("SELECT e.*,s.goal,s.budget_json FROM scheduled_task_executions e JOIN scheduled_tasks s ON s.schedule_id=e.schedule_id WHERE e.status IN ('queued','retrying') AND e.started_at<=? ORDER BY e.started_at LIMIT 1",(stale_before.isoformat(),)).fetchone()
            if row is None:return None
            if int(row["attempts"])>=max_attempts:
                c.execute("UPDATE scheduled_task_executions SET status='failed',finished_at=?,log='Execution recovery attempt limit reached; no duplicate task was launched.' WHERE execution_id=? AND started_at<=?",(now.isoformat(),row["execution_id"],stale_before.isoformat()))
                return None
            cur=c.execute("UPDATE scheduled_task_executions SET status='retrying',started_at=?,attempts=attempts+1 WHERE execution_id=? AND started_at<=? AND status IN ('queued','retrying')",(now.isoformat(),row["execution_id"],stale_before.isoformat()))
            if cur.rowcount!=1:return None
            return {"execution_id":row["execution_id"],"schedule_id":row["schedule_id"],"owner_user_id":row["owner_user_id"],"workspace_id":row["workspace_id"],"task_id":row["task_id"],"attempts":int(row["attempts"])+1,"goal":row["goal"],"budget":json.loads(row["budget_json"])}
    def pending_executions(self):
        with self._connect() as c:
            return [dict(r) for r in c.execute("SELECT execution_id,owner_user_id,workspace_id,task_id FROM scheduled_task_executions WHERE status='queued' AND task_id IS NOT NULL ORDER BY created_at LIMIT 100",()).fetchall()]
    def finish_execution(self,eid,status,task_id,log,now):
        with self._connect() as c: c.execute("UPDATE scheduled_task_executions SET status=?,task_id=?,finished_at=?,log=? WHERE execution_id=? AND status IN ('queued','retrying')",(status,str(task_id) if task_id else None,now.isoformat(),log[:4000],str(eid)))
