import pytest
from pydantic import ValidationError

from backend.app.tasking import (
    ExecutionBudget,
    TaskCreate,
    TaskRecord,
    TaskStatus,
    transition_task,
)


def test_task_defaults_to_queued_with_bounded_budget() -> None:
    request = TaskCreate(goal="Research and summarize a public topic")
    task = TaskRecord(goal=request.goal, budget=request.budget)

    assert task.status is TaskStatus.QUEUED
    assert task.budget.max_steps == 20
    assert task.budget.max_runtime_seconds == 300


def test_execution_budget_rejects_unbounded_values() -> None:
    with pytest.raises(ValidationError):
        ExecutionBudget(max_runtime_seconds=999_999)


def test_task_can_move_from_queued_to_planning_to_running() -> None:
    task = TaskRecord(goal="Inspect a repository")

    task = transition_task(task, TaskStatus.PLANNING)
    task = transition_task(task, TaskStatus.RUNNING)

    assert task.status is TaskStatus.RUNNING


def test_terminal_task_cannot_be_restarted() -> None:
    task = TaskRecord(goal="Do a bounded task")
    task = transition_task(task, TaskStatus.CANCELLED)

    with pytest.raises(ValueError, match="Invalid task transition"):
        transition_task(task, TaskStatus.RUNNING)


def test_waiting_for_approval_can_resume_or_cancel() -> None:
    task = TaskRecord(goal="Perform an action requiring approval")
    task = transition_task(task, TaskStatus.PLANNING)
    task = transition_task(task, TaskStatus.WAITING_APPROVAL)

    assert transition_task(task, TaskStatus.RUNNING).status is TaskStatus.RUNNING
    assert transition_task(task, TaskStatus.CANCELLED).status is TaskStatus.CANCELLED
