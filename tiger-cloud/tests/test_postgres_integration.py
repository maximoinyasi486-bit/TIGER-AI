import os
from concurrent.futures import ThreadPoolExecutor
import threading
import time
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tiger_cloud.domain import AuditEventRecord, DeploymentRecord, ServiceRecord
from tiger_cloud.host_capacity import GPUDevice, HostCapacityReport, ModelPlacementRequest
from tiger_cloud.sql_repository import (
    ApprovalRow, AuditEventRow, CheckpointRow, ModelRow, SqlAlchemyRepository,
    TaskEventRow, TaskRow, UserRow, WorkspaceRow,
)


@pytest.mark.skipif(not os.getenv("TIGER_CLOUD_TEST_DATABASE_URL"), reason="PostgreSQL integration database not configured")
def test_postgresql_migrated_schema_persists_records():
    repository = SqlAlchemyRepository(os.environ["TIGER_CLOUD_TEST_DATABASE_URL"])
    service_id = f"pg-{uuid4().hex}"
    deployment_id = f"pg-{uuid4().hex}"
    try:
        repository.register_service(ServiceRecord(service_id=service_id, name="PostgreSQL integration"))
        repository.create_deployment(DeploymentRecord(deployment_id=deployment_id, service_id=service_id))
        assert repository.get_deployment(deployment_id).service_id == service_id
        assert any(item.service_id == service_id for item in repository.list_services())
    finally:
        repository.close()


@pytest.mark.skipif(not os.getenv("TIGER_CLOUD_TEST_DATABASE_URL"), reason="PostgreSQL integration database not configured")
def test_postgresql_audit_rows_are_append_only():
    repository = SqlAlchemyRepository(os.environ["TIGER_CLOUD_TEST_DATABASE_URL"])
    event = AuditEventRecord(
        event_type="integration.append_only",
        aggregate_type="test",
        aggregate_id=f"pg-{uuid4().hex}",
    )
    try:
        with repository.sessions.begin() as session:
            session.add(AuditEventRow(**event.model_dump()))
        with pytest.raises(DBAPIError):
            with repository.sessions.begin() as session:
                session.execute(
                    text("UPDATE cloud_audit_events SET event_type = 'tampered' WHERE event_id = :id"),
                    {"id": event.event_id},
                )
        with pytest.raises(DBAPIError):
            with repository.sessions.begin() as session:
                session.execute(
                    text("DELETE FROM cloud_audit_events WHERE event_id = :id"),
                    {"id": event.event_id},
                )
    finally:
        repository.close()


@pytest.mark.skipif(not os.getenv("TIGER_CLOUD_APP_TEST_DATABASE_URL"), reason="least-privilege PostgreSQL app role not configured")
def test_postgresql_row_level_security_isolates_tenants():
    repository = SqlAlchemyRepository(os.environ["TIGER_CLOUD_APP_TEST_DATABASE_URL"])
    suffix = uuid4().hex
    service_a = f"rls-a-{suffix}"
    service_b = f"rls-b-{suffix}"
    deployment_a = f"rls-da-{suffix}"
    deployment_b = f"rls-db-{suffix}"
    try:
        repository.register_service(ServiceRecord(service_id=service_a, tenant_id="tenant-a", name="Tenant A"))
        repository.register_service(ServiceRecord(service_id=service_b, tenant_id="tenant-b", name="Tenant B"))
        repository.create_deployment(DeploymentRecord(
            deployment_id=deployment_a, tenant_id="tenant-a", service_id=service_a
        ))
        repository.create_deployment(DeploymentRecord(
            deployment_id=deployment_b, tenant_id="tenant-b", service_id=service_b
        ))

        with repository.engine.begin() as connection:
            role = connection.execute(text(
                "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
            )).one()
            assert role.rolsuper is False
            assert role.rolbypassrls is False
            owner = connection.execute(text(
                "SELECT tableowner FROM pg_tables WHERE schemaname = 'public' AND tablename = 'cloud_services'"
            )).scalar_one()
            assert owner == "tiger_cloud_owner"
            assert connection.execute(text("SELECT service_id FROM cloud_services")).all() == []

        for tenant, expected_service, expected_deployment in [
            ("tenant-a", service_a, deployment_a),
            ("tenant-b", service_b, deployment_b),
        ]:
            with repository.engine.begin() as connection:
                connection.execute(
                    text("SELECT set_config('app.tenant_id', :tenant, true)"), {"tenant": tenant}
                )
                services = set(connection.execute(text("SELECT service_id FROM cloud_services")).scalars())
                deployments = set(connection.execute(text("SELECT deployment_id FROM cloud_deployments")).scalars())
                audit_tenants = set(connection.execute(text("SELECT DISTINCT tenant_id FROM cloud_audit_events")).scalars())
                assert services == {expected_service}
                assert deployments == {expected_deployment}
                assert audit_tenants == {tenant}
    finally:
        repository.close()


