from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.task_store import SQLiteTaskStore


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
