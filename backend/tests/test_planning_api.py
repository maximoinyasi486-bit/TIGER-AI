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
