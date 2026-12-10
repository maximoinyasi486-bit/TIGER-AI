import pytest

from tiger_cloud.domain import DeploymentRecord, DeploymentState, ServiceRecord
from tiger_cloud.registry import InvalidTransition
from tiger_cloud.sql_repository import SqlAlchemyRepository


@pytest.fixture
def repository(tmp_path):
    repo = SqlAlchemyRepository(f"sqlite:///{tmp_path / 'cloud.db'}", create_schema=True)
    yield repo
    repo.close()


def test_service_and_deployment_survive_repository_restart(repository, tmp_path):
    repository.register_service(ServiceRecord(service_id="api", tenant_id="tenant-a", name="API", labels={"tier": "control"}))
    repository.create_deployment(DeploymentRecord(deployment_id="d-1", tenant_id="tenant-a", service_id="api", revision="abc"))
    repository.close()
    reopened = SqlAlchemyRepository(f"sqlite:///{tmp_path / 'cloud.db'}")
    try:
        assert reopened.list_services(tenant_id="tenant-a")[0].labels == {"tier": "control"}
        assert reopened.list_services(tenant_id="tenant-b") == []
        assert reopened.get_deployment("d-1", tenant_id="tenant-a").revision == "abc"
        assert reopened.get_deployment("d-1", tenant_id="tenant-b") is None
        assert [e.event_type for e in reopened.list_audit_events(tenant_id="tenant-a")] == ["deployment.created", "service.registered"]
        assert reopened.list_audit_events(tenant_id="tenant-b") == []
    finally:
        reopened.close()


def test_sql_repository_rejects_duplicate_service(repository):
    service = ServiceRecord(service_id="api", name="API")
    repository.register_service(service)
    with pytest.raises(ValueError, match="already exists"):
        repository.register_service(service)


def test_sql_repository_checks_service_tenant_ownership(repository):
    repository.register_service(ServiceRecord(service_id="private", tenant_id="tenant-a", name="Private"))
    with pytest.raises(KeyError, match="service not found"):
        repository.create_deployment(DeploymentRecord(deployment_id="d-cross", tenant_id="tenant-b", service_id="private"))


def test_sql_repository_enforces_lifecycle(repository):
    repository.register_service(ServiceRecord(service_id="api", name="API"))
    repository.create_deployment(DeploymentRecord(deployment_id="d-1", service_id="api"))
    with pytest.raises(InvalidTransition):
        repository.transition("d-1", DeploymentState.HEALTHY)
    for state in [DeploymentState.VALIDATING, DeploymentState.BUILDING, DeploymentState.DEPLOYING, DeploymentState.HEALTHY]:
        assert repository.transition("d-1", state).state is state
    events = repository.list_audit_events()
    assert len(events) == 6
    assert events[0].event_type == "deployment.transitioned"
    assert events[0].details == {"from": "deploying", "to": "healthy"}