@pytest.mark.skipif(not os.getenv("TIGER_CLOUD_APP_TEST_DATABASE_URL"), reason="least-privilege PostgreSQL app role not configured")
def test_postgresql_runtime_role_cannot_mutate_or_truncate_audit():
    repository = SqlAlchemyRepository(os.environ["TIGER_CLOUD_APP_TEST_DATABASE_URL"])
    service_id = f"app-role-{uuid4().hex}"
    try:
        repository.register_service(ServiceRecord(service_id=service_id, tenant_id="app-tenant", name="App role test"))
        statements = [
            "UPDATE cloud_audit_events SET event_type = 'tampered'",
            "DELETE FROM cloud_audit_events",
            "TRUNCATE cloud_audit_events",
        ]
        for statement in statements:
            with pytest.raises(DBAPIError):
                with repository.engine.begin() as connection:
                    connection.execute(text(
                        "SELECT set_config('app.tenant_id', 'app-tenant', true)"
                    ))
                    connection.execute(text(statement))
    finally:
        repository.close()


@pytest.mark.skipif(not os.getenv("TIGER_CLOUD_APP_TEST_DATABASE_URL"), reason="least-privilege PostgreSQL app role not configured")
def test_postgresql_workspace_task_checkpoint_approval_and_model_data_are_tenant_scoped():
    repository = SqlAlchemyRepository(os.environ["TIGER_CLOUD_APP_TEST_DATABASE_URL"])
    suffix = uuid4().hex
    records = {}
    now = datetime.now(timezone.utc)
    try:
        for tenant in ("tenant-a", "tenant-b"):
            user_id = f"user-{tenant}-{suffix}"
            workspace_id = f"ws-{tenant}-{suffix}"
            task_id = f"task-{tenant}-{suffix}"
            event_id = f"event-{tenant}-{suffix}"
            checkpoint_id = f"checkpoint-{tenant}-{suffix}"
            approval_id = f"approval-{tenant}-{suffix}"
            model_id = f"model-{tenant}-{suffix}"
            records[tenant] = {
                "user": user_id, "workspace": workspace_id, "task": task_id, "event": event_id,
                "checkpoint": checkpoint_id, "approval": approval_id, "model": model_id,
            }
            with repository.sessions.begin() as session:
                repository._set_tenant(session, tenant)
                session.add(UserRow(
                    user_id=user_id, tenant_id=tenant, external_subject=f"oidc|{tenant}|{suffix}",
                    email=f"{tenant}@example.invalid", display_name=tenant, role="owner",
                    status="active", created_at=now,
                ))
                session.add(WorkspaceRow(
                    workspace_id=workspace_id, tenant_id=tenant, name=f"Workspace {tenant}",
                    description=None, labels={"team": tenant}, created_at=now,
                ))
                session.flush()
                session.add(TaskRow(
                    task_id=task_id, tenant_id=tenant, workspace_id=workspace_id,
                    task_type="agent.run", status="queued", input_data={"prompt": "hello"},
                    output_data=None, created_at=now, updated_at=now,
                ))
                session.flush()
                session.add_all([
                    TaskEventRow(event_id=event_id, tenant_id=tenant, task_id=task_id,
                                 event_type="task.created", payload={"source": "test"}, occurred_at=now),
                    CheckpointRow(checkpoint_id=checkpoint_id, tenant_id=tenant, task_id=task_id,
                                  sequence=1, state={"step": 1}, created_at=now),
                    ApprovalRow(approval_id=approval_id, tenant_id=tenant, task_id=task_id,
                                action="repository.write", status="pending", request_data={"path": "README.md"},
                                decided_by=None, decision_note=None, created_at=now, decided_at=None),
                    ModelRow(model_id=model_id, tenant_id=tenant, model_name="test-model",
                             provider="local", revision="r1", license="Apache-2.0",
                             model_format="gguf", quantization="Q4_K_M", context_length=4096,
                             checksum_sha256=None, required_ram_mb=1024, required_vram_mb=None,
                             capabilities=["chat", "code"], status="registered", created_at=now),
                ])

        with repository.engine.begin() as connection:
            assert connection.execute(text("SELECT user_id FROM cloud_users")).all() == []
            assert connection.execute(text("SELECT workspace_id FROM cloud_workspaces")).all() == []
            owner = connection.execute(text(
                "SELECT tableowner FROM pg_tables WHERE schemaname='public' AND tablename='cloud_tasks'"
            )).scalar_one()
            assert owner == "tiger_cloud_owner"

        for tenant in ("tenant-a", "tenant-b"):
            expected = records[tenant]
            with repository.engine.begin() as connection:
                connection.execute(text("SELECT set_config('app.tenant_id', :tenant, true)"), {"tenant": tenant})
                assert connection.execute(text("SELECT user_id FROM cloud_users")).scalars().all() == [expected["user"]]
                assert connection.execute(text("SELECT workspace_id FROM cloud_workspaces")).scalars().all() == [expected["workspace"]]
                assert connection.execute(text("SELECT task_id FROM cloud_tasks")).scalars().all() == [expected["task"]]
                assert connection.execute(text("SELECT event_id FROM cloud_task_events")).scalars().all() == [expected["event"]]
                assert connection.execute(text("SELECT checkpoint_id FROM cloud_checkpoints")).scalars().all() == [expected["checkpoint"]]
                assert connection.execute(text("SELECT approval_id FROM cloud_approvals")).scalars().all() == [expected["approval"]]
                assert connection.execute(text("SELECT model_id FROM cloud_models")).scalars().all() == [expected["model"]]

        # Composite tenant foreign keys prevent a task in tenant A from pointing
        # at a workspace owned by tenant B, even if the ID is guessed.
        with pytest.raises(DBAPIError):
            with repository.sessions.begin() as session:
                repository._set_tenant(session, "tenant-a")
                session.add(TaskRow(
                    task_id=f"cross-{suffix}", tenant_id="tenant-a",
                    workspace_id=records["tenant-b"]["workspace"], task_type="invalid",
                    status="queued", input_data={}, output_data=None, created_at=now, updated_at=now,
                ))
                session.flush()
    finally:
        repository.close()


