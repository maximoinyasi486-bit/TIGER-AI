"""Typed task lifecycle contracts for the TIGER AI supervisor.

This module defines the safe, provider-independent task state model. It does
not execute tools or persist user tasks; those capabilities require separate
policy, storage, and sandbox implementations.
"""
from datetime import datetime, timezone
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field


class TaskStatus(StrEnum):
    QUEUED = "queued"
    PLANNING = "planning"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ExecutionBudget(BaseModel):
    """Hard upper bounds for one task; values are never unlimited."""

    model_config = ConfigDict(frozen=True)

    max_steps: int = Field(default=20, ge=1, le=200)
    max_tool_calls: int = Field(default=30, ge=0, le=300)
    max_runtime_seconds: int = Field(default=300, ge=1, le=3600)
    max_retries: int = Field(default=2, ge=0, le=5)


class TaskCreate(BaseModel):
    goal: str = Field(min_length=1, max_length=10_000)
    budget: ExecutionBudget = Field(default_factory=ExecutionBudget)


class TaskRecord(BaseModel):
    task_id: UUID = Field(default_factory=uuid4)
    goal: str = Field(min_length=1, max_length=10_000)
    status: TaskStatus = TaskStatus.QUEUED
    budget: ExecutionBudget = Field(default_factory=ExecutionBudget)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


_ALLOWED_TRANSITIONS: dict[TaskStatus, frozenset[TaskStatus]] = {
    TaskStatus.QUEUED: frozenset({TaskStatus.PLANNING, TaskStatus.CANCELLED}),
    TaskStatus.PLANNING: frozenset({TaskStatus.RUNNING, TaskStatus.WAITING_APPROVAL, TaskStatus.FAILED, TaskStatus.CANCELLED}),
    TaskStatus.RUNNING: frozenset({TaskStatus.WAITING_APPROVAL, TaskStatus.SUCCEEDED, TaskStatus.FAILED, TaskStatus.CANCELLED}),
    TaskStatus.WAITING_APPROVAL: frozenset({TaskStatus.RUNNING, TaskStatus.CANCELLED}),
    TaskStatus.SUCCEEDED: frozenset(),
    TaskStatus.FAILED: frozenset(),
    TaskStatus.CANCELLED: frozenset(),
}


def transition_task(task: TaskRecord, next_status: TaskStatus) -> TaskRecord:
    """Return a new task record if the requested state transition is legal."""
    if next_status not in _ALLOWED_TRANSITIONS[task.status]:
        raise ValueError(f"Invalid task transition: {task.status} -> {next_status}")
    return task.model_copy(update={"status": next_status})
