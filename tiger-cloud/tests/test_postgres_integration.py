import os
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tiger_cloud.domain import AuditEventRecord, DeploymentRecord, ServiceRecord
from tiger_cloud.sql_repository import SqlAlchemyRepository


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
            session.execute(text("""
                INSERT INTO cloud_audit_events
                    (event_id, tenant_id, event_type, aggregate_type, aggregate_id, occurred_at, details)
                VALUES (:event_id, :tenant_id, :event_type, :aggregate_type, :aggregate_id, :occurred_at, :details)
            """), event.model_dump())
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