@pytest.mark.skipif(not os.getenv("TIGER_CLOUD_TEST_DATABASE_URL"), reason="PostgreSQL integration database not configured")
def test_postgresql_task_events_and_checkpoints_are_append_only():
    repository = SqlAlchemyRepository(os.environ["TIGER_CLOUD_TEST_DATABASE_URL"])
    now = datetime.now(timezone.utc)
    suffix = uuid4().hex
    tenant = "append-only-test"
    workspace_id = f"ws-{suffix}"
    task_id = f"task-{suffix}"
    event_id = f"event-{suffix}"
    checkpoint_id = f"checkpoint-{suffix}"
    try:
        with repository.sessions.begin() as session:
            repository._set_tenant(session, tenant)
            session.add(WorkspaceRow(
                workspace_id=workspace_id, tenant_id=tenant, name="Append only",
                description=None, labels={}, created_at=now,
            ))
            session.flush()
            session.add(TaskRow(
                task_id=task_id, tenant_id=tenant, workspace_id=workspace_id,
                task_type="test", status="queued", input_data={}, output_data=None,
                created_at=now, updated_at=now,
            ))
            session.flush()
            session.add_all([
                TaskEventRow(event_id=event_id, tenant_id=tenant, task_id=task_id,
                             event_type="created", payload={}, occurred_at=now),
                CheckpointRow(checkpoint_id=checkpoint_id, tenant_id=tenant, task_id=task_id,
                              sequence=1, state={}, created_at=now),
            ])
        for table, key, value in [
            ("cloud_task_events", "event_id", event_id),
            ("cloud_checkpoints", "checkpoint_id", checkpoint_id),
        ]:
            with pytest.raises(DBAPIError):
                with repository.sessions.begin() as session:
                    repository._set_tenant(session, tenant)
                    session.execute(text(f"UPDATE {table} SET tenant_id = 'tampered' WHERE {key} = :value"), {"value": value})
            with pytest.raises(DBAPIError):
                with repository.sessions.begin() as session:
                    repository._set_tenant(session, tenant)
                    session.execute(text(f"DELETE FROM {table} WHERE {key} = :value"), {"value": value})
    finally:
        repository.close()



