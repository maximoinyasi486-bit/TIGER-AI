import asyncio
from datetime import datetime, timezone
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict

from backend.app.main import app
from backend.app.planning import PlanStep, TaskPlan
from backend.app.supervisor import create_plan_task_executor
from backend.app.task_store import SQLiteTaskStore
from backend.app.tasking import TaskRecord, TaskStatus
from backend.app.tool_gateway import RiskLevel, ToolGateway, ToolSpec
from backend.app.worker import TaskWorker


class PublishArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str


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
            tool_arguments={"content": "Hello users"},
        ),),
    )
    store.save_plan(plan, owner, workspace, datetime.now(timezone.utc))
    return task, owner, workspace, step_id


def make_executor(store, gateway):
    return create_plan_task_executor(store, gateway)


@pytest.mark.asyncio
async def test_approval_pauses_worker_then_one_time_approval_resumes_execution(tmp_path):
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
    executor = make_executor(store, gateway)

    assert await TaskWorker(store, executor).run_once() is True
    waiting = store.get(task.task_id, owner, workspace)
    assert waiting.status == TaskStatus.WAITING_APPROVAL
    assert calls == []

    requests = store.list_approvals(owner, workspace)
    assert len(requests) == 1
    approval = requests[0]
    assert approval.step_id == step_id
    assert approval.arguments == {"content": "Hello users"}
    assert store._redact_approval_arguments({
        "api_key": "sensitive-value", "nested": {"password": "hidden"},
    }) == {"api_key": "[REDACTED]", "nested": {"password": "[REDACTED]"}}

    resolved = store.resolve_approval(approval.approval_id, owner, workspace, True)
    assert resolved.status.value == "approved"
    queued = store.get(task.task_id, owner, workspace)
    assert queued.status == TaskStatus.QUEUED
    assert queued.resume_checkpoint_id is not None

    assert await TaskWorker(store, executor).run_once() is True
    completed = store.get(task.task_id, owner, workspace)
    assert completed.status == TaskStatus.SUCCEEDED
    assert calls == ["Hello users"]
    history = store.list_approvals(owner, workspace, pending_only=False)
    assert history[0].status.value == "consumed"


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
    executor = make_executor(store, gateway)
    await TaskWorker(store, executor).run_once()
    approval = store.list_approvals(owner, workspace)[0]

    rejected = store.resolve_approval(approval.approval_id, owner, workspace, False)
    assert rejected.status.value == "rejected"
    assert store.get(task.task_id, owner, workspace).status == TaskStatus.CANCELLED
    assert calls == []


@pytest.mark.asyncio
async def test_approval_decision_cannot_be_replayed(tmp_path):
    store = SQLiteTaskStore(tmp_path / "approval-replay.sqlite3")
    task, owner, workspace, _ = setup_task(store)
    gateway = ToolGateway()

    async def publish(args):
        return {"published": True}

    gateway.register(
        ToolSpec(name="publish", description="Publish content", risk=RiskLevel.REVERSIBLE),
        PublishArguments,
        publish,
    )
    await TaskWorker(store, make_executor(store, gateway)).run_once()
    approval = store.list_approvals(owner, workspace)[0]
    store.resolve_approval(approval.approval_id, owner, workspace, True)
    with pytest.raises(ValueError, match="already been resolved"):
        store.resolve_approval(approval.approval_id, owner, workspace, True)



def test_approval_http_api_is_authenticated_and_workspace_scoped(tmp_path, monkeypatch):
    monkeypatch.setenv("TIGER_AI_AUTH_SECRET", "test-secret-value-with-at-least-32-bytes")
    store = SQLiteTaskStore(tmp_path / "approval-api.sqlite3")
    app.state.task_store = store
    app.dependency_overrides.clear()
    try:
        with TestClient(app) as client:
            owner_response = client.post("/auth/register", json={
                "email": "approval-api-owner@example.com",
                "password": "correct-horse-battery-staple",
            })
            other_response = client.post("/auth/register", json={
                "email": "approval-api-other@example.com",
                "password": "correct-horse-battery-staple",
            })
            assert owner_response.status_code == 201
            assert other_response.status_code == 201
            owner_headers = {"Authorization": "Bearer " + owner_response.json()["access_token"]}
            other_headers = {"Authorization": "Bearer " + other_response.json()["access_token"]}

            created = client.post("/tasks", headers=owner_headers, json={"goal": "Publish announcement"})
            assert created.status_code == 201
            record = created.json()
            task_id = UUID(record["task_id"])
            owner_id = UUID(record["owner_id"])
            workspace_id = UUID(record["workspace_id"])
            step_id = UUID("55555555-5555-4555-8555-555555555555")
            plan = TaskPlan(
                task_id=task_id,
                summary="Publish",
                steps=(PlanStep(
                    step_id=step_id,
                    title="Publish",
                    objective="Publish announcement",
                    tool_name="publish",
                    requires_approval=True,
                    tool_arguments={"content": "Approved announcement"},
                ),),
            )
            store.save_plan(plan, owner_id, workspace_id, datetime.now(timezone.utc))

            gateway = ToolGateway()
            calls = []

            async def publish(args):
                calls.append(args["content"])
                return {"published": True}

            gateway.register(
                ToolSpec(name="publish", description="Publish", risk=RiskLevel.REVERSIBLE),
                PublishArguments,
                publish,
            )
            worker = TaskWorker(store, create_plan_task_executor(store, gateway))
            assert asyncio.run(worker.run_once()) is True
            assert calls == []

            owner_queue = client.get("/approvals", headers=owner_headers)
            assert owner_queue.status_code == 200
            assert len(owner_queue.json()) == 1
            approval_id = owner_queue.json()[0]["approval_id"]
            assert client.get("/approvals", headers=other_headers).json() == []

            denied = client.post(
                f"/approvals/{approval_id}/decision",
                headers=other_headers,
                json={"approved": True},
            )
            assert denied.status_code == 404

            approved = client.post(
                f"/approvals/{approval_id}/decision",
                headers=owner_headers,
                json={"approved": True},
            )
            assert approved.status_code == 200
            assert approved.json()["status"] == "approved"
            assert client.get("/approvals", headers=owner_headers).json() == []

            history = client.get("/approvals?pending_only=false", headers=owner_headers)
            assert history.status_code == 200
            assert history.json()[0]["status"] == "approved"
    finally:
        app.dependency_overrides.clear()
        if hasattr(app.state, "task_store"):
            del app.state.task_store
