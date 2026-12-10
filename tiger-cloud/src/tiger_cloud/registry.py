"""Thread-safe in-memory development repository."""
from threading import RLock
import hashlib
import hmac
import json
from datetime import datetime, timezone

from tiger_cloud.domain import AuditEventRecord, DeploymentRecord, DeploymentState, NodeRecord, ObjectRecord, ServiceRecord
from tiger_cloud.repository import CloudRepository
from tiger_cloud.quotas import check_deployment_quota, check_service_quota, check_storage_quota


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
        self._objects: dict[tuple[str, str, str], ObjectRecord] = {}
        self._nodes: dict[str, NodeRecord] = {}
        self._services: dict[str, ServiceRecord] = {}
        self._deployments: dict[str, DeploymentRecord] = {}
        self._audit_events: list[AuditEventRecord] = []
        self._lock = RLock()

    @staticmethod
    def _audit_hash(event: AuditEventRecord, previous_hash: str | None) -> str:
        payload = {
            "tenant_id": event.tenant_id,
            "event_id": event.event_id,
            "event_type": event.event_type,
            "aggregate_type": event.aggregate_type,
            "aggregate_id": event.aggregate_id,
            "occurred_at": (event.occurred_at.replace(tzinfo=timezone.utc) if event.occurred_at.tzinfo is None else event.occurred_at.astimezone(timezone.utc)).isoformat(),
            "event_sequence": event.event_sequence,
            "details": event.details,
            "previous_hash": previous_hash,
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def _append_audit(self, event: AuditEventRecord) -> None:
        latest = next(
            (item for item in reversed(self._audit_events) if item.tenant_id == event.tenant_id),
            None,
        )
        previous = latest.event_hash if latest else None
        sequence = (latest.event_sequence or 0) + 1 if latest else 1
        event = event.model_copy(update={"previous_hash": previous, "event_sequence": sequence})
        self._audit_events.append(event.model_copy(update={
            "event_hash": self._audit_hash(event, previous),
        }))

    def verify_audit_chain(self, tenant_id: str = "default") -> bool:
        with self._lock:
            previous = None
            for event in (item for item in self._audit_events if item.tenant_id == tenant_id):
                if event.previous_hash != previous or not event.event_hash:
                    return False
                if event.event_hash != self._audit_hash(event, previous):
                    return False
                previous = event.event_hash
            return True

    def check_ready(self) -> bool:
        return True



    def register_object(self, record: ObjectRecord, tenant_id: str = "default") -> ObjectRecord:
        with self._lock:
            key = (tenant_id, record.object_name, record.revision)
            if key in self._objects:
                raise ValueError("object revision already exists")
            current_bytes = sum(item.size_bytes for item in self._objects.values() if item.tenant_id == tenant_id)
            check_storage_quota(tenant_id, current_bytes, record.size_bytes)
            stored = record.model_copy(update={"tenant_id": tenant_id})
            self._objects[key] = stored
            self._append_audit(AuditEventRecord(
                event_type="object.stored", aggregate_type="object",
                aggregate_id=f"{record.object_name}@{record.revision}", tenant_id=tenant_id,
                details={"sha256": record.sha256, "size_bytes": str(record.size_bytes)},
            ))
            return stored

    def get_object_record(self, object_name: str, revision: str, tenant_id: str = "default") -> ObjectRecord | None:
        with self._lock:
            return self._objects.get((tenant_id, object_name, revision))

    def delete_object_record(self, object_name: str, revision: str, tenant_id: str = "default") -> None:
        with self._lock:
            key = (tenant_id, object_name, revision)
            record = self._objects.pop(key, None)
            if record is None:
                raise KeyError("object not found")
            self._append_audit(AuditEventRecord(
                event_type="object.deleted", aggregate_type="object",
                aggregate_id=f"{object_name}@{revision}", tenant_id=tenant_id,
            ))

    def register_node(self, node: NodeRecord, tenant_id: str = "default") -> NodeRecord:
        with self._lock:
            if node.node_id in self._nodes:
                raise ValueError("node already exists")
            node = node.model_copy(update={
                "tenant_id": tenant_id,
                "last_heartbeat": node.last_heartbeat or datetime.now(timezone.utc),
            })
            self._nodes[node.node_id] = node
            self._append_audit(AuditEventRecord(
                event_type="node.registered", aggregate_type="node",
                aggregate_id=node.node_id, tenant_id=tenant_id,
                details={"hostname": node.hostname},
            ))
            return node

    def list_nodes(self, tenant_id: str = "default", stale_after_seconds: int = 90) -> list[NodeRecord]:
        now = datetime.now(timezone.utc)
        with self._lock:
            result = []
            for node in self._nodes.values():
                if node.tenant_id != tenant_id:
                    continue
                stale = node.last_heartbeat is not None and (now - node.last_heartbeat).total_seconds() > stale_after_seconds
                result.append(node.model_copy(update={"status": "stale" if stale and node.status == "online" else node.status}))
            return result

    def heartbeat_node(self, node_id: str, occurred_at: datetime, tenant_id: str = "default", agent_token: str | None = None) -> NodeRecord:
        with self._lock:
            current = self._nodes.get(node_id)
            if current is None or current.tenant_id != tenant_id:
                raise KeyError("node not found")
            if current.agent_token_hash:
                supplied_hash = hashlib.sha256((agent_token or "").encode("utf-8")).hexdigest()
                if not agent_token or not hmac.compare_digest(supplied_hash, current.agent_token_hash):
                    raise KeyError("node not found")
            updated = current.model_copy(update={"last_heartbeat": occurred_at, "status": "online"})
            self._nodes[node_id] = updated
            self._append_audit(AuditEventRecord(
                event_type="node.heartbeat", aggregate_type="node",
                aggregate_id=node_id, tenant_id=tenant_id, occurred_at=occurred_at,
            ))
            return updated

    def register_service(self, service: ServiceRecord, tenant_id: str = "default") -> ServiceRecord:
        with self._lock:
            service = service.model_copy(update={"tenant_id": tenant_id})
            if service.service_id in self._services:
                raise ValueError("service already exists")
            current_count = sum(1 for item in self._services.values() if item.tenant_id == tenant_id)
            check_service_quota(tenant_id, current_count)
            self._services[service.service_id] = service
            self._append_audit(AuditEventRecord(
                event_type="service.registered", aggregate_type="service",
                aggregate_id=service.service_id, tenant_id=tenant_id, details={"name": service.name},
            ))
            return service

    def update_service(self, service_id: str, service: ServiceRecord, tenant_id: str = "default") -> ServiceRecord:
        with self._lock:
            current = self._services.get(service_id)
            if current is None or current.tenant_id != tenant_id:
                raise KeyError("service not found")
            if current.status == "retired":
                raise ValueError("retired service cannot be updated")
            updated = service.model_copy(update={"service_id": service_id, "tenant_id": tenant_id})
            self._services[service_id] = updated
            self._append_audit(AuditEventRecord(
                event_type="service.updated", aggregate_type="service", aggregate_id=service_id, tenant_id=tenant_id,
                details={"name": updated.name},
            ))
            return updated

    def heartbeat_service(self, service_id: str, occurred_at: datetime, tenant_id: str = "default") -> ServiceRecord:
        with self._lock:
            current = self._services.get(service_id)
            if current is None or current.tenant_id != tenant_id or current.status == "retired":
                raise KeyError("active service not found")
            updated = current.model_copy(update={"last_heartbeat": occurred_at})
            self._services[service_id] = updated
            self._append_audit(AuditEventRecord(
                event_type="service.heartbeat", aggregate_type="service", aggregate_id=service_id, tenant_id=tenant_id,
                occurred_at=occurred_at,
            ))
            return updated

    def retire_service(self, service_id: str, tenant_id: str = "default"):
        with self._lock:
            current = self._services.get(service_id)
            if current is None or current.tenant_id != tenant_id:
                raise KeyError("service not found")
            if current.status == "retired":
                return current
            updated = current.model_copy(update={"status": "retired"})
            self._services[service_id] = updated
            self._append_audit(AuditEventRecord(
                event_type="service.retired", aggregate_type="service", aggregate_id=service_id, tenant_id=tenant_id,
            ))
            return updated

    def list_services(self, tenant_id: str = "default") -> list[ServiceRecord]:
        with self._lock:
            return [item for item in self._services.values() if item.tenant_id == tenant_id]

    def create_deployment(self, deployment: DeploymentRecord, tenant_id: str = "default") -> DeploymentRecord:
        with self._lock:
            if deployment.deployment_id in self._deployments:
                raise ValueError("deployment already exists")
            deployment = deployment.model_copy(update={"tenant_id": tenant_id})
            service = self._services.get(deployment.service_id)
            if service is None or service.tenant_id != tenant_id or service.status == "retired":
                raise KeyError("active service not found")
            tenant_deployments = [item for item in self._deployments.values() if item.tenant_id == tenant_id]
            active_count = sum(1 for item in tenant_deployments if item.state not in {DeploymentState.FAILED, DeploymentState.ROLLED_BACK})
            check_deployment_quota(tenant_id, len(tenant_deployments), active_count)
            self._deployments[deployment.deployment_id] = deployment
            self._append_audit(AuditEventRecord(
                event_type="deployment.created", aggregate_type="deployment",
                aggregate_id=deployment.deployment_id, tenant_id=tenant_id, details={"service_id": deployment.service_id},
            ))
            return deployment

    def get_deployment(self, deployment_id: str, tenant_id: str = "default") -> DeploymentRecord | None:
        with self._lock:
            deployment = self._deployments.get(deployment_id)
            return deployment if deployment and deployment.tenant_id == tenant_id else None

    def transition(self, deployment_id: str, target: DeploymentState, tenant_id: str = "default") -> DeploymentRecord:
        with self._lock:
            current = self._deployments.get(deployment_id)
            if current is None or current.tenant_id != tenant_id:
                raise KeyError("deployment not found")
            if target not in self._allowed[current.state]:
                raise InvalidTransition(f"cannot transition {current.state} to {target}")
            updated = current.model_copy(update={"state": target})
            self._deployments[deployment_id] = updated
            self._append_audit(AuditEventRecord(
                event_type="deployment.transitioned", aggregate_type="deployment",
                aggregate_id=deployment_id, tenant_id=tenant_id,
                details={"from": current.state.value, "to": target.value},
            ))
            return updated

    def list_audit_events(self, limit: int = 100, tenant_id: str = "default") -> list[AuditEventRecord]:
        with self._lock:
            return list(reversed([event for event in self._audit_events if event.tenant_id == tenant_id][-limit:]))


registry = InMemoryRegistry()
