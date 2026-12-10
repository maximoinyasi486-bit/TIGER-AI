from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.task_store import SQLiteTaskStore


def make_client(tmp_path, monkeypatch):
    monkeypatch.setenv("TIGER_AI_AUTH_SECRET", "test-secret-value-with-at-least-32-bytes")
    monkeypatch.setenv("TIGER_AI_DATABASE_PATH", str(tmp_path / "accounts.sqlite3"))
    monkeypatch.setenv("TIGER_CLOUD_CONTROL_DB", str(tmp_path / "cloud-control.sqlite3"))
    app.state.task_store = SQLiteTaskStore(tmp_path / "accounts.sqlite3")
    return TestClient(app)


def register(client, email):
    response = client.post(
        "/auth/register",
        json={"email": email, "password": "correct-horse-battery-staple"},
    )
    assert response.status_code == 201
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def connect_worker(client, headers, name="GPU worker"):
    created = client.post("/cloud/gpu/workers", headers=headers, json={"name": name})
    assert created.status_code == 201
    worker = created.json()
    heartbeat = client.post(
        f"/cloud/gpu/workers/{worker['worker_id']}/heartbeat",
        headers={"Authorization": "Bearer " + worker["worker_token"]},
        json={"gpu_name": "NVIDIA test GPU", "gpu_memory_mb": 8192, "runtime": "ollama"},
    )
    assert heartbeat.status_code == 200
    return worker


def test_cloud_status_is_authenticated_and_reports_unconfigured_infrastructure(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    with client:
        assert client.get("/cloud/status").status_code == 401
        user = register(client, "cloud-status@example.com")
        response = client.get("/cloud/status", headers=user)
        assert response.status_code == 200
        data = response.json()
        assert data["control_plane"]["status"] == "online"
        assert data["compute"]["status"] == "not_connected"
        assert data["database"]["engine"] == "sqlite"
        assert data["storage"]["provider"] == "local_workspace"
        assert data["services"]["gpu_scheduler"] == "not_implemented"


def test_gpu_workers_are_workspace_scoped(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    with client:
        alice = register(client, "alice-cloud@example.com")
        bob = register(client, "bob-cloud@example.com")
        worker = connect_worker(client, alice)
        assert client.get("/cloud/gpu/workers", headers=alice).json()[0]["worker_id"] == worker["worker_id"]
        assert client.get("/cloud/gpu/workers", headers=bob).json() == []


def test_model_deployment_requires_live_worker_and_worker_can_claim_job(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    with client:
        user = register(client, "model-deploy@example.com")
        rejected = client.post(
            "/cloud/models/deployments",
            headers=user,
            json={"model_id": "qwen2.5-coder:7b", "runtime": "ollama"},
        )
        assert rejected.status_code == 409

        worker = connect_worker(client, user)
        queued = client.post(
            "/cloud/models/deployments",
            headers=user,
            json={
                "model_id": "qwen2.5-coder:7b",
                "runtime": "ollama",
                "worker_id": worker["worker_id"],
            },
        )
        assert queued.status_code == 201
        deployment_id = queued.json()["deployment_id"]
        worker_auth = {"Authorization": "Bearer " + worker["worker_token"]}
        claimed = client.get(
            f"/cloud/gpu/workers/{worker['worker_id']}/jobs/next",
            headers=worker_auth,
        )
        assert claimed.status_code == 200
        assert claimed.json()["job"]["deployment_id"] == deployment_id
        completed = client.post(
            f"/cloud/gpu/workers/{worker['worker_id']}/jobs/{deployment_id}/status",
            headers=worker_auth,
            json={"status": "running", "endpoint": "http://worker.internal:11434"},
        )
        assert completed.status_code == 200
        assert completed.json()["status"] == "running"
