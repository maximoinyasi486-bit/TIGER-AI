import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from fastapi.testclient import TestClient

from backend.app.main import app, get_planning_engine
from backend.app.planning import PlanStep, PlanningEngine, TaskPlan
from backend.app.task_store import SQLiteTaskStore


def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("TIGER_AI_AUTH_SECRET", "test-secret-value-with-at-least-32-bytes")
    monkeypatch.delenv("TIGER_AI_MODEL_BASE_URL", raising=False)
    monkeypatch.delenv("TIGER_AI_MODEL_NAME", raising=False)
    app.state.task_store = SQLiteTaskStore(tmp_path / "planning-api.sqlite3")
    app.dependency_overrides.clear()
    return TestClient(app)


def register(client, email="planner@example.com"):
    response = client.post("/auth/register", json={
        "email": email, "password": "correct-horse-battery-staple",
    })
    assert response.status_code == 201
    return {"Authorization": "Bearer " + response.json()["access_token"]}


class PlanForTask:
    async def create_plan(self, task):
        return TaskPlan(
            task_id=task.task_id,
            summary="A two-step verified research plan",
            steps=(
                PlanStep(title="Find sources", objective="Find two reliable sources"),
                PlanStep(title="Compare claims", objective="Compare supported claims"),
            ),
        )


def test_plan_api_persists_plan_and_event_for_authenticated_owner(tmp_path, monkeypatch):
    client = setup(tmp_path, monkeypatch)
    try:
        with client:
            headers = register(client)
            task = client.post("/tasks", headers=headers, json={"goal": "Compare sources"}).json()
            app.dependency_overrides[get_planning_engine] = lambda: PlanningEngine(PlanForTask())

            created = client.post(f"/tasks/{task['task_id']}/plan", headers=headers)
            assert created.status_code == 200
            assert created.json()["summary"] == "A two-step verified research plan"
            assert client.get(f"/tasks/{task['task_id']}/plan", headers=headers).json() == created.json()
            assert client.get(f"/tasks/{task['task_id']}", headers=headers).json()["status"] == "queued"
            event_types = [
                item["event_type"]
                for item in client.get(f"/tasks/{task['task_id']}/events", headers=headers).json()["events"]
            ]
            assert "task.plan.created" in event_types
    finally:
        app.dependency_overrides.clear()
        if hasattr(app.state, "task_store"):
            del app.state.task_store


def test_plan_api_reports_missing_provider_without_fake_plan(tmp_path, monkeypatch):
    client = setup(tmp_path, monkeypatch)
    try:
        with client:
            headers = register(client)
            task = client.post("/tasks", headers=headers, json={"goal": "Plan with no model"}).json()
            response = client.post(f"/tasks/{task['task_id']}/plan", headers=headers)
            assert response.status_code == 503
            assert "No available model provider" in response.json()["detail"]
            assert client.get(f"/tasks/{task['task_id']}/plan", headers=headers).status_code == 404
    finally:
        app.dependency_overrides.clear()
        if hasattr(app.state, "task_store"):
            del app.state.task_store


def test_plan_api_requires_authentication(tmp_path, monkeypatch):
    client = setup(tmp_path, monkeypatch)
    try:
        with client:
            response = client.post("/tasks/11111111-1111-4111-8111-111111111111/plan")
            assert response.status_code == 401
    finally:
        if hasattr(app.state, "task_store"):
            del app.state.task_store


def test_real_http_provider_router_planner_and_workspace_persistence(tmp_path, monkeypatch):
    task_id = "11111111-1111-4111-8111-111111111111"
    response_plan = {
        "task_id": task_id,
        "summary": "Inspect then summarize the workspace request",
        "steps": [{
            "step_id": "22222222-2222-4222-8222-222222222222",
            "title": "Inspect request", "objective": "Identify the requested outcome",
            "tool_name": None, "tool_arguments": {}, "requires_approval": False,
            "depends_on": [],
        }],
    }
    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen["path"] = self.path
            seen["authorization"] = self.headers.get("Authorization")
            seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            body = json.dumps({"choices": [{"message": {"content": json.dumps(response_plan)}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("TIGER_AI_MODEL_BASE_URL", f"http://127.0.0.1:{server.server_port}/v1")
    monkeypatch.setenv("TIGER_AI_MODEL_NAME", "local-test-model")
    monkeypatch.setenv("TIGER_AI_MODEL_API_KEY", "local-test-secret")
    monkeypatch.setenv("TIGER_AI_AUTH_SECRET", "test-secret-value-with-at-least-32-bytes")
    app.state.task_store = SQLiteTaskStore(tmp_path / "http-planning.sqlite3")
    app.dependency_overrides.clear()
    try:
        with TestClient(app) as client:
            owner = register(client, "http-owner@example.com")
            intruder = register(client, "http-other@example.com")
            task = client.post("/tasks", headers=owner, json={"goal": "Plan a local task"}).json()
            response_plan["task_id"] = task["task_id"]

            planned = client.post(f"/tasks/{task['task_id']}/plan", headers=owner)
            assert planned.status_code == 200, planned.text
            assert planned.json()["summary"] == response_plan["summary"]
            assert seen["path"] == "/v1/chat/completions"
            assert seen["authorization"] == "Bearer local-test-secret"
            assert seen["body"]["model"] == "local-test-model"

            retrieved = client.get(f"/tasks/{task['task_id']}/plan", headers=owner)
            assert retrieved.status_code == 200
            assert retrieved.json() == planned.json()
            assert client.get(f"/tasks/{task['task_id']}/plan", headers=intruder).status_code == 404
            assert client.post(f"/tasks/{task['task_id']}/plan", headers=intruder).status_code == 404
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
        app.dependency_overrides.clear()
        if hasattr(app.state, "task_store"):
            del app.state.task_store


def test_planning_failure_is_persisted_and_visible_in_failures_api(tmp_path, monkeypatch):
    client = setup(tmp_path, monkeypatch)
    try:
        with client:
            headers = register(client)
            task = client.post(
                "/tasks", headers=headers, json={"goal": "Plan with no model"}
            ).json()

            response = client.post(
                f"/tasks/{task['task_id']}/plan", headers=headers
            )
            assert response.status_code == 503

            failures = client.get("/failures", headers=headers)
            assert failures.status_code == 200
            assert len(failures.json()) == 1
            assert failures.json()[0]["stage"] == "planning"
            assert failures.json()[0]["task_id"] == task["task_id"]
            assert failures.json()[0]["status"] == "open"
    finally:
        app.dependency_overrides.clear()
        if hasattr(app.state, "task_store"):
            del app.state.task_store


def test_failure_status_api_is_authenticated_and_workspace_scoped(tmp_path, monkeypatch):
    client = setup(tmp_path, monkeypatch)
    try:
        with client:
            owner_headers = register(client, "owner@example.com")
            other_headers = register(client, "other@example.com")

            store = app.state.task_store
            owner = store.get_user_by_email("owner@example.com")
            failure_id = store.record_failure(
                "planning",
                RuntimeError("Test failure"),
                owner_id=owner["user_id"],
                workspace_id=owner["workspace_id"],
            )

            path = f"/failures/{failure_id}/status"

            assert client.get("/failures").status_code == 401
            assert client.patch(
                path, headers=other_headers, json={"status": "resolved"}
            ).status_code == 404

            updated = client.patch(
                path, headers=owner_headers, json={"status": "resolved"}
            )
            assert updated.status_code == 200
            assert updated.json()["status"] == "resolved"
    finally:
        app.dependency_overrides.clear()
        if hasattr(app.state, "task_store"):
            del app.state.task_store
