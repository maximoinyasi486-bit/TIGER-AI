"""SQLAlchemy-backed tenant-scoped durable repository."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String, create_engine, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from tiger_cloud.domain import AuditEventRecord, DeploymentRecord, DeploymentState, ServiceRecord
from tiger_cloud.registry import InvalidTransition


class Base(DeclarativeBase):
    pass


class ServiceRow(Base):
    __tablename__ = "cloud_services"

    service_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True, default="default")
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    endpoint: Mapped[str | None] = mapped_column(String(2048))
    status: Mapped[str] = mapped_column(String(64), nullable=False, default="unknown")
    labels: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class DeploymentRow(Base):
    __tablename__ = "cloud_deployments"

    deployment_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True, default="default")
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

    event_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True, default="default")
    event_type: Mapped[str] = mapped_column(String(128), nullable=False)
    aggregate_type: Mapped[str] = mapped_column(String(64), nullable=False)
    aggregate_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class SqlAlchemyRepository:
    """Durable implementation; every read and mutation is scoped to one tenant."""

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

    @staticmethod
    def _set_tenant(session, tenant_id: str) -> None:
        # PostgreSQL RLS policies read this transaction-local value. Explicit
        # tenant predicates remain in place as defense in depth and for SQLite.
        if session.get_bind().dialect.name == "postgresql":
            session.execute(text("SELECT set_config('app.tenant_id', :tenant_id, true)"), {"tenant_id": tenant_id})

    @staticmethod
    def _service(row: ServiceRow) -> ServiceRecord:
        return ServiceRecord(service_id=row.service_id, tenant_id=row.tenant_id, name=row.name,
                             endpoint=row.endpoint, status=row.status, labels=row.labels)

    @staticmethod
    def _deployment(row: DeploymentRow) -> DeploymentRecord:
        return DeploymentRecord(deployment_id=row.deployment_id, tenant_id=row.tenant_id,
                                service_id=row.service_id, state=row.state,
                                revision=row.revision, message=row.message)

    @staticmethod
    def _audit(row: AuditEventRow) -> AuditEventRecord:
        return AuditEventRecord(event_id=row.event_id, tenant_id=row.tenant_id,
                                event_type=row.event_type, aggregate_type=row.aggregate_type,
                                aggregate_id=row.aggregate_id, occurred_at=row.occurred_at,
                                details=row.details)

    @staticmethod
    def _append_audit(session, event: AuditEventRecord) -> None:
        session.add(AuditEventRow(**event.model_dump()))

    def list_audit_events(self, limit: int = 100, tenant_id: str = "default") -> list[AuditEventRecord]:
        with self.sessions() as session:
            self._set_tenant(session, tenant_id)
            rows = session.scalars(
                select(AuditEventRow).where(AuditEventRow.tenant_id == tenant_id)
                .order_by(AuditEventRow.occurred_at.desc(), AuditEventRow.event_id.desc())
                .limit(limit)
            ).all()
            return [self._audit(row) for row in rows]

    def register_service(self, service: ServiceRecord) -> ServiceRecord:
        try:
            with self.sessions.begin() as session:
                self._set_tenant(session, service.tenant_id)
                session.add(ServiceRow(**service.model_dump()))
                self._append_audit(session, AuditEventRecord(
                    tenant_id=service.tenant_id, event_type="service.registered",
                    aggregate_type="service", aggregate_id=service.service_id,
                    details={"name": service.name},
                ))
                session.flush()
        except IntegrityError as exc:
            raise ValueError("service already exists") from exc
        return service

    def list_services(self, tenant_id: str = "default") -> list[ServiceRecord]:
        with self.sessions() as session:
            self._set_tenant(session, tenant_id)
            rows = session.scalars(
                select(ServiceRow).where(ServiceRow.tenant_id == tenant_id).order_by(ServiceRow.service_id)
            ).all()
            return [self._service(row) for row in rows]

    def create_deployment(self, deployment: DeploymentRecord) -> DeploymentRecord:
        try:
            with self.sessions.begin() as session:
                self._set_tenant(session, deployment.tenant_id)
                service = session.scalar(select(ServiceRow).where(
                    ServiceRow.service_id == deployment.service_id,
                    ServiceRow.tenant_id == deployment.tenant_id,
                ))
                if service is None:
                    raise KeyError("service not found")
                session.add(DeploymentRow(**deployment.model_dump(mode="json")))
                self._append_audit(session, AuditEventRecord(
                    tenant_id=deployment.tenant_id, event_type="deployment.created",
                    aggregate_type="deployment", aggregate_id=deployment.deployment_id,
                    details={"service_id": deployment.service_id},
                ))
                session.flush()
        except IntegrityError as exc:
            raise ValueError("deployment already exists") from exc
        return deployment

    def get_deployment(self, deployment_id: str, tenant_id: str = "default") -> DeploymentRecord | None:
        with self.sessions() as session:
            self._set_tenant(session, tenant_id)
            row = session.scalar(select(DeploymentRow).where(
                DeploymentRow.deployment_id == deployment_id,
                DeploymentRow.tenant_id == tenant_id,
            ))
            return self._deployment(row) if row else None

    def transition(self, deployment_id: str, target: DeploymentState, tenant_id: str = "default") -> DeploymentRecord:
        with self.sessions.begin() as session:
            self._set_tenant(session, tenant_id)
            statement = select(DeploymentRow).where(
                DeploymentRow.deployment_id == deployment_id,
                DeploymentRow.tenant_id == tenant_id,
            ).with_for_update()
            row = session.scalar(statement)
            if row is None:
                raise KeyError("deployment not found")
            current = DeploymentState(row.state)
            if target not in self._allowed[current]:
                raise InvalidTransition(f"cannot transition {current} to {target}")
            row.state = target.value
            self._append_audit(session, AuditEventRecord(
                tenant_id=tenant_id, event_type="deployment.transitioned",
                aggregate_type="deployment", aggregate_id=deployment_id,
                details={"from": current.value, "to": target.value},
            ))
            session.flush()
            return self._deployment(row)

    def close(self) -> None:
        self.engine.dispose()
