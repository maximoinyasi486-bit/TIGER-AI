import os
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tiger_cloud.domain import AuditEventRecord, DeploymentRecord, ServiceRecord
from tiger_cloud.sql_repository import AuditEventRow, SqlAlchemyRepository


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
