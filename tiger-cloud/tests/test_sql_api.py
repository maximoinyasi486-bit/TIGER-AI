import pytest

import tiger_cloud.app as app_module
from fastapi.testclient import TestClient

from tiger_cloud.domain import NodeRecord, ObjectRecord, ServiceRecord
from tiger_cloud.sql_repository import SqlAlchemyRepository


def test_api_uses_configured_durable_repository(monkeypatch, tmp_path):
    repository = SqlAlchemyRepository(f"sqlite:///{tmp_path / 'api.db'}", create_schema=True)
    monkeypatch.setattr(app_module, "repository", repository)
    monkeypatch.setenv("TIGER_CLOUD_API_TOKEN", "api-test-token")
    client = TestClient(app_module.app)
    headers = {"Authorization": "Bearer api-test-token"}
    try:
        created = client.post("/api/v1/services", json={"service_id": "worker", "name": "Worker"}, headers=headers)
        assert created.status_code == 201
        listed = client.get("/api/v1/services", headers=headers)
        assert listed.status_code == 200
        assert listed.json()[0]["service_id"] == "worker"
        heartbeat = client.post("/api/v1/services/worker/heartbeat", headers=headers)
        assert heartbeat.status_code == 200
        assert heartbeat.json()["last_heartbeat"] is not None
        updated = client.put("/api/v1/services/worker", json={"name": "Worker v2", "labels": {"tier": "backend"}}, headers=headers)
        assert updated.status_code == 200
        assert updated.json()["name"] == "Worker v2"
        retired = client.delete("/api/v1/services/worker", headers=headers)
        assert retired.status_code == 200
        assert retired.json()["status"] == "retired"
        audit = client.get("/api/v1/audit-events", headers=headers)
        assert audit.status_code == 200
        assert [event["event_type"] for event in audit.json()] == ["service.retired", "service.updated", "service.heartbeat", "service.registered"]
    finally:
        repository.close()


def test_readiness_checks_configured_sql_repository(monkeypatch, tmp_path):
    repository = SqlAlchemyRepository(f"sqlite:///{tmp_path / 'ready.db'}", create_schema=True)
    monkeypatch.setattr(app_module, "repository", repository)
    monkeypatch.setenv("TIGER_CLOUD_API_TOKEN", "ready-token")
    try:
        response = TestClient(app_module.app).get("/ready")
        assert response.status_code == 200
        assert response.json()["status"] == "ready"
    finally:
        repository.close()


def test_sql_repository_enforces_tenant_scoping(monkeypatch, tmp_path):
    import json
    repository = SqlAlchemyRepository(f"sqlite:///{tmp_path / 'tenant.db'}", create_schema=True)
    monkeypatch.setattr(app_module, "repository", repository)
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({
        "tenant-a": "sql-secret-a", "tenant-b": "sql-secret-b",
    }))
    client = TestClient(app_module.app)
    headers_a = {"Authorization": "Bearer sql-secret-a"}
    headers_b = {"Authorization": "Bearer sql-secret-b"}
    try:
        a = client.post("/api/v1/services", json={"service_id": "sql-a", "name": "A"}, headers=headers_a)
        b = client.post("/api/v1/services", json={"service_id": "sql-b", "name": "B"}, headers=headers_b)
        assert a.status_code == 201 and a.json()["tenant_id"] == "tenant-a"
        assert b.status_code == 201 and b.json()["tenant_id"] == "tenant-b"
        assert [row["service_id"] for row in client.get("/api/v1/services", headers=headers_a).json()] == ["sql-a"]
        assert [row["service_id"] for row in client.get("/api/v1/services", headers=headers_b).json()] == ["sql-b"]
        assert client.post("/api/v1/deployments", json={"deployment_id": "sql-d", "service_id": "sql-a"}, headers=headers_b).status_code == 404
        assert client.post("/api/v1/deployments", json={"deployment_id": "sql-d", "service_id": "sql-a"}, headers=headers_a).status_code == 201
        assert all(event["tenant_id"] == "tenant-a" for event in client.get("/api/v1/audit-events", headers=headers_a).json())
        assert all(event["tenant_id"] == "tenant-b" for event in client.get("/api/v1/audit-events", headers=headers_b).json())
    finally:
        repository.close()


