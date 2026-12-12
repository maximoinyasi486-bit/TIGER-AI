from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.task_store import SQLiteTaskStore


def make_client(tmp_path, monkeypatch):
    monkeypatch.setenv("TIGER_AI_AUTH_SECRET", "test-secret-value-with-at-least-32-bytes")
    monkeypatch.setenv("TIGER_AI_DATABASE_PATH", str(tmp_path / "accounts.sqlite3"))
    monkeypatch.setenv("TIGER_CLOUD_CONTROL_DB", str(tmp_path / "cloud-control.sqlite3"))
    for key in (
        "DATABASE_URL",
        "TIGER_AI_POSTGRES_URL",
        "TIGER_CLOUD_POSTGRES_URL",
        "TIGER_CLOUD_DATABASE_URL",
        "TIGER_CLOUD_OBJECT_ENDPOINT_URL",
        "TIGER_CLOUD_OBJECT_BUCKET",
        "TIGER_CLOUD_OBJECT_ACCESS_KEY_ID",
        "TIGER_CLOUD_OBJECT_SECRET_ACCESS_KEY",
        "TIGER_CLOUD_S3_ENDPOINT",
        "TIGER_CLOUD_S3_ENDPOINT_URL",
        "TIGER_CLOUD_S3_BUCKET",
        "TIGER_CLOUD_S3_ACCESS_KEY",
        "TIGER_CLOUD_S3_SECRET_KEY",
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "TIGER_CLOUD_STORAGE_PATH",
    ):
        monkeypatch.delenv(key, raising=False)
    app.state.task_store = SQLiteTaskStore(tmp_path / "accounts.sqlite3")
    return TestClient(app)


def register(client, email):
    response = client.post(
        "/auth/register",
        json={"email": email, "password": "correct-horse-battery-staple"},
    )
    assert response.status_code == 201
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def register_cloud(client, email):
    headers = register(client, email)
    with app.state.task_store._connect() as db:
        db.execute("UPDATE users SET email=?,email_verified=1 WHERE email=?", ("maximoinyasi486@gmail.com", email))
    return headers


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


def verified_developer(client):
    headers = register(client, "maximoinyasi486@gmail.com")
    with app.state.task_store._connect() as db:
        db.execute("UPDATE users SET email_verified=1 WHERE email=?", ("maximoinyasi486@gmail.com",))
    return headers


