"""Typed task lifecycle contracts for TIGER AI."""
from datetime import datetime,timezone
from enum import StrEnum
from uuid import UUID,uuid4
from pydantic import BaseModel,ConfigDict,Field
class TaskStatus(StrEnum):
 QUEUED="queued";PLANNING="planning";RUNNING="running";WAITING_APPROVAL="waiting_approval";SUCCEEDED="succeeded";FAILED="failed";CANCELLED="cancelled"
class ExecutionBudget(BaseModel):
 model_config=ConfigDict(frozen=True)
 max_steps:int=Field(default=20,ge=1,le=200)
 max_tool_calls:int=Field(default=30,ge=0,le=300)
 max_runtime_seconds:int=Field(default=300,ge=1,le=3600)
 max_retries:int=Field(default=2,ge=0,le=5)
class TaskCreate(BaseModel):
 goal:str=Field(min_length=1,max_length=10000)
 budget:ExecutionBudget=Field(default_factory=ExecutionBudget)
class TaskRecord(BaseModel):
 task_id:UUID=Field(default_factory=uuid4)
 goal:str=Field(min_length=1,max_length=10000)
 status:TaskStatus=TaskStatus.QUEUED
 budget:ExecutionBudget=Field(default_factory=ExecutionBudget)
 created_at:datetime=Field(default_factory=lambda:datetime.now(timezone.utc))
 owner_id:UUID|None=None
 workspace_id:UUID|None=None
_ALLOWED={TaskStatus.QUEUED:{TaskStatus.PLANNING,TaskStatus.CANCELLED},TaskStatus.PLANNING:{TaskStatus.RUNNING,TaskStatus.WAITING_APPROVAL,TaskStatus.FAILED,TaskStatus.CANCELLED},TaskStatus.RUNNING:{TaskStatus.WAITING_APPROVAL,TaskStatus.SUCCEEDED,TaskStatus.FAILED,TaskStatus.CANCELLED},TaskStatus.WAITING_APPROVAL:{TaskStatus.RUNNING,TaskStatus.CANCELLED},TaskStatus.SUCCEEDED:set(),TaskStatus.FAILED:set(),TaskStatus.CANCELLED:set()}
def transition_task(task,next_status):
 if next_status not in _ALLOWED[task.status]:raise ValueError(f"Invalid task transition: {task.status} -> {next_status}")
 return task.model_copy(update={"status":next_status})