def test_postgres_row_level_security_blocks_cross_tenant_rows():
    import os
    from uuid import uuid4
    import pytest
    from sqlalchemy import create_engine, text

    database_url = os.getenv("TIGER_CLOUD_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("PostgreSQL integration database is not configured")
    engine = create_engine(database_url)
    role = "tiger_rls_test"
    service_id = f"rls-{uuid4().hex}"
    with engine.begin() as connection:
        is_superuser = connection.scalar(text(
            "SELECT rolsuper FROM pg_roles WHERE rolname = current_user"
        ))
        if not is_superuser:
            pytest.skip("RLS role test requires CI database administrator privileges")
        connection.execute(text(
            "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'tiger_rls_test') "
            "THEN CREATE ROLE tiger_rls_test NOLOGIN; END IF; END $$"
        ))
        connection.execute(text(
            "GRANT SELECT, INSERT ON cloud_services, cloud_deployments, cloud_audit_events, cloud_nodes, cloud_objects TO tiger_rls_test"
        ))
    repository = SqlAlchemyRepository(database_url)
    try:
        repository.register_service(
            ServiceRecord(
                service_id=service_id, name="RLS test"
            ),
            tenant_id="tenant-a",
        )
        node_id = f"rls-node-{uuid4().hex}"
        repository.register_node(NodeRecord(node_id=node_id, hostname="rls-node"), tenant_id="tenant-a")
        object_name = f"rls-object-{uuid4().hex}"
        repository.register_object(ObjectRecord(
            tenant_id="tenant-a", object_name=object_name, revision="v1",
            sha256="b" * 64, size_bytes=4, content_type="application/octet-stream",
        ), tenant_id="tenant-a")
        with engine.connect() as connection:
            transaction = connection.begin()
            connection.execute(text("SET ROLE tiger_rls_test"))
            connection.execute(text("SELECT set_config('app.tenant_id', 'tenant-a', true)"))
            visible_node = connection.scalar(text(
                "SELECT count(*) FROM cloud_nodes WHERE node_id = :node_id"
            ), {"node_id": node_id})
            assert visible_node == 1
            visible_object = connection.scalar(text(
                "SELECT count(*) FROM cloud_objects WHERE object_name = :object_name"
            ), {"object_name": object_name})
            hidden_object = connection.scalar(text(
                "SELECT count(*) FROM cloud_objects WHERE tenant_id = 'tenant-b'"
            ))
            assert visible_object == 1
            assert hidden_object == 0
            visible = connection.scalar(text(
                "SELECT count(*) FROM cloud_services WHERE service_id = :service_id"
            ), {"service_id": service_id})
            hidden = connection.scalar(text(
                "SELECT count(*) FROM cloud_services WHERE tenant_id = 'tenant-b'"
            ))
            assert visible == 1
            assert hidden == 0
            transaction.rollback()
        with engine.connect() as connection:
            transaction = connection.begin()
            connection.execute(text("SET ROLE tiger_rls_test"))
            connection.execute(text("SELECT set_config('app.tenant_id', 'tenant-a', true)"))
            with pytest.raises(Exception):
                connection.execute(text(
                    "INSERT INTO cloud_services (service_id, tenant_id, name, status, labels) "
                    "VALUES (:service_id, 'tenant-b', 'forbidden', 'unknown', '{}')"
                ), {"service_id": f"{service_id}-forbidden"})
            transaction.rollback()
    finally:
        repository.close()
        engine.dispose()


def test_sql_repository_enforces_tenant_service_and_deployment_quotas(monkeypatch, tmp_path):
    import json
    repository = SqlAlchemyRepository(f"sqlite:///{tmp_path / 'quota.db'}", create_schema=True)
    monkeypatch.setattr(app_module, "repository", repository)
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({"tenant-q": "sql-quota-secret"}))
    monkeypatch.setenv("TIGER_CLOUD_TENANT_QUOTAS", json.dumps({
        "tenant-q": {"max_services": 1, "max_deployments": 1, "max_active_deployments": 1}
    }))
    client = TestClient(app_module.app)
    auth = {"Authorization": "Bearer sql-quota-secret"}
    try:
        assert client.post("/api/v1/services", json={"service_id": "sql-quota-svc", "name": "Quota"}, headers=auth).status_code == 201
        assert client.post("/api/v1/services", json={"service_id": "sql-quota-svc-2", "name": "Over"}, headers=auth).status_code == 429
        assert client.post("/api/v1/deployments", json={"deployment_id": "sql-quota-d1", "service_id": "sql-quota-svc"}, headers=auth).status_code == 201
        assert client.post("/api/v1/deployments", json={"deployment_id": "sql-quota-d2", "service_id": "sql-quota-svc"}, headers=auth).status_code == 429
    finally:
        repository.close()


def test_sql_node_inventory_persists_and_is_tenant_scoped(monkeypatch, tmp_path):
    import json
    repository = SqlAlchemyRepository(f"sqlite:///{tmp_path / 'nodes.db'}", create_schema=True)
    monkeypatch.setattr(app_module, "repository", repository)
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({
        "tenant-node-a": "node-sql-a", "tenant-node-b": "node-sql-b",
    }))
    client = TestClient(app_module.app)
    auth_a = {"Authorization": "Bearer node-sql-a"}
    auth_b = {"Authorization": "Bearer node-sql-b"}
    try:
        created = client.post("/api/v1/nodes", json={
            "node_id": "sql-gpu-01", "hostname": "gpu-01",
            "cpu_cores": 32, "memory_mb": 131072,
            "gpu_count": 1, "gpu_memory_mb": 49152,
        }, headers=auth_a)
        assert created.status_code == 201
        assert created.json()["tenant_id"] == "tenant-node-a"
        assert client.get("/api/v1/nodes", headers=auth_b).json() == []
        repository.close()
        reopened = SqlAlchemyRepository(f"sqlite:///{tmp_path / 'nodes.db'}")
        monkeypatch.setattr(app_module, "repository", reopened)
        assert client.get("/api/v1/nodes", headers=auth_a).json()[0]["node_id"] == "sql-gpu-01"
        node_token = created.json()["agent_token"]
        heartbeat = client.post(
            "/api/v1/nodes/sql-gpu-01/heartbeat",
            headers={**auth_a, "X-Node-Token": node_token},
        )
        assert heartbeat.status_code == 200
        assert client.post(
            "/api/v1/nodes/sql-gpu-01/heartbeat",
            headers={**auth_a, "X-Node-Token": "wrong-token"},
        ).status_code == 404
        assert heartbeat.json()["status"] == "online"
        reopened.close()
    finally:
        try:
            repository.close()
        except Exception:
            pass


