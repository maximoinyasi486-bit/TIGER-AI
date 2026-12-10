"""SQLAlchemy-backed durable repository (SQLite for tests, PostgreSQL for deployment)."""
from __future__ import annotations

from sqlalchemy import JSON, DateTime, ForeignKey, String, create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from tiger_cloud.domain import AuditEventRecord, DeploymentRecord, DeploymentState, ServiceRecord
from tiger_cloud.registry import InvalidTransition


class Base(DeclarativeBase):
    pass


class ServiceRow(Base):
    __tablename__ = "cloud_services"
    service_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    endpoint: Mapped[str | None] = mapped_column(String(2048))
    status: Mapped[str] = mapped_column(String(64), nullable=False, default="unknown")
    labels: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class DeploymentRow(Base):
    __tablename__ = "cloud_deployments"
    deployment_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    service_id: Mapped[str] = mapped_column(ForeignKey("cloud_services.service_id", ondelete="RESTRICT"), nullable=False, index=True)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    revision: Mapped[str | None] = mapped_column(String(128))
    message: Mapped[str | None] = mapped_column(String(2048))


class AuditEventRow(Base):\n    __tablename__ = "cloud_audit_events"\n    event_id: Mapped[str] = mapped_column(String(64), primary_key=True)\n    event_type: Mapped[str] = mapped_column(String(128), nullable=False)\n    aggregate_type: Mapped[str] = mapped_column(String(64), nullable=False)\n    aggregate_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)\n    occurred_at: Mapped[object] = mapped_column(DateTime(timezone=True), nullable=False)\n    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)\n\n\nclass SqlAlchemyRepository:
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

    @staticmethod
    def _service(row: ServiceRow) -> ServiceRecord:
        return ServiceRecord(service_id=row.service_id, name=row.name, endpoint=row.endpoint, status=row.status, labels=row.labels)

    @staticmethod
    def _deployment(row: DeploymentRow) -> DeploymentRecord:
        return DeploymentRecord(deployment_id=row.deployment_id, service_id=row.service_id, state=row.state, revision=row.revision, message=row.message)

    def register_service(self, service: ServiceRecord) -> ServiceRecord:
        try:
            with self.sessions.begin() as session:
                session.add(ServiceRow(**service.model_dump()))
                session.flush()
        except IntegrityError as exc:
            raise ValueError("service already exists") from exc
        return service

    def list_services(self) -> list[ServiceRecord]:
        with self.sessions() as session:
            rows = session.scalars(select(ServiceRow).order_by(ServiceRow.service_id)).all()
            return [self._service(row) for row in rows]

    def create_deployment(self, deployment: DeploymentRecord) -> DeploymentRecord:
        try:
            with self.sessions.begin() as session:
                if session.get(ServiceRow, deployment.service_id) is None:
                    raise KeyError("service not found")
                session.add(DeploymentRow(**deployment.model_dump(mode="json")))
                session.flush()
        except IntegrityError as exc:
            raise ValueError("deployment already exists") from exc
        return deployment

    def get_deployment(self, deployment_id: str) -> DeploymentRecord | None:
        with self.sessions() as session:
            row = session.get(DeploymentRow, deployment_id)
            return self._deployment(row) if row else None

    def transition(self, deployment_id: str, target: DeploymentState) -> DeploymentRecord:
        with self.sessions.begin() as session:
            statement = select(DeploymentRow).where(DeploymentRow.deployment_id == deployment_id).with_for_update()
            row = session.scalar(statement)
            if row is None:
                raise KeyError("deployment not found")
            current = DeploymentState(row.state)
            if target not in self._allowed[current]:
                raise InvalidTransition(f"cannot transition {current} to {target}")
            row.state = target.value
            session.flush()
            return self._deployment(row)

    def close(self) -> None:
        self.engine.dispose()
