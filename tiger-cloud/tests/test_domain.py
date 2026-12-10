import pytest
from pydantic import ValidationError

from tiger_cloud.domain import DeploymentRecord, DeploymentState, ServiceRecord
from tiger_cloud.registry import InMemoryRegistry, InvalidTransition
from tiger_cloud.repository import CloudRepository


def test_service_contract_rejects_empty_identifier():
    with pytest.raises(ValidationError):
        ServiceRecord(service_id="", name="API")


def test_deployment_contract_defaults_to_requested():
    deployment = DeploymentRecord(deployment_id="d1", service_id="api")
    assert deployment.state is DeploymentState.REQUESTED


def test_registry_rejects_duplicate_service():
    registry = InMemoryRegistry()
    service = ServiceRecord(service_id="api", name="API")
    registry.register_service(service)
    with pytest.raises(ValueError, match="already exists"):
        registry.register_service(service)


def test_registry_requires_registered_service_for_deployment():
    registry = InMemoryRegistry()
    with pytest.raises(KeyError, match="service not found"):
        registry.create_deployment(DeploymentRecord(deployment_id="d1", service_id="missing"))


def test_terminal_deployment_cannot_transition():
    registry = InMemoryRegistry()
    registry.register_service(ServiceRecord(service_id="api", name="API"))
    registry.create_deployment(DeploymentRecord(deployment_id="d1", service_id="api"))
    registry.transition("d1", DeploymentState.FAILED)
    with pytest.raises(InvalidTransition):
        registry.transition("d1", DeploymentState.HEALTHY)


def test_in_memory_registry_implements_repository_contract():
    assert isinstance(InMemoryRegistry(), CloudRepository)
