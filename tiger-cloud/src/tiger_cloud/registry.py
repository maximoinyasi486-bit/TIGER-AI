"""Thread-safe in-memory development repository."""
from threading import RLock
from datetime import datetime, timezone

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

    def check_ready(self) -> bool:
        return True

    def register_service(self, service: ServiceRecord) -> ServiceRecord:
        with self._lock:
            if service.service_id in self._services:
                raise ValueError("service already exists")
            self._services[service.service_id] = service
            self._audit_events.append(AuditEventRecord(
                event_type="service.registered", aggregate_type="service",
                aggregate_id=service.service_id, details={"name": service.name},
            ))
            return service

    def update_service(self, service_id: str, service: ServiceRecord) -> ServiceRecord:
        with self._lock:
            current = self._services.get(service_id)
            if current is None:
                raise KeyError("service not found")
            if current.status == "retired":
                raise ValueError("retired service cannot be updated")
            updated = service.model_copy(update={"service_id": service_id})
            self._services[service_id] = updated
            self._audit_events.append(AuditEventRecord(
                event_type="service.updated", aggregate_type="service", aggregate_id=service_id,
                details={"name": updated.name},
            ))
            return updated

    def heartbeat_service(self, service_id: str, occurred_at: datetime) -> ServiceRecord:
        with self._lock:
            current = self._services.get(service_id)
            if current is None or current.status == "retired":
                raise KeyError("active service not found")
            updated = current.model_copy(update={"last_heartbeat": occurred_at})
            self._services[service_id] = updated
            self._audit_events.append(AuditEventRecord(
                event_type="service.heartbeat", aggregate_type="service", aggregate_id=service_id,
                occurred_at=occurred_at,
            ))
            return updated

    def retire_service(self, service_id: str):
        with self._lock:
            current = self._services.get(service_id)
            if current is None:
                raise KeyError("service not found")
            if current.status == "retired":
                return current
            updated = current.model_copy(update={"status": "retired"})
            self._services[service_id] = updated
            self._audit_events.append(AuditEventRecord(
                event_type="service.retired", aggregate_type="service", aggregate_id=service_id,
            ))
            return updated

    def list_services(self) -> list[ServiceRecord]:
        with self._lock:
            return list(self._services.values())

    def create_deployment(self, deployment: DeploymentRecord) -> DeploymentRecord:
        with self._lock:
            if deployment.deployment_id in self._deployments:
                raise ValueError("deployment already exists")
            service = self._services.get(deployment.service_id)
            if service is None or service.status == "retired":
                raise KeyError("active service not found")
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
