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
    repository.register_service(ServiceRecord(service_id="api", name="API", labels={"tier": "control"}))
    from datetime import datetime, timezone
    heartbeat_at = datetime.now(timezone.utc)
    repository.heartbeat_service("api", heartbeat_at)
    repository.create_deployment(DeploymentRecord(deployment_id="d-1", service_id="api", revision="abc"))
    repository.close()

    reopened = SqlAlchemyRepository(f"sqlite:///{tmp_path / 'cloud.db'}")
    try:
        assert reopened.list_services()[0].labels == {"tier": "control"}
        assert reopened.list_services()[0].last_heartbeat is not None
        assert reopened.get_deployment("d-1").revision == "abc"
        assert [event.event_type for event in reopened.list_audit_events()] == ["deployment.created", "service.heartbeat", "service.registered"]
    finally:
        reopened.close()


def test_sql_repository_rejects_duplicate_service(repository):
    service = ServiceRecord(service_id="api", name="API")
    repository.register_service(service)
    with pytest.raises(ValueError, match="already exists"):
        repository.register_service(service)


def test_sql_repository_checks_service_foreign_reference(repository):
    with pytest.raises(KeyError, match="service not found"):
        repository.create_deployment(DeploymentRecord(deployment_id="d-1", service_id="missing"))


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