def test_sql_node_staleness_is_derived_from_persisted_heartbeat(tmp_path):
    from datetime import datetime, timedelta, timezone
    repository = SqlAlchemyRepository(f"sqlite:///{tmp_path / 'stale-nodes.db'}", create_schema=True)
    try:
        repository.register_node(NodeRecord(
            node_id="stale-sql-node", hostname="old-worker",
            last_heartbeat=datetime.now(timezone.utc) - timedelta(minutes=10),
        ), tenant_id="tenant-stale")
        nodes = repository.list_nodes("tenant-stale", stale_after_seconds=30)
        assert nodes[0].status == "stale"
    finally:
        repository.close()


def test_sql_audit_hash_chain_detects_modified_event(tmp_path):
    from sqlalchemy import text
    repository = SqlAlchemyRepository(f"sqlite:///{tmp_path / 'audit-chain.db'}", create_schema=True)
    try:
        repository.register_service(ServiceRecord(service_id="audit-sql", name="Audit SQL"), tenant_id="tenant-a")
        assert repository.verify_audit_chain("tenant-a") is True
        with repository.engine.begin() as connection:
            connection.execute(
                text("UPDATE cloud_audit_events SET details = :details WHERE aggregate_id = :aggregate_id"),
                {"details": '{"name":"tampered"}', "aggregate_id": "audit-sql"},
            )
        assert repository.verify_audit_chain("tenant-a") is False
        assert repository.verify_audit_chain("tenant-b") is True
    finally:
        repository.close()


def test_postgres_audit_table_rejects_update_and_delete():
    import os
    import pytest
    from sqlalchemy import create_engine, text

    database_url = os.getenv("TIGER_CLOUD_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("PostgreSQL integration database is not configured")
    repository = SqlAlchemyRepository(database_url)
    engine = create_engine(database_url)
    event_id = None
    try:
        repository.register_service(ServiceRecord(service_id="append-only-audit", name="Append only"), tenant_id="tenant-audit")
        event_id = repository.list_audit_events(tenant_id="tenant-audit")[0].event_id
        with pytest.raises(Exception):
            with engine.begin() as connection:
                connection.execute(
                    text("UPDATE cloud_audit_events SET event_type = 'tampered' WHERE event_id = :event_id"),
                    {"event_id": event_id},
                )
        with pytest.raises(Exception):
            with engine.begin() as connection:
                connection.execute(
                    text("DELETE FROM cloud_audit_events WHERE event_id = :event_id"),
                    {"event_id": event_id},
                )
        assert repository.verify_audit_chain("tenant-audit") is True
    finally:
        repository.close()
        engine.dispose()


def test_sql_object_storage_quota_is_enforced_and_metadata_is_tenant_scoped(monkeypatch, tmp_path):
    import json
    repository = SqlAlchemyRepository(f"sqlite:///{tmp_path / 'object-quota.db'}", create_schema=True)
    monkeypatch.setattr(app_module, "repository", repository)
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({
        "tenant-obj-a": "obj-a-secret", "tenant-obj-b": "obj-b-secret",
    }))
    monkeypatch.setenv("TIGER_CLOUD_TENANT_QUOTAS", json.dumps({
        "tenant-obj-a": {"max_storage_bytes": 10}
    }))
    client = TestClient(app_module.app)
    auth_a = {"Authorization": "Bearer obj-a-secret"}
    auth_b = {"Authorization": "Bearer obj-b-secret"}
    try:
        first = ObjectRecord(
            tenant_id="tenant-obj-a", object_name="models/a", revision="v1",
            sha256="a" * 64, size_bytes=7, content_type="application/octet-stream",
        )
        repository.register_object(first, "tenant-obj-a")
        with pytest.raises(ValueError, match="storage quota"):
            repository.register_object(first.model_copy(update={
                "object_name": "models/b", "size_bytes": 5,
            }), "tenant-obj-a")
        assert repository.get_object_record("models/a", "v1", "tenant-obj-a") is not None
        assert repository.get_object_record("models/a", "v1", "tenant-obj-b") is None
        repository.delete_object_record("models/a", "v1", "tenant-obj-a")
        assert repository.get_object_record("models/a", "v1", "tenant-obj-a") is None
    finally:
        repository.close()
