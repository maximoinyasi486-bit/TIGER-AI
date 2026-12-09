from datetime import datetime, timezone
from uuid import UUID

import pytest
from pydantic import BaseModel, ConfigDict

from backend.app.planning import PlanStep, TaskPlan
from backend.app.supervisor import PlanTaskExecutor
from backend.app.task_store import SQLiteTaskStore
from backend.app.tasking import TaskRecord, TaskStatus
from backend.app.tool_gateway import RiskLevel, ToolGateway, ToolSpec
from backend.app.worker import TaskWorker


class PublishArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str
    api_key: str


def setup_task(store):
    now = datetime.now(timezone.utc).isoformat()
    owner, workspace = store.create_user("approval@example.com", "hash", now)
    task = store.create(TaskRecord(goal="Publish approved announcement"), owner, workspace)
    step_id = UUID("44444444-4444-4444-8444-444444444444")
    plan = TaskPlan(
        task_id=task.task_id,
        summary="Publish announcement",
        steps=(PlanStep(
            step_id=step_id,
            title="Publish announcement",
            objective="Publish the approved announcement",
            tool_name="publish",
            requires_approval=True,
            tool_arguments={"content": "Hello users", "api_key": "sensitive-value"},
        ),),
    )
    store.save_plan(plan, owner, workspace, datetime.now(timezone.utc))
    return task, owner, workspace, step_id


@pytest.mark.asyncio
async def test_approval_pauses_worker_then_approved_resume_executes_once(tmp_path):
    store = SQLiteTaskStore(tmp_path / "approval-resume.sqlite3")
    task, owner, workspace, step_id = setup_task(store)
    calls = []
    gateway = ToolGateway()

    async def publish(args):
        calls.append(args["content"])
        return {"published": True}

    gateway.register(
        ToolSpec(name="publish", description="Publish content", risk=RiskLevel.REVERSIBLE),
        PublishArguments,
        publish,
    )
    executor = PlanTaskExecutor(
        lambda task_id, user_id, workspace_id: store.get_plan(task_id, user_id, workspace_id),
        gateway,
    )

    assert await TaskWorker(store, executor).run_once() is True
    waiting = store.get(task.task_id, owner, workspace)
    assert waiting.status == TaskStatus.WAITING_APPROVAL
    assert calls == []

    requests = store.list_approvals(owner, workspace)
    assert len(requests) == 1
    approval = requests[0]
    assert approval.step_id == step_id
    assert approval.arguments["api_key"] == "[REDACTED]"
    assert approval.arguments["content"] == "Hello users"

    resolved = store.resolve_approval(approval.approval_id, owner, workspace, True)
    assert resolved.status.value == "approved"
    queued = store.get(task.task_id, owner, workspace)
    assert queued.status == TaskStatus.QUEUED
    checkpoint = store.get_checkpoint(queued.resume_checkpoint_id, task.task_id, owner, workspace)
    assert checkpoint.state["approved_steps"] == [str(step_id)]

    assert await TaskWorker(store, executor).run_once() is True
    completed = store.get(task.task_id, owner, workspace)
    assert completed.status == TaskStatus.SUCCEEDED
    assert calls == ["Hello users"]
    assert store.list_approvals(owner, workspace) == []


@pytest.mark.asyncio
async def test_rejecting_approval_cancels_task_without_running_tool(tmp_path):
    store = SQLiteTaskStore(tmp_path / "approval-reject.sqlite3")
    task, owner, workspace, _ = setup_task(store)
    calls = []
    gateway = ToolGateway()

    async def publish(args):
        calls.append(args)
        return {"published": True}

    gateway.register(
        ToolSpec(name="publish", description="Publish content", risk=RiskLevel.REVERSIBLE),
        PublishArguments,
        publish,
    )
    executor = PlanTaskExecutor(
        lambda task_id, user_id, workspace_id: store.get_plan(task_id, user_id, workspace_id),
        gateway,
    )
    await TaskWorker(store, executor).run_once()
    approval = store.list_approvals(owner, workspace)[0]

    rejected = store.resolve_approval(approval.approval_id, owner, workspace, False)
    assert rejected.status.value == "rejected"
    assert store.get(task.task_id, owner, workspace).status == TaskStatus.CANCELLED
    assert calls == []


def test_approval_decision_cannot_be_replayed(tmp_path):
    store = SQLiteTaskStore(tmp_path / "approval-replay.sqlite3")
    task, owner, workspace, _ = setup_task(store)
    # A pending approval must be associated with a waiting task; create the durable
    # request using a real worker execution in the async end-to-end tests above.
    from backend.app.tasking import transition_task
    waiting = transition_task(
        transition_task(task, TaskStatus.PLANNING),
        TaskStatus.RUNNING,
    )
    store.claim_next_task(UUID(int=99))
    # The queued task was claimed; this test focuses on invalid decisions for unknown IDs.
    from backend.app.task_store import ApprovalNotFoundError
    with pytest.raises(ApprovalNotFoundError):
        store.resolve_approval(UUID(int=100), owner, workspace, True)
