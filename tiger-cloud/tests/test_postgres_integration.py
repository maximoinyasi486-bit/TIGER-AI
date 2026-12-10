import os
from uuid import uuid4

import pytest

from tiger_cloud.domain import DeploymentRecord, ServiceRecord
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
