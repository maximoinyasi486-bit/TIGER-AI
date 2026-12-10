"""Thread-safe tenant-scoped in-memory development repository."""
from threading import RLock

from tiger_cloud.domain import AuditEventRecord, DeploymentRecord, DeploymentState, ModelRegistryRecord, ServiceRecord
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
        self._models: dict[tuple[str, str], ModelRegistryRecord] = {}
        self._lock = RLock()

    def register_service(self, service: ServiceRecord) -> ServiceRecord:
        with self._lock:
            existing = self._services.get(service.service_id)
            if existing is not None:
                raise ValueError("service already exists")
            self._services[service.service_id] = service
            self._audit_events.append(AuditEventRecord(
                tenant_id=service.tenant_id,
                event_type="service.registered", aggregate_type="service",
                aggregate_id=service.service_id, details={"name": service.name},
            ))
            return service

    def list_services(self, tenant_id: str = "default") -> list[ServiceRecord]:
        with self._lock:
            return [item for item in self._services.values() if item.tenant_id == tenant_id]

    def create_deployment(self, deployment: DeploymentRecord) -> DeploymentRecord:
        with self._lock:
            if deployment.deployment_id in self._deployments:
                raise ValueError("deployment already exists")
            service = self._services.get(deployment.service_id)
            if service is None or service.tenant_id != deployment.tenant_id:
                raise KeyError("service not found")
            self._deployments[deployment.deployment_id] = deployment
            self._audit_events.append(AuditEventRecord(
                tenant_id=deployment.tenant_id,
                event_type="deployment.created", aggregate_type="deployment",
                aggregate_id=deployment.deployment_id, details={"service_id": deployment.service_id},
            ))
            return deployment

    def list_deployments(self, tenant_id: str = "default") -> list[DeploymentRecord]:
        with self._lock:
            return sorted(
                (item for item in self._deployments.values() if item.tenant_id == tenant_id),
                key=lambda item: item.deployment_id,
            )

    def get_deployment(self, deployment_id: str, tenant_id: str = "default") -> DeploymentRecord | None:
        with self._lock:
            item = self._deployments.get(deployment_id)
            return item if item is not None and item.tenant_id == tenant_id else None

    def transition(self, deployment_id: str, target: DeploymentState, tenant_id: str = "default") -> DeploymentRecord:
        with self._lock:
            current = self._deployments.get(deployment_id)
            if current is None or current.tenant_id != tenant_id:
                raise KeyError("deployment not found")
            if target not in self._allowed[current.state]:
                raise InvalidTransition(f"cannot transition {current.state} to {target}")
            updated = current.model_copy(update={"state": target})
            self._deployments[deployment_id] = updated
            self._audit_events.append(AuditEventRecord(
                tenant_id=tenant_id,
                event_type="deployment.transitioned", aggregate_type="deployment",
                aggregate_id=deployment_id,
                details={"from": current.state.value, "to": target.value},
            ))
            return updated

    def register_model(self, model: ModelRegistryRecord) -> ModelRegistryRecord:
        key = (model.tenant_id, model.model_id)
        with self._lock:
            if key in self._models:
                raise ValueError("model already registered")
            self._models[key] = model
            return model

    def get_model(self, model_id: str, tenant_id: str = "default") -> ModelRegistryRecord | None:
        with self._lock:
            return self._models.get((tenant_id, model_id))

    def list_models(self, tenant_id: str = "default") -> list[ModelRegistryRecord]:
        with self._lock:
            return sorted(
                (model for (owner, _), model in self._models.items() if owner == tenant_id),
                key=lambda model: model.model_id,
            )

    def update_model(self, model: ModelRegistryRecord) -> ModelRegistryRecord:
        key = (model.tenant_id, model.model_id)
        with self._lock:
            if key not in self._models:
                raise KeyError("model not found")
            self._models[key] = model
            return model

    def list_audit_events(self, limit: int = 100, tenant_id: str = "default") -> list[AuditEventRecord]:
        with self._lock:
            scoped = [event for event in self._audit_events if event.tenant_id == tenant_id]
            return list(reversed(scoped[-limit:]))


registry = InMemoryRegistry()