@pytest.mark.skipif(not os.getenv("TIGER_CLOUD_APP_TEST_DATABASE_URL"), reason="least-privilege PostgreSQL app role not configured")
def test_postgresql_concurrent_gpu_reservations_do_not_overcommit_host():
    repository = SqlAlchemyRepository(os.environ["TIGER_CLOUD_APP_TEST_DATABASE_URL"])
    suffix = uuid4().hex
    tenant_id = f"capacity-{suffix}"
    node_id = f"gpu-{suffix}"
    host_id = f"host-{suffix}"
    credential_hash = uuid4().hex + uuid4().hex
    now = datetime.now(timezone.utc)
    try:
        repository.register_model_host(
            host_id=host_id, tenant_id=tenant_id, node_id=node_id,
            credential_hash=credential_hash, created_at=now,
        )
        assert repository.activate_model_host(host_id=host_id, tenant_id=tenant_id)
        report = HostCapacityReport(
            node_id=node_id, observed_at=now, cpu_count=16,
            ram_total_mb=65536, ram_available_mb=30000,
            disk_total_gb=1000, disk_free_gb=500,
            gpus=[GPUDevice(name="concurrency-test-gpu", vram_total_mb=16000, vram_free_mb=12000)],
            gpu_runtime="cuda", runtime_ready=True,
        )
        assert repository.record_model_host_heartbeat(
            tenant_id=tenant_id, credential_hash=credential_hash, report=report,
        )

        def reserve(model_name):
            return repository.reserve_model_capacity(
                reservation_id=uuid4().hex, tenant_id=tenant_id, node_id=node_id,
                request=ModelPlacementRequest(
                    model_id=model_name, required_ram_mb=2048, required_vram_mb=8000,
                    required_cpu_count=1, required_disk_gb=10, require_gpu=True,
                ),
                now=now,
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            decisions = list(pool.map(reserve, ["model-one", "model-two"]))
        assert sum(1 for decision in decisions if decision.accepted) == 1
        active = [row for row in repository.list_model_reservations(tenant_id=tenant_id)
                  if row["status"] == "active"]
        assert len(active) == 1
        assert active[0]["required_vram_mb"] == 8000
    finally:
        repository.close()


@pytest.mark.skipif(not os.getenv("TIGER_CLOUD_APP_TEST_DATABASE_URL"), reason="least-privilege PostgreSQL app role not configured")
def test_postgresql_concurrent_storage_reservations_respect_tenant_quota():
    repository = SqlAlchemyRepository(os.environ["TIGER_CLOUD_APP_TEST_DATABASE_URL"])
    tenant_id = f"storage-quota-{uuid4().hex}"
    now = datetime.now(timezone.utc)

    def reserve(size):
        return repository.reserve_storage_bytes(
            tenant_id=tenant_id, delta_bytes=size, quota_bytes=10, now=now,
        )

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(reserve, [7, 7]))
        assert sum(bool(result) for result in results) == 1
        assert repository.get_storage_usage(tenant_id=tenant_id) == 7
    finally:
        repository.close()


