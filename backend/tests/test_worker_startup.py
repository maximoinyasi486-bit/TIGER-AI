import time
from datetime import datetime, timezone
from uuid import UUID

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.planning import PlanStep, TaskPlan
from backend.app.task_store import SQLiteTaskStore
from backend.app.tasking import TaskStatus


def test_opt_in_background_worker_starts_and_stops_with_api_lifespan(tmp_path, monkeypatch):
    monkeypatch.setenv("TIGER_AI_ENABLE_WORKER", "true")
    monkeypatch.setenv("TIGER_AI_WORKER_POLL_SECONDS", "0.05")
    monkeypatch.setenv("TIGER_AI_WORKSPACE_ROOT", str(tmp_path / "workspaces"))
    app.state.task_store = SQLiteTaskStore(tmp_path / "api-worker.sqlite3")
    if hasattr(app.state, "tool_gateway"):
        del app.state.tool_gateway
    if hasattr(app.state, "worker_task"):
        del app.state.worker_task

    try:
        with TestClient(app):
            assert app.state.worker_task is not None
            assert app.state.worker_task.done() is False
            assert app.state.worker is not None
        assert app.state.worker_task.done() is True
    finally:
        for attribute in ("task_store", "tool_gateway", "worker", "worker_stop", "worker_task"):
            if hasattr(app.state, attribute):
                delattr(app.state, attribute)



def test_in_process_worker_executes_approved_workspace_file_write(tmp_path, monkeypatch):
    monkeypatch.setenv("TIGER_AI_AUTH_SECRET", "test-secret-value-with-at-least-32-bytes")
    monkeypatch.setenv("TIGER_AI_DATABASE_PATH", str(tmp_path / "end-to-end.sqlite3"))
    monkeypatch.setenv("TIGER_AI_ENABLE_WORKER", "true")
    monkeypatch.setenv("TIGER_AI_WORKER_POLL_SECONDS", "0.05")
    workspace_root = tmp_path / "workspace-data"
    monkeypatch.setenv("TIGER_AI_WORKSPACE_ROOT", str(workspace_root))
    for attribute in ("task_store", "tool_gateway", "worker", "worker_stop", "worker_task"):
        if hasattr(app.state, attribute):
            delattr(app.state, attribute)

    try:
        with TestClient(app) as client:
            registered = client.post("/auth/register", json={
                "email": "file-worker@example.com",
                "password": "correct-horse-battery-staple",
            })
            assert registered.status_code == 201
            headers = {"Authorization": "Bearer " + registered.json()["access_token"]}
            created = client.post("/tasks", headers=headers, json={"goal": "Create a project note"})
            assert created.status_code == 201
            task_data = created.json()
            task_id = UUID(task_data["task_id"])
            owner_id = UUID(task_data["owner_id"])
            workspace_id = UUID(task_data["workspace_id"])
            step_id = UUID("88888888-8888-4888-8888-888888888888")
            plan = TaskPlan(
                task_id=task_id,
                summary="Create the requested note",
                steps=(PlanStep(
                    step_id=step_id,
                    title="Write project note",
                    objective="Create notes.txt in the current workspace",
                    tool_name="workspace.file.write",
                    requires_approval=True,
                    tool_arguments={"path": "notes.txt", "content": "Created by TIGER AI"},
                ),),
            )
            app.state.task_store.save_plan(plan, owner_id, workspace_id, datetime.now(timezone.utc))

            deadline = time.monotonic() + 5
            approvals = []
            while time.monotonic() < deadline:
                response = client.get("/approvals", headers=headers)
                assert response.status_code == 200
                approvals = response.json()
                if approvals:
                    break
                time.sleep(0.05)
            assert len(approvals) == 1
            assert approvals[0]["tool_name"] == "workspace.file.write"

            decision = client.post(
                f"/approvals/{approvals[0]['approval_id']}/decision",
                headers=headers,
                json={"approved": True},
            )
            assert decision.status_code == 200

            deadline = time.monotonic() + 5
            current = None
            while time.monotonic() < deadline:
                current = client.get(f"/tasks/{task_id}", headers=headers).json()
                if current["status"] in {"succeeded", "failed"}:
                    break
                time.sleep(0.05)
            assert current["status"] == TaskStatus.SUCCEEDED.value
            written = workspace_root / str(workspace_id) / "notes.txt"
            assert written.read_text(encoding="utf-8") == "Created by TIGER AI"
            history = client.get("/approvals?pending_only=false", headers=headers).json()
            assert history[0]["status"] == "consumed"
    finally:
        for attribute in ("task_store", "tool_gateway", "worker", "worker_stop", "worker_task"):
            if hasattr(app.state, attribute):
                delattr(app.state, attribute)