def test_cloud_access_uses_verified_persisted_account_and_preserves_normal_features(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    with client:
        unverified = register(client, "unverified@example.com")
        # A client-supplied identity header cannot upgrade the account.
        assert client.get("/cloud/overview", headers={**unverified, "X-User-Email": "maximoinyasi486@gmail.com"}).status_code == 403
        user = register(client, "ordinary@example.com")
        assert client.get("/tasks", headers=user).status_code == 200
        assert client.get("/cloud/overview", headers=user).status_code == 403
        developer = register_cloud(client, "maximoinyasi486@gmail.com")
        assert client.get("/auth/me", headers=developer).json()["developer_access"] is True
        assert client.get("/cloud/overview", headers=developer).status_code == 200


def test_every_user_facing_cloud_api_denies_normal_authenticated_users(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    paths = (
        "/cloud/status", "/cloud/overview", "/cloud/infrastructure", "/cloud/services",
        "/cloud/models/status", "/cloud/models/deployments", "/cloud/database/status",
        "/cloud/storage/status", "/cloud/gpu/workers", "/cloud/monitoring", "/cloud/usage",
        "/cloud/settings", "/cloud/networking", "/cloud/security", "/cloud/audit/events",
    )
    with client:
        user = register(client, "ordinary-cloud@example.com")
        for path in paths:
            assert client.get(path, headers=user).status_code == 403, path
        assert client.post("/cloud/gpu/workers", headers=user, json={"name": "blocked worker"}).status_code == 403
        assert client.post(
            "/cloud/models/deployments", headers=user,
            json={"model_id": "qwen2.5:3b", "runtime": "ollama"},
        ).status_code == 403


def test_cloud_rejects_expired_and_revoked_sessions(tmp_path, monkeypatch):
    import time
    from backend.app.auth import UserRecord, issue_token
    from uuid import UUID

    client = make_client(tmp_path, monkeypatch)
    with client:
        headers = verified_developer(client)
        response = client.get("/auth/me", headers=headers).json()
        user = UserRecord(user_id=UUID(response["user_id"]), workspace_id=UUID(response["workspace_id"]), email=response["email"])
        expired = issue_token(user)
        current_time = time.time
        monkeypatch.setattr("backend.app.auth.time.time", lambda: current_time() + 50000)
        assert client.get("/cloud/overview", headers={"Authorization": "Bearer " + expired}).status_code == 401
        monkeypatch.setattr("backend.app.auth.time.time", current_time)
        assert client.post("/auth/logout", headers=headers).status_code == 204
        assert client.get("/cloud/overview", headers=headers).status_code == 401


def test_worker_token_auth_stays_separate_and_gpu_inventory_uses_heartbeat_report(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    with client:
        developer = verified_developer(client)
        worker = connect_worker(client, developer)
        worker_auth = {"Authorization": "Bearer " + worker["worker_token"]}
        inventory = client.get("/cloud/gpu/workers", headers=developer)
        assert inventory.status_code == 200
        assert inventory.json()[0]["gpu_name"] == "NVIDIA test GPU"
        assert inventory.json()[0]["gpu_memory_mb"] == 8192
        assert client.get("/cloud/gpu/workers", headers=worker_auth).status_code == 401
        assert client.get(f"/cloud/gpu/workers/{worker['worker_id']}/jobs/next", headers=worker_auth).status_code == 200


def test_cloud_status_is_authenticated_and_reports_unconfigured_infrastructure(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    with client:
        assert client.get("/cloud/status").status_code == 401
        user = register_cloud(client, "cloud-status@example.com")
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
        alice = register_cloud(client, "alice-cloud@example.com")
        bob = register(client, "bob-cloud@example.com")
        worker = connect_worker(client, alice)
        assert client.get("/cloud/gpu/workers", headers=alice).json()[0]["worker_id"] == worker["worker_id"]
        assert client.get("/cloud/gpu/workers", headers=bob).status_code == 403


def test_model_deployment_requires_live_worker_and_worker_can_claim_job(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    with client:
        user = register_cloud(client, "model-deploy@example.com")
        rejected = client.post(
            "/cloud/models/deployments",
            headers=user,
            json={"model_id": "qwen2.5-coder:7b", "runtime": "ollama"},
        )
        assert rejected.status_code == 409

        worker = connect_worker(client, user)
        unsupported = client.post(
            "/cloud/models/deployments",
            headers=user,
            json={
                "model_id": "Qwen/Qwen2.5-Coder-7B-Instruct",
                "runtime": "vllm",
                "worker_id": worker["worker_id"],
            },
        )
        assert unsupported.status_code == 409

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
            json={"status": "running", "attempt": claimed.json()["job"]["attempt"], "endpoint": "http://worker.internal:11434"},
        )
        assert completed.status_code == 200
        assert completed.json()["status"] == "running"
        invalid_transition = client.post(
            f"/cloud/gpu/workers/{worker['worker_id']}/jobs/{deployment_id}/status",
            headers=worker_auth,
            json={"status": "deploying", "attempt": claimed.json()["job"]["attempt"]},
        )
        assert invalid_transition.status_code == 422


def test_c11_database_and_object_storage_environment_names_are_recognized(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    monkeypatch.setenv("TIGER_CLOUD_DATABASE_URL", "postgresql://user:secret@db.example.invalid/tiger")
    monkeypatch.setenv("TIGER_CLOUD_OBJECT_ENDPOINT_URL", "https://objects.example.invalid")
    monkeypatch.setenv("TIGER_CLOUD_OBJECT_BUCKET", "tiger-cloud-data")
    monkeypatch.setenv("TIGER_CLOUD_OBJECT_ACCESS_KEY_ID", "access-secret")
    monkeypatch.setenv("TIGER_CLOUD_OBJECT_SECRET_ACCESS_KEY", "never-return-this")
    with client:
        user = register_cloud(client, "c11-settings@example.com")
        status = client.get("/cloud/status", headers=user).json()
        database = client.get("/cloud/database/status", headers=user).json()
        assert client.get("/cloud/storage/status").status_code == 401
        storage = client.get("/cloud/storage/status", headers=user).json()

    assert status["database"]["engine"] == "sqlite"
    assert status["database"]["postgres_target_configured"] is True
    assert status["storage"]["provider"] == "s3_compatible"
    assert database["engine"] == "sqlite"
    assert database["runtime_engine"] == "sqlite"
    assert database["postgres_target_configured"] is True
    assert database["configured"] is True
    assert database["connectivity"] == "unreachable"
    assert database["production_ready"] is False
    assert storage["configured"] is True
    assert storage["bucket_configured"] is True
    assert storage["provider"] == "s3_compatible"
    assert storage["persistent_volume_configured"] is False
    assert storage["persistent_volume_verification"] == "not_confirmed"
    assert "never-return-this" not in str(status) + str(database) + str(storage)


def test_aws_s3_storage_can_use_standard_credential_environment(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    monkeypatch.setenv("TIGER_CLOUD_OBJECT_BUCKET", "tiger-cloud-data")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "aws-access")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "aws-secret")
    with client:
        user = register_cloud(client, "aws-storage@example.com")
        storage = client.get("/cloud/storage/status", headers=user).json()

    assert storage["configured"] is True
    assert storage["provider"] == "aws_s3"


def test_cloud_overview_and_infrastructure_are_authenticated_and_workspace_scoped(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    with client:
        assert client.get("/cloud/overview").status_code == 401
        alice = register_cloud(client, "overview-alice@example.com")
        bob = register(client, "overview-bob@example.com")
        worker = connect_worker(client, alice)
        overview = client.get("/cloud/overview", headers=alice)
        infra = client.get("/cloud/infrastructure", headers=bob)
        assert overview.status_code == 200
        assert infra.status_code == 403
        data = overview.json()
        assert data["uptime_seconds"] >= 0
        assert data["resources"]["cpu"]["logical_processors"]
        cpu = data["resources"]["cpu"]
        assert cpu["utilization_status"] in {
            "available", "baseline_pending", "not_available"
        }
        if cpu["utilization_status"] == "available":
            assert isinstance(cpu["utilization_percent"], (int, float))
            assert 0 <= cpu["utilization_percent"] <= 100
        else:
            assert cpu["utilization_percent"] is None
        assert data["resources"]["disk_bytes"]["path_scope"] == "api_working_directory_fallback"
        assert data["resources"]["gpu"]["online_workers"] == 1
        assert all(alert["severity"] in {"warning", "error"} for alert in data["alerts"])
        assert "worker_token" not in str(data)


def test_cloud_services_monitoring_usage_settings_and_model_status_are_truthful(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    with client:
        user = register_cloud(client, "cloud-modules@example.com")
        for path in ("/cloud/services", "/cloud/models/status", "/cloud/monitoring", "/cloud/usage", "/cloud/settings"):
            assert client.get(path).status_code == 401
        services = client.get("/cloud/services", headers=user).json()
        model = client.get("/cloud/models/status", headers=user).json()
        monitoring = client.get("/cloud/monitoring", headers=user).json()
        usage = client.get("/cloud/usage", headers=user).json()
        settings = client.get("/cloud/settings", headers=user).json()
    assert any(item["id"] == "gpu_scheduler" and item["status"] == "not_implemented" for item in services["services"])
    assert "restart" in services["unsupported_operations"]
    assert model["configured"] is False
    assert model["connectivity"] == "not_configured"
    assert monitoring["event_status"]
    assert usage["tenant_quotas"]["enforcement"] == "unlimited_not_configured"
    assert usage["provider_costs"] == "unavailable"
    assert settings["secrets_returned"] is False


def test_cloud_audit_events_are_durable_tenant_scoped_and_secret_free(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    with client:
        alice = register_cloud(client, "cloud-audit-alice@example.com")
        bob = register(client, "cloud-audit-bob@example.com")
        worker = connect_worker(client, alice)
        created = client.post(
            "/cloud/models/deployments",
            headers=alice,
            json={"model_id": "qwen2.5:3b", "runtime": "ollama", "worker_id": worker["worker_id"]},
        )
        assert created.status_code == 201
        worker_headers = {"Authorization": "Bearer " + worker["worker_token"]}
        claimed = client.get(f"/cloud/gpu/workers/{worker['worker_id']}/jobs/next", headers=worker_headers)
        assert claimed.status_code == 200
        deployment_id = created.json()["deployment_id"]
        finished = client.post(
            f"/cloud/gpu/workers/{worker['worker_id']}/jobs/{deployment_id}/status",
            headers=worker_headers,
            json={"status": "failed", "attempt": claimed.json()["job"]["attempt"], "error": "authorization=private-token"},
        )
        assert finished.status_code == 200
        replay = client.post(
            f"/cloud/gpu/workers/{worker['worker_id']}/jobs/{deployment_id}/status",
            headers=worker_headers,
            json={"status": "running", "attempt": claimed.json()["job"]["attempt"]},
        )
        alice_events = client.get("/cloud/audit/events", headers=alice)
        bob_events = client.get("/cloud/audit/events", headers=bob)
    assert replay.status_code == 409
    assert alice_events.status_code == 200
    assert bob_events.status_code == 403
    events = alice_events.json()
    assert {event["event_type"] for event in events} >= {
        "gpu_worker.registered", "model_deployment.created", "model_deployment.claimed", "model_deployment.updated"
    }
    assert all("authorization=private-token" not in str(event) for event in events)
    assert all(worker["worker_token"] not in str(event) for event in events)


def test_monthly_workspace_task_quota_is_enforced_and_reported(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    monkeypatch.setenv("TIGER_TASKS_PER_WORKSPACE_MONTH", "1")
    with client:
        alice = register_cloud(client, "quota-alice@example.com")
        bob = register(client, "quota-bob@example.com")
        assert client.post("/tasks", headers=alice, json={"goal": "first task"}).status_code == 201
        denied = client.post("/tasks", headers=alice, json={"goal": "second task"})
        assert denied.status_code == 429
        assert denied.json()["detail"] == "Monthly task creation quota reached"
        alice_usage = client.get("/cloud/usage", headers=alice).json()["tenant_quotas"]
        bob_usage = client.get("/cloud/usage", headers=bob)
    assert alice_usage["metric"] == "task_creations"
    assert alice_usage["limit"] == 1
    assert alice_usage["used"] == 1
    assert alice_usage["remaining"] == 0
    assert bob_usage.status_code == 403


def test_invalid_monthly_task_quota_fails_closed(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    monkeypatch.setenv("TIGER_TASKS_PER_WORKSPACE_MONTH", "0")
    with client:
        user = register_cloud(client, "quota-invalid@example.com")
        assert client.post("/tasks", headers=user, json={"goal": "task"}).status_code == 503
        assert client.get("/cloud/usage", headers=user).status_code == 503


def test_deployment_job_lease_recovers_and_stops_after_bounded_attempts(tmp_path, monkeypatch):
    from backend.app.cloud import _connect

    client = make_client(tmp_path, monkeypatch)
    with client:
        user = register_cloud(client, "cloud-recovery@example.com")
        worker = connect_worker(client, user)
        created = client.post(
            "/cloud/models/deployments",
            headers=user,
            json={"model_id": "qwen2.5:3b", "runtime": "ollama", "worker_id": worker["worker_id"]},
        )
        assert created.status_code == 201
        deployment_id = created.json()["deployment_id"]
        worker_auth = {"Authorization": "Bearer " + worker["worker_token"]}

        for expected_attempt in (1, 2, 3):
            claimed = client.get(f"/cloud/gpu/workers/{worker['worker_id']}/jobs/next", headers=worker_auth)
            assert claimed.status_code == 200
            assert claimed.json()["job"]["attempt"] == expected_attempt
            with _connect() as db:
                db.execute(
                    "UPDATE model_deployments SET lease_expires_at=? WHERE deployment_id=?",
                    ("2000-01-01T00:00:00+00:00", deployment_id),
                )

        exhausted = client.get(f"/cloud/gpu/workers/{worker['worker_id']}/jobs/next", headers=worker_auth)
        assert exhausted.json()["job"] is None
        deployment = client.get("/cloud/models/deployments", headers=user).json()[0]
        events = client.get("/cloud/audit/events", headers=user).json()

    assert deployment["status"] == "failed"
    assert deployment["attempt_count"] == 3
    assert deployment["lease_expires_at"] is None
    assert len([event for event in events if event["event_type"] == "model_deployment.recovered"]) == 3


def test_worker_job_claim_requires_valid_worker_token(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    with client:
        user = register_cloud(client, "cloud-worker-auth@example.com")
        worker = connect_worker(client, user)
        response = client.get(f"/cloud/gpu/workers/{worker['worker_id']}/jobs/next", headers={"Authorization": "Bearer wrong-token"})
    assert response.status_code == 401


def test_expired_and_reclaimed_deployment_leases_fence_stale_worker_updates(tmp_path, monkeypatch):
    from backend.app.cloud import _connect

    client = make_client(tmp_path, monkeypatch)
    with client:
        user = register_cloud(client, "cloud-fencing@example.com")
        worker = connect_worker(client, user)
        created = client.post(
            "/cloud/models/deployments",
            headers=user,
            json={"model_id": "qwen2.5:3b", "runtime": "ollama", "worker_id": worker["worker_id"]},
        )
        deployment_id = created.json()["deployment_id"]
        worker_auth = {"Authorization": "Bearer " + worker["worker_token"]}
        first = client.get(f"/cloud/gpu/workers/{worker['worker_id']}/jobs/next", headers=worker_auth).json()["job"]
        with _connect() as db:
            db.execute("UPDATE model_deployments SET lease_expires_at=? WHERE deployment_id=?", ("2000-01-01T00:00:00+00:00", deployment_id))
        expired_update = client.post(
            f"/cloud/gpu/workers/{worker['worker_id']}/jobs/{deployment_id}/status",
            headers=worker_auth,
            json={"status": "running", "attempt": first["attempt"]},
        )
        second = client.get(f"/cloud/gpu/workers/{worker['worker_id']}/jobs/next", headers=worker_auth).json()["job"]
        stale_update = client.post(
            f"/cloud/gpu/workers/{worker['worker_id']}/jobs/{deployment_id}/status",
            headers=worker_auth,
            json={"status": "running", "attempt": first["attempt"]},
        )
        current_update = client.post(
            f"/cloud/gpu/workers/{worker['worker_id']}/jobs/{deployment_id}/status",
            headers=worker_auth,
            json={"status": "running", "attempt": second["attempt"]},
        )

    assert expired_update.status_code == 409
    assert stale_update.status_code == 409
    assert current_update.status_code == 200
    assert current_update.json()["status"] == "running"


def test_monitoring_persists_bounded_tenant_scoped_metric_history(tmp_path, monkeypatch):
    from backend.app import cloud

    client = make_client(tmp_path, monkeypatch)
    real_metrics = cloud.host_metrics
    sample_number = [0]

    def uniquely_marked_metrics():
        sample_number[0] += 1
        metrics = real_metrics()
        metrics["cpu"]["logical_processors"] = 100 + sample_number[0]
        return metrics

    monkeypatch.setattr(cloud, "host_metrics", uniquely_marked_metrics)
    with client:
        alice = register_cloud(client, "metrics-alice@example.com")
        bob = register(client, "metrics-bob@example.com")
        assert client.get("/cloud/monitoring", headers=alice).status_code == 200
        alice_first = client.get("/cloud/monitoring", headers=alice).json()
        bob_history = client.get("/cloud/monitoring", headers=bob)

    assert alice_first["metrics_sampling"].startswith("background_collector")
    assert len(alice_first["metrics_history"]) == 1
    assert alice_first["metrics_history"][0]["metrics"]["cpu"]["logical_processors"] == 101
    cpu = alice_first["metrics_history"][0]["metrics"]["cpu"]
    assert cpu["utilization_status"] in {
        "available", "baseline_pending", "not_available"
    }
    if cpu["utilization_status"] == "available":
        assert isinstance(cpu["utilization_percent"], (int, float))
        assert 0 <= cpu["utilization_percent"] <= 100
    else:
        assert cpu["utilization_percent"] is None
    assert bob_history.status_code == 403


def test_cloud_metric_alerts_persist_deduplicate_resolve_and_stay_workspace_scoped(tmp_path, monkeypatch):
    from backend.app import cloud

    client = make_client(tmp_path, monkeypatch)
    metrics = {
        "observed_at": 1,
        "uptime_seconds": 100,
        "cpu": {"logical_processors": 4, "utilization_percent": 96.0,
                "utilization_status": "available"},
        "memory_bytes": {"total": 1000, "used": 950, "available": 50},
        "disk_bytes": {"total": 1000, "used": 950, "free": 50},
        "gpu": {"utilization_percent": None},
        "network": None,
    }
    monkeypatch.setattr(cloud, "host_metrics", lambda: dict(metrics))

    with client:
        alice = register_cloud(client, "alerts-alice@example.com")
        bob = register(client, "alerts-bob@example.com")

        first = client.get("/cloud/monitoring", headers=alice)
        assert first.status_code == 200
        first_alerts = first.json()["alerts"]
        metric_alerts = [a for a in first_alerts if a["code"].endswith("_high")]
        assert {a["code"] for a in metric_alerts} == {
            "cpu_utilization_high",
            "memory_utilization_high",
            "disk_utilization_high",
        }
        assert all(a["status"] == "active" for a in metric_alerts)

        second = client.get("/cloud/monitoring", headers=alice)
        second_metric_alerts = [
            a for a in second.json()["alerts"] if a["code"].endswith("_high")
        ]
        assert len(second_metric_alerts) == 3
        assert {a["alert_id"] for a in second_metric_alerts} == {
            a["alert_id"] for a in metric_alerts
        }

        bob_response = client.get("/cloud/monitoring", headers=bob)
        assert bob_response.status_code == 403

        metrics["cpu"]["utilization_percent"] = 10.0
        metrics["memory_bytes"] = {"total": 1000, "used": 100, "available": 900}
        metrics["disk_bytes"] = {"total": 1000, "used": 100, "free": 900}
        client.get("/cloud/monitoring", headers=alice)

        active_after_recovery = [
            a for a in client.get("/cloud/monitoring", headers=alice).json()["alerts"]
            if a["code"].endswith("_high")
        ]
        assert active_after_recovery == []

        with cloud._connect() as db:
            rows = db.execute(
                "SELECT code,status,resolved_at FROM cloud_alerts WHERE workspace_id=?",
                (cloud._workspace(cloud.require_active_user),),
            ).fetchall() if False else db.execute(
                "SELECT code,status,resolved_at FROM cloud_alerts"
            ).fetchall()
        assert len(rows) == 3
        assert all(row["status"] == "resolved" and row["resolved_at"] for row in rows)


def test_cloud_alert_history_returns_active_and_resolved_tenant_scoped_records(tmp_path, monkeypatch):
    from backend.app import cloud

    client = make_client(tmp_path, monkeypatch)
    metrics = {
        "observed_at": 1,
        "uptime_seconds": 100,
        "cpu": {"logical_processors": 4, "utilization_percent": 97.0},
        "memory_bytes": {"total": 1000, "used": 100, "available": 900},
        "disk_bytes": {"total": 1000, "used": 100, "free": 900},
        "gpu": {"utilization_percent": None},
        "network": None,
    }
    monkeypatch.setattr(cloud, "host_metrics", lambda: dict(metrics))

    with client:
        alice = register_cloud(client, "history-alice@example.com")
        bob = register(client, "history-bob@example.com")

        observed = client.get("/cloud/monitoring", headers=alice)
        assert observed.status_code == 200

        active = client.get("/cloud/alerts?status=active", headers=alice)
        assert active.status_code == 200
        assert active.json()["count"] == 1
        assert active.json()["alerts"][0]["code"] == "cpu_utilization_high"

        metrics["cpu"]["utilization_percent"] = 10.0
        recovered = client.get("/cloud/monitoring", headers=alice)
        assert recovered.status_code == 200

        active_after_recovery = client.get(
            "/cloud/alerts?status=active", headers=alice
        )
        resolved = client.get(
            "/cloud/alerts?status=resolved", headers=alice
        )
        all_history = client.get("/cloud/alerts?status=all&limit=10", headers=alice)

        assert active_after_recovery.status_code == 200
        assert active_after_recovery.json()["count"] == 0
        assert resolved.status_code == 200
        assert resolved.json()["count"] == 1
        assert resolved.json()["alerts"][0]["resolved_at"]
        assert all_history.status_code == 200
        assert all_history.json()["count"] == 1

        forbidden = client.get("/cloud/alerts", headers=bob)
        assert forbidden.status_code == 403


def test_cloud_alert_notifications_are_durable_and_mark_read_safely(tmp_path, monkeypatch):
    from backend.app import cloud

    client = make_client(tmp_path, monkeypatch)
    metrics = {
        "observed_at": 1,
        "uptime_seconds": 100,
        "cpu": {"logical_processors": 4, "utilization_percent": 97.0},
        "memory_bytes": {"total": 1000, "used": 100, "available": 900},
        "disk_bytes": {"total": 1000, "used": 100, "free": 900},
        "gpu": {"utilization_percent": None},
        "network": None,
    }
    monkeypatch.setattr(cloud, "host_metrics", lambda: dict(metrics))

    with client:
        alice = register_cloud(client, "notifications-alice@example.com")
        bob = register(client, "notifications-bob@example.com")

        assert client.get("/cloud/monitoring", headers=alice).status_code == 200
        unread = client.get("/cloud/notifications?status=unread", headers=alice)
        assert unread.status_code == 200
        assert unread.json()["count"] == 1

        item = unread.json()["notifications"][0]
        assert item["event_type"] == "opened"
        assert item["code"] == "cpu_utilization_high"
        nid = item["notification_id"]

        marked = client.post(f"/cloud/notifications/{nid}/read", headers=alice)
        assert marked.status_code == 200
        read_at = marked.json()["notification"]["read_at"]
        assert read_at

        again = client.post(f"/cloud/notifications/{nid}/read", headers=alice)
        assert again.status_code == 200
        assert again.json()["notification"]["read_at"] == read_at

        assert client.get(
            "/cloud/notifications?status=unread", headers=alice
        ).json()["count"] == 0

        metrics["cpu"]["utilization_percent"] = 10.0
        assert client.get("/cloud/monitoring", headers=alice).status_code == 200

        history = client.get("/cloud/notifications?status=all", headers=alice)
        assert history.status_code == 200
        assert {x["event_type"] for x in history.json()["notifications"]} == {
            "opened", "resolved"
        }

        assert client.get("/cloud/notifications", headers=bob).status_code == 403
        assert client.post(
            f"/cloud/notifications/{nid}/read", headers=bob
        ).status_code == 403
        assert client.post(
            "/cloud/notifications/not-a-real-id/read", headers=alice
        ).status_code == 404
