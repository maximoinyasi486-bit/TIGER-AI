"""Thread-safe in-memory development repository."""
from threading import RLock

from tiger_cloud.domain import AuditEventRecord, DeploymentRecord, DeploymentState, ServiceRecord
from tiger_cloud.repository import CloudRepository


class InvalidTransition(ValueError):
    """Raised when a deployment state transition is not allowed."""


class InMemoryRegistry(CloudRepository):
    _allowed = {
        DeploymentState.REQUESTED: {DeploymentState.VALIDATING, DeploymentState.FAILED},
        DeploymentState.VALIDATING: {DeploymentState.BUILDING, DeploymentState.FAILED},
        DeploymentState.BUILDING: {DeploymentState.DEPLOYING, DeploymentState.FAILED},
        DeploymentState.DEPLOYING: {DeploymentState.HEALTHY, DeploymentState.FAILED},
        DeploymentState.HEALTHY: {DeploymentState.ROLLED_BACK},
        DeploymentState.FAILED: set(),
        DeploymentState.ROLLED_BACK: set(),
    }

    def __init__(self) -> None:
        self._services: dict[str, ServiceRecord] = {}
        self._deployments: dict[str, DeploymentRecord] = {}
        self._audit_events: list[AuditEventRecord] = []
        self._lock = RLock()

    def check_ready(self) -> bool:\n        return True\n\n    def register_service(self, service: ServiceRecord) -> ServiceRecord:
        with self._lock:
            if service.service_id in self._services:
                raise ValueError("service already exists")
            self._services[service.service_id] = service
            self._audit_events.append(AuditEventRecord(
                event_type="service.registered", aggregate_type="service",
                aggregate_id=service.service_id, details={"name": service.name},
            ))
            return service

    def list_services(self) -> list[ServiceRecord]:
        with self._lock:
            return list(self._services.values())

    def create_deployment(self, deployment: DeploymentRecord) -> DeploymentRecord:
        with self._lock:
            if deployment.deployment_id in self._deployments:
                raise ValueError("deployment already exists")
            if deployment.service_id not in self._services:
                raise KeyError("service not found")
            self._deployments[deployment.deployment_id] = deployment
            self._audit_events.append(AuditEventRecord(
                event_type="deployment.created", aggregate_type="deployment",
                aggregate_id=deployment.deployment_id, details={"service_id": deployment.service_id},
            ))
            return deployment

    def get_deployment(self, deployment_id: str) -> DeploymentRecord | None:
        with self._lock:
            return self._deployments.get(deployment_id)

    def transition(self, deployment_id: str, target: DeploymentState) -> DeploymentRecord:
        with self._lock:
            current = self._deployments.get(deployment_id)
            if current is None:
                raise KeyError("deployment not found")
            if target not in self._allowed[current.state]:
                raise InvalidTransition(f"cannot transition {current.state} to {target}")
            updated = current.model_copy(update={"state": target})
            self._deployments[deployment_id] = updated
            self._audit_events.append(AuditEventRecord(
                event_type="deployment.transitioned", aggregate_type="deployment",
                aggregate_id=deployment_id,
                details={"from": current.state.value, "to": target.value},
            ))
            return updated

    def list_audit_events(self, limit: int = 100) -> list[AuditEventRecord]:
        with self._lock:
            return list(reversed(self._audit_events[-limit:]))


registry = InMemoryRegistry()
