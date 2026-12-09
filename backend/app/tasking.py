"""Typed task lifecycle and durable checkpoint contracts for TIGER AI."""
from datetime import datetime,timezone
from enum import StrEnum
from typing import Any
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
 updated_at:datetime=Field(default_factory=lambda:datetime.now(timezone.utc))
 owner_id:UUID|None=None
 workspace_id:UUID|None=None
 resume_checkpoint_id:UUID|None=None
class CheckpointCreate(BaseModel):
 state:dict[str,Any]
class TaskCheckpoint(BaseModel):
 checkpoint_id:UUID=Field(default_factory=uuid4)
 task_id:UUID
 sequence:int=Field(ge=1)
 state:dict[str,Any]
 created_at:datetime=Field(default_factory=lambda:datetime.now(timezone.utc))
class TaskEventPage(BaseModel):
 events:list[dict[str,Any]]
 next_cursor:int|None=None
 has_more:bool
_ALLOWED={TaskStatus.QUEUED:{TaskStatus.PLANNING,TaskStatus.CANCELLED},TaskStatus.PLANNING:{TaskStatus.RUNNING,TaskStatus.WAITING_APPROVAL,TaskStatus.FAILED,TaskStatus.CANCELLED},TaskStatus.RUNNING:{TaskStatus.WAITING_APPROVAL,TaskStatus.SUCCEEDED,TaskStatus.FAILED,TaskStatus.CANCELLED},TaskStatus.WAITING_APPROVAL:{TaskStatus.RUNNING,TaskStatus.QUEUED,TaskStatus.CANCELLED},TaskStatus.FAILED:{TaskStatus.QUEUED},TaskStatus.SUCCEEDED:set(),TaskStatus.CANCELLED:set()}
def transition_task(task,next_status):
 if next_status not in _ALLOWED[task.status]:raise ValueError(f"Invalid task transition: {task.status} -> {next_status}")
 return task.model_copy(update={"status":next_status,"updated_at":datetime.now(timezone.utc)})


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    CONSUMED = "consumed"


class ApprovalRequest(BaseModel):
    approval_id: UUID = Field(default_factory=uuid4)
    task_id: UUID
    step_id: str = Field(min_length=1, max_length=100)
    tool_name: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=200)
    arguments: dict[str, Any] = Field(default_factory=dict)
    status: ApprovalStatus = ApprovalStatus.PENDING
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    decided_by: UUID | None = None


class ApprovalDecision(BaseModel):
    approved: bool