@pytest.mark.skipif(not os.getenv("TIGER_CLOUD_APP_TEST_DATABASE_URL"), reason="least-privilege PostgreSQL app role not configured")
def test_postgresql_storage_object_lock_serializes_same_object_mutations():
    repository = SqlAlchemyRepository(os.environ["TIGER_CLOUD_APP_TEST_DATABASE_URL"])
    active = 0
    overlap = []
    guard = threading.Lock()

    def mutate():
        nonlocal active
        with repository.storage_object_lock(tenant_id="storage-lock-tenant", object_key="docs/shared.bin"):
            with guard:
                active += 1
                if active > 1:
                    overlap.append(True)
            time.sleep(0.08)
            with guard:
                active -= 1

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda _: mutate(), range(2)))
        assert overlap == []
    finally:
        repository.close()


@pytest.mark.skipif(not os.getenv("TIGER_CLOUD_APP_TEST_DATABASE_URL"), reason="least-privilege PostgreSQL app role not configured")
def test_postgresql_storage_tenant_lock_serializes_mutations_and_reconciliation():
    repository = SqlAlchemyRepository(os.environ["TIGER_CLOUD_APP_TEST_DATABASE_URL"])
    active = 0
    overlap = []
    guard = threading.Lock()

    def operation():
        nonlocal active
        with repository.storage_tenant_lock(tenant_id="storage-reconcile-tenant"):
            with guard:
                active += 1
                if active > 1:
                    overlap.append(True)
            time.sleep(0.08)
            with guard:
                active -= 1

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda _: operation(), range(2)))
        assert overlap == []
    finally:
        repository.close()


@pytest.mark.skipif(not os.getenv("TIGER_CLOUD_APP_TEST_DATABASE_URL"), reason="least-privilege PostgreSQL app role not configured")
def test_postgresql_deployment_job_is_claimed_by_only_one_worker():
    repository = SqlAlchemyRepository(os.environ["TIGER_CLOUD_APP_TEST_DATABASE_URL"])
    suffix = uuid4().hex
    tenant = f"deploy-queue-{suffix}"
    service_id = f"service-{suffix}"
    deployment_id = f"deployment-{suffix}"
    job_id = f"job-{suffix}"
    now = datetime.now(timezone.utc)
    try:
        repository.register_service(ServiceRecord(
            service_id=service_id, tenant_id=tenant, name="deployment queue concurrency",
        ))
        repository.create_deployment(DeploymentRecord(
            deployment_id=deployment_id, tenant_id=tenant, service_id=service_id,
        ))
        repository.enqueue_deployment_job(
            tenant_id=tenant, deployment_id=deployment_id, job_id=job_id, now=now,
        )

        def claim(worker_id):
            return repository.claim_next_deployment_job(
                tenant_id=tenant, worker_id=worker_id, now=now, lease_seconds=30,
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(claim, ("worker-a", "worker-b")))
        claimed = [result for result in results if result is not None]
        assert len(claimed) == 1
        assert claimed[0].job_id == job_id
        assert claimed[0].attempt_count == 1
        assert repository.list_deployment_jobs(tenant_id=f"other-{suffix}") == []
    finally:
        repository.close()
