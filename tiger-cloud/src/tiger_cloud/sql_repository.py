"""SQLAlchemy-backed durable repository (SQLite for tests, PostgreSQL for deployment)."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import hmac
import json
from contextlib import contextmanager

from sqlalchemy import JSON, DateTime, ForeignKey, String, create_engine, func, select, text, PrimaryKeyConstraint
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from sqlalchemy import UniqueConstraint

from tiger_cloud.domain import AuditEventRecord, DeploymentRecord, DeploymentState, NodeRecord, ObjectRecord, ServiceRecord
from tiger_cloud.registry import InvalidTransition
from tiger_cloud.quotas import check_deployment_quota, check_service_quota, check_storage_quota


class Base(DeclarativeBase):
    pass



class ObjectRow(Base):
    __tablename__ = "cloud_objects"
    __table_args__ = (PrimaryKeyConstraint("tenant_id", "object_name", "revision", name="pk_cloud_objects"),)

    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False)
    object_name: Mapped[str] = mapped_column(String(512), nullable=False)
    revision: Mapped[str] = mapped_column(String(128), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(nullable=False)
    content_type: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class NodeRow(Base):
    __tablename__ = "cloud_nodes"

    node_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    hostname: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    cpu_cores: Mapped[int] = mapped_column(nullable=False, default=0)
    memory_mb: Mapped[int] = mapped_column(nullable=False, default=0)
    gpu_count: Mapped[int] = mapped_column(nullable=False, default=0)
    gpu_memory_mb: Mapped[int] = mapped_column(nullable=False, default=0)
    labels: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    agent_token_hash: Mapped[str | None] = mapped_column(String(64))
    registered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_heartbeat: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ServiceRow(Base):
    __tablename__ = "cloud_services"

    service_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    endpoint: Mapped[str | None] = mapped_column(String(2048))
    status: Mapped[str] = mapped_column(String(64), nullable=False, default="unknown")
    labels: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    last_heartbeat: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class DeploymentRow(Base):
    __tablename__ = "cloud_deployments"

    deployment_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    service_id: Mapped[str] = mapped_column(
        ForeignKey("cloud_services.service_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    revision: Mapped[str | None] = mapped_column(String(128))
    message: Mapped[str | None] = mapped_column(String(2048))


class AuditEventRow(Base):
    __tablename__ = "cloud_audit_events"
    __table_args__ = (UniqueConstraint("tenant_id", "event_sequence", name="uq_cloud_audit_tenant_sequence"),)

    event_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(128), nullable=False)
    aggregate_type: Mapped[str] = mapped_column(String(64), nullable=False)
    aggregate_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    previous_hash: Mapped[str | None] = mapped_column(String(64))
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    event_sequence: Mapped[int] = mapped_column(nullable=False)


class SqlAlchemyRepository:
    """Durable implementation; use a PostgreSQL URL for multi-instance deployments."""

    _allowed = {
        DeploymentState.REQUESTED: {DeploymentState.VALIDATING, DeploymentState.FAILED},
        DeploymentState.VALIDATING: {DeploymentState.BUILDING, DeploymentState.FAILED},
        DeploymentState.BUILDING: {DeploymentState.DEPLOYING, DeploymentState.FAILED},
        DeploymentState.DEPLOYING: {DeploymentState.HEALTHY, DeploymentState.FAILED},
        DeploymentState.HEALTHY: {DeploymentState.ROLLED_BACK},
        DeploymentState.FAILED: set(),
        DeploymentState.ROLLED_BACK: set(),
    }

    def __init__(self, database_url: str, *, create_schema: bool = False) -> None:
        if not database_url:
            raise ValueError("database_url is required")
        kwargs = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
        self.engine = create_engine(database_url, pool_pre_ping=True, connect_args=kwargs)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)
        if create_schema:
            Base.metadata.create_all(self.engine)

    @contextmanager
    def _tenant_transaction(self, tenant_id: str):
        with self.sessions.begin() as session:
            if self.engine.dialect.name == "postgresql":
                session.execute(text("SELECT set_config('app.tenant_id', :tenant_id, true)"), {"tenant_id": tenant_id})
                session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:tenant_id))"), {"tenant_id": tenant_id})
            yield session

    @contextmanager
    def _tenant_session(self, tenant_id: str):
        with self.sessions() as session:
            if self.engine.dialect.name == "postgresql":
                session.execute(text("SELECT set_config('app.tenant_id', :tenant_id, true)"), {"tenant_id": tenant_id})
            yield session

    def check_ready(self) -> bool:
        try:
            with self.engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            return True
        except Exception:
            return False



    @staticmethod
    def _object(row: ObjectRow) -> ObjectRecord:
        return ObjectRecord(
            tenant_id=row.tenant_id, object_name=row.object_name,
            revision=row.revision, sha256=row.sha256, size_bytes=row.size_bytes,
            content_type=row.content_type, created_at=row.created_at,
        )

    def register_object(self, record: ObjectRecord, tenant_id: str = "default") -> ObjectRecord:
        try:
            with self._tenant_transaction(tenant_id) as session:
                current_bytes = session.scalar(
                    select(func.coalesce(func.sum(ObjectRow.size_bytes), 0))
                    .where(ObjectRow.tenant_id == tenant_id)
                ) or 0
                check_storage_quota(tenant_id, current_bytes, record.size_bytes)
                stored = record.model_copy(update={"tenant_id": tenant_id})
                session.add(ObjectRow(**stored.model_dump()))
                self._append_audit(session, AuditEventRecord(
                    event_type="object.stored", aggregate_type="object",
                    aggregate_id=f"{stored.object_name}@{stored.revision}", tenant_id=tenant_id,
                    details={"sha256": stored.sha256, "size_bytes": str(stored.size_bytes)},
                ))
                session.flush()
        except IntegrityError as exc:
            raise ValueError("object revision already exists") from exc
        return stored

    def get_object_record(self, object_name: str, revision: str, tenant_id: str = "default") -> ObjectRecord | None:
        with self._tenant_session(tenant_id) as session:
            row = session.get(ObjectRow, (tenant_id, object_name, revision))
            return self._object(row) if row else None

    def delete_object_record(self, object_name: str, revision: str, tenant_id: str = "default") -> None:
        with self._tenant_transaction(tenant_id) as session:
            row = session.get(ObjectRow, (tenant_id, object_name, revision))
            if row is None:
                raise KeyError("object not found")
            session.delete(row)
            self._append_audit(session, AuditEventRecord(
                event_type="object.deleted", aggregate_type="object",
                aggregate_id=f"{object_name}@{revision}", tenant_id=tenant_id,
            ))

    @staticmethod
    def _node(row: NodeRow, *, stale_after_seconds: int = 90) -> NodeRecord:
        from datetime import datetime, timezone
        heartbeat = row.last_heartbeat
        if heartbeat is not None and heartbeat.tzinfo is None:
            heartbeat = heartbeat.replace(tzinfo=timezone.utc)
        stale = heartbeat is not None and (
            datetime.now(timezone.utc) - heartbeat
        ).total_seconds() > stale_after_seconds
        status = "stale" if stale and row.status == "online" else row.status
        return NodeRecord(
            tenant_id=row.tenant_id, node_id=row.node_id, hostname=row.hostname,
            status=status, cpu_cores=row.cpu_cores, memory_mb=row.memory_mb,
            gpu_count=row.gpu_count, gpu_memory_mb=row.gpu_memory_mb,
            labels=row.labels, agent_token_hash=row.agent_token_hash, registered_at=row.registered_at,
            last_heartbeat=heartbeat,
        )

    def register_node(self, node: NodeRecord, tenant_id: str = "default") -> NodeRecord:
        try:
            with self._tenant_transaction(tenant_id) as session:
                from datetime import datetime, timezone
                node = node.model_copy(update={
                    "tenant_id": tenant_id,
                    "last_heartbeat": node.last_heartbeat or datetime.now(timezone.utc),
                })
                session.add(NodeRow(**node.model_dump()))
                self._append_audit(session, AuditEventRecord(
                    event_type="node.registered", aggregate_type="node",
                    aggregate_id=node.node_id, tenant_id=tenant_id,
                    details={"hostname": node.hostname},
                ))
                session.flush()
        except IntegrityError as exc:
            raise ValueError("node already exists") from exc
        return node

    def list_nodes(self, tenant_id: str = "default", stale_after_seconds: int = 90) -> list[NodeRecord]:
        with self._tenant_session(tenant_id) as session:
            rows = session.scalars(
                select(NodeRow).where(NodeRow.tenant_id == tenant_id).order_by(NodeRow.node_id)
            ).all()
            return [self._node(row, stale_after_seconds=stale_after_seconds) for row in rows]

    def heartbeat_node(self, node_id: str, occurred_at: datetime, tenant_id: str = "default", agent_token: str | None = None) -> NodeRecord:
        with self._tenant_transaction(tenant_id) as session:
            row = session.scalar(select(NodeRow).where(
                NodeRow.node_id == node_id, NodeRow.tenant_id == tenant_id
            ))
            if row is None:
                raise KeyError("node not found")
            if row.agent_token_hash:
                supplied_hash = hashlib.sha256((agent_token or "").encode("utf-8")).hexdigest()
                if not agent_token or not hmac.compare_digest(supplied_hash, row.agent_token_hash):
                    raise KeyError("node not found")
            row.last_heartbeat = occurred_at
            row.status = "online"
            self._append_audit(session, AuditEventRecord(
                event_type="node.heartbeat", aggregate_type="node",
                aggregate_id=node_id, tenant_id=tenant_id, occurred_at=occurred_at,
            ))
            session.flush()
            return self._node(row)

    @staticmethod
    def _service(row: ServiceRow) -> ServiceRecord:
        return ServiceRecord(
            tenant_id=row.tenant_id,
            service_id=row.service_id,
            name=row.name,
            endpoint=row.endpoint,
            status=row.status,
            labels=row.labels,
            last_heartbeat=row.last_heartbeat,
        )

    @staticmethod
    def _deployment(row: DeploymentRow) -> DeploymentRecord:
        return DeploymentRecord(
            tenant_id=row.tenant_id,
            deployment_id=row.deployment_id,
            service_id=row.service_id,
            state=row.state,
            revision=row.revision,
            message=row.message,
        )

    @staticmethod
    def _audit(row: AuditEventRow) -> AuditEventRecord:
        return AuditEventRecord(
            tenant_id=row.tenant_id,
            event_id=row.event_id,
            event_type=row.event_type,
            aggregate_type=row.aggregate_type,
            aggregate_id=row.aggregate_id,
            occurred_at=row.occurred_at,
            details=row.details,
            previous_hash=row.previous_hash,
            event_hash=row.event_hash,
            event_sequence=row.event_sequence,
        )

    @staticmethod
    def _audit_hash(event: AuditEventRecord, previous_hash: str | None) -> str:
        payload = {
            "tenant_id": event.tenant_id,
            "event_id": event.event_id,
            "event_type": event.event_type,
            "aggregate_type": event.aggregate_type,
            "aggregate_id": event.aggregate_id,
            "occurred_at": (event.occurred_at.replace(tzinfo=timezone.utc) if event.occurred_at.tzinfo is None else event.occurred_at.astimezone(timezone.utc)).isoformat(),
            "details": event.details,
            "previous_hash": previous_hash,
            "event_sequence": event.event_sequence,
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def _append_audit(self, session, event: AuditEventRecord) -> None:
        latest = session.scalar(
            select(AuditEventRow)
            .where(AuditEventRow.tenant_id == event.tenant_id)
            .order_by(AuditEventRow.event_sequence.desc())
            .limit(1)
        )
        previous_hash = latest.event_hash if latest else None
        sequence = (latest.event_sequence or 0) + 1 if latest else 1
        event = event.model_copy(update={
            "previous_hash": previous_hash,
            "event_sequence": sequence,
        })
        event = event.model_copy(update={"event_hash": self._audit_hash(event, previous_hash)})
        session.add(AuditEventRow(**event.model_dump()))

    def list_audit_events(self, limit: int = 100, tenant_id: str = "default") -> list[AuditEventRecord]:
        with self._tenant_session(tenant_id) as session:
            rows = session.scalars(
                select(AuditEventRow).where(AuditEventRow.tenant_id == tenant_id)
                .order_by(AuditEventRow.event_sequence.desc())
                .limit(limit)
            ).all()
            return [self._audit(row) for row in rows]

    def verify_audit_chain(self, tenant_id: str = "default") -> bool:
        with self._tenant_session(tenant_id) as session:
            rows = session.scalars(
                select(AuditEventRow).where(AuditEventRow.tenant_id == tenant_id)
                .order_by(AuditEventRow.event_sequence)
            ).all()
            previous_hash = None
            for row in rows:
                event = self._audit(row)
                if event.previous_hash != previous_hash:
                    return False
                if not event.event_hash or not __import__("hmac").compare_digest(
                    event.event_hash, self._audit_hash(event, previous_hash)
                ):
                    return False
                previous_hash = event.event_hash
            return True

    def register_service(self, service: ServiceRecord, tenant_id: str = "default") -> ServiceRecord:
        try:
            with self._tenant_transaction(tenant_id) as session:
                current_count = session.scalar(select(func.count()).select_from(ServiceRow).where(ServiceRow.tenant_id == tenant_id))
                check_service_quota(tenant_id, current_count or 0)
                service = service.model_copy(update={"tenant_id": tenant_id})
                session.add(ServiceRow(**service.model_dump()))
                self._append_audit(
                    session,
                    AuditEventRecord(
                        event_type="service.registered",
                        aggregate_type="service",
                        aggregate_id=service.service_id, tenant_id=tenant_id,
                        details={"name": service.name},
                    ),
                )
                session.flush()
        except IntegrityError as exc:
            raise ValueError("service already exists") from exc
        return service

    def update_service(self, service_id: str, service: ServiceRecord, tenant_id: str = "default") -> ServiceRecord:
        with self._tenant_transaction(tenant_id) as session:
            row = session.scalar(select(ServiceRow).where(ServiceRow.service_id == service_id, ServiceRow.tenant_id == tenant_id))
            if row is None:
                raise KeyError("service not found")
            if row.status == "retired":
                raise ValueError("retired service cannot be updated")
            row.name = service.name
            row.endpoint = service.endpoint
            row.labels = service.labels
            event = AuditEventRecord(event_type="service.updated", aggregate_type="service", aggregate_id=service_id, tenant_id=tenant_id, details={"name": service.name})
            self._append_audit(session, event)
            session.flush()
            return self._service(row)

    def heartbeat_service(self, service_id: str, occurred_at: datetime, tenant_id: str = "default") -> ServiceRecord:
        with self._tenant_transaction(tenant_id) as session:
            row = session.scalar(select(ServiceRow).where(ServiceRow.service_id == service_id, ServiceRow.tenant_id == tenant_id))
            if row is None or row.status == "retired":
                raise KeyError("active service not found")
            row.last_heartbeat = occurred_at
            self._append_audit(session, AuditEventRecord(
                event_type="service.heartbeat", aggregate_type="service", aggregate_id=service_id, tenant_id=tenant_id,
                occurred_at=occurred_at,
            ))
            session.flush()
            return self._service(row)

    def retire_service(self, service_id: str, tenant_id: str = "default"):
        with self._tenant_transaction(tenant_id) as session:
            row = session.scalar(select(ServiceRow).where(ServiceRow.service_id == service_id, ServiceRow.tenant_id == tenant_id))
            if row is None:
                raise KeyError("service not found")
            if row.status != "retired":
                row.status = "retired"
                self._append_audit(session, AuditEventRecord(event_type="service.retired", aggregate_type="service", aggregate_id=service_id, tenant_id=tenant_id))
            session.flush()
            return self._service(row)

    def list_services(self, tenant_id: str = "default") -> list[ServiceRecord]:
        with self._tenant_session(tenant_id) as session:
            rows = session.scalars(select(ServiceRow).where(ServiceRow.tenant_id == tenant_id).order_by(ServiceRow.service_id)).all()
            return [self._service(row) for row in rows]

    def create_deployment(self, deployment: DeploymentRecord, tenant_id: str = "default") -> DeploymentRecord:
        try:
            with self._tenant_transaction(tenant_id) as session:
                if self.engine.dialect.name == "postgresql":
                    session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:tenant_id))"), {"tenant_id": tenant_id})
                deployment = deployment.model_copy(update={"tenant_id": tenant_id})
                service = session.scalar(select(ServiceRow).where(ServiceRow.service_id == deployment.service_id, ServiceRow.tenant_id == tenant_id))
                if service is None or service.status == "retired":
                    raise KeyError("active service not found")
                total_count = session.scalar(select(func.count()).select_from(DeploymentRow).where(DeploymentRow.tenant_id == tenant_id)) or 0
                active_count = session.scalar(select(func.count()).select_from(DeploymentRow).where(
                    DeploymentRow.tenant_id == tenant_id,
                    DeploymentRow.state.notin_([DeploymentState.FAILED.value, DeploymentState.ROLLED_BACK.value]),
                )) or 0
                check_deployment_quota(tenant_id, total_count, active_count)
                session.add(DeploymentRow(**deployment.model_dump(mode="json")))
                self._append_audit(
                    session,
                    AuditEventRecord(
                        event_type="deployment.created",
                        aggregate_type="deployment",
                        aggregate_id=deployment.deployment_id, tenant_id=tenant_id,
                        details={"service_id": deployment.service_id},
                    ),
                )
                session.flush()
        except IntegrityError as exc:
            raise ValueError("deployment already exists") from exc
        return deployment

    def get_deployment(self, deployment_id: str, tenant_id: str = "default") -> DeploymentRecord | None:
        with self._tenant_session(tenant_id) as session:
            row = session.scalar(select(DeploymentRow).where(DeploymentRow.deployment_id == deployment_id, DeploymentRow.tenant_id == tenant_id))
            return self._deployment(row) if row else None

    def transition(self, deployment_id: str, target: DeploymentState, tenant_id: str = "default") -> DeploymentRecord:
        with self._tenant_transaction(tenant_id) as session:
            statement = (
                select(DeploymentRow)
                .where(DeploymentRow.deployment_id == deployment_id, DeploymentRow.tenant_id == tenant_id)
                .with_for_update()
            )
            row = session.scalar(statement)
            if row is None:
                raise KeyError("deployment not found")
            current = DeploymentState(row.state)
            if target not in self._allowed[current]:
                raise InvalidTransition(f"cannot transition {current} to {target}")
            row.state = target.value
            self._append_audit(
                session,
                AuditEventRecord(
                    event_type="deployment.transitioned",
                    aggregate_type="deployment",
                    aggregate_id=deployment_id, tenant_id=tenant_id,
                    details={"from": current.value, "to": target.value},
                ),
            )
            session.flush()
            return self._deployment(row)

    def close(self) -> None:
        self.engine.dispose()
