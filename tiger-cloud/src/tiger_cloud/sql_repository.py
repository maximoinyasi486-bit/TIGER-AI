"""SQLAlchemy-backed tenant-scoped durable repository."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib

from sqlalchemy import JSON, BigInteger, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, String, Text, UniqueConstraint, and_, create_engine, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from tiger_cloud.domain import AuditEventRecord, DeploymentJobRecord, DeploymentJobState, DeploymentRecord, DeploymentState, ModelRegistryRecord, ServiceRecord
from tiger_cloud.registry import InvalidTransition
from tiger_cloud.host_capacity import HostCapacityReport, ModelPlacementRequest, PlacementDecision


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
    __table_args__ = (UniqueConstraint("deployment_id", "tenant_id", name="uq_cloud_deployments_id_tenant"),)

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


class DeploymentJobRow(Base):
    __tablename__ = "cloud_deployment_jobs"
    __table_args__ = (
        UniqueConstraint("job_id", "tenant_id", name="uq_cloud_deployment_jobs_id_tenant"),
        ForeignKeyConstraint(
            ["deployment_id", "tenant_id"],
            ["cloud_deployments.deployment_id", "cloud_deployments.tenant_id"],
            ondelete="RESTRICT",
        ),
        Index("ix_cloud_deployment_jobs_claim", "tenant_id", "state", "created_at"),
        Index("ix_cloud_deployment_jobs_lease", "state", "lease_expires_at"),
    )

    job_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    deployment_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    state: Mapped[str] = mapped_column(String(24), nullable=False, default="queued")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    lease_owner: Mapped[str | None] = mapped_column(String(128))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    result: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AuditEventRow(Base):
    __tablename__ = "cloud_audit_events"

    event_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True, default="default")
    event_type: Mapped[str] = mapped_column(String(128), nullable=False)
    aggregate_type: Mapped[str] = mapped_column(String(64), nullable=False)
    aggregate_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class UserRow(Base):
    __tablename__ = "cloud_users"
    __table_args__ = (
        UniqueConstraint("user_id", "tenant_id", name="uq_cloud_users_id_tenant"),
        UniqueConstraint("tenant_id", "external_subject", name="uq_cloud_users_tenant_subject"),
        UniqueConstraint("tenant_id", "email", name="uq_cloud_users_tenant_email"),
    )

    user_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    external_subject: Mapped[str] = mapped_column(String(256), nullable=False)
    email: Mapped[str | None] = mapped_column(String(320))
    display_name: Mapped[str | None] = mapped_column(String(128))
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="member")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class WorkspaceRow(Base):
    __tablename__ = "cloud_workspaces"
    __table_args__ = (UniqueConstraint("workspace_id", "tenant_id", name="uq_cloud_workspaces_id_tenant"),)

    workspace_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    labels: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class TaskRow(Base):
    __tablename__ = "cloud_tasks"
    __table_args__ = (
        UniqueConstraint("task_id", "tenant_id", name="uq_cloud_tasks_id_tenant"),
        ForeignKeyConstraint(
            ["workspace_id", "tenant_id"],
            ["cloud_workspaces.workspace_id", "cloud_workspaces.tenant_id"],
            ondelete="RESTRICT",
        ),
    )

    task_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    workspace_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    task_type: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    input_data: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    output_data: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class TaskEventRow(Base):
    __tablename__ = "cloud_task_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["task_id", "tenant_id"],
            ["cloud_tasks.task_id", "cloud_tasks.tenant_id"],
            ondelete="RESTRICT",
        ),
    )

    event_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    task_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(128), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CheckpointRow(Base):
    __tablename__ = "cloud_checkpoints"
    __table_args__ = (
        UniqueConstraint("task_id", "sequence", name="uq_cloud_checkpoints_task_sequence"),
        ForeignKeyConstraint(
            ["task_id", "tenant_id"],
            ["cloud_tasks.task_id", "cloud_tasks.tenant_id"],
            ondelete="RESTRICT",
        ),
    )

    checkpoint_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    task_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ApprovalRow(Base):
    __tablename__ = "cloud_approvals"
    __table_args__ = (
        ForeignKeyConstraint(
            ["task_id", "tenant_id"],
            ["cloud_tasks.task_id", "cloud_tasks.tenant_id"],
            ondelete="RESTRICT",
        ),
    )

    approval_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    task_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    request_data: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    decided_by: Mapped[str | None] = mapped_column(String(128))
    decision_note: Mapped[str | None] = mapped_column(String(2048))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ModelRow(Base):
    __tablename__ = "cloud_models"
    __table_args__ = (UniqueConstraint("tenant_id", "public_model_id", name="uq_cloud_models_tenant_public_id"),)

    model_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    public_model_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    model_name: Mapped[str] = mapped_column(String(256), nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    revision: Mapped[str | None] = mapped_column(String(128))
    license: Mapped[str | None] = mapped_column(String(128))
    model_format: Mapped[str] = mapped_column(String(64), nullable=False, default="unknown")
    quantization: Mapped[str | None] = mapped_column(String(64))
    context_length: Mapped[int | None] = mapped_column(Integer)
    checksum_sha256: Mapped[str | None] = mapped_column(String(64))
    required_ram_mb: Mapped[int | None] = mapped_column(Integer)
    required_vram_mb: Mapped[int | None] = mapped_column(Integer)
    capabilities: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="registered")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ModelHostRow(Base):
    __tablename__ = "cloud_model_hosts"
    __table_args__ = (
        UniqueConstraint("node_id", name="uq_cloud_model_hosts_node_global"),
    )

    host_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    node_id: Mapped[str] = mapped_column(String(128), nullable=False)
    credential_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    capacity_report: Mapped[dict | None] = mapped_column(JSON)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ModelReservationRow(Base):
    __tablename__ = "cloud_model_reservations"
    __table_args__ = (
        Index(
            "uq_cloud_model_reservations_active_tenant_model",
            "tenant_id", "model_id", unique=True,
            postgresql_where=text("status = 'active'"),
            sqlite_where=text("status = 'active'"),
        ),
    )

    reservation_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    model_id: Mapped[str] = mapped_column(String(128), nullable=False)
    node_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    required_ram_mb: Mapped[int] = mapped_column(Integer, nullable=False)
    required_vram_mb: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    required_cpu_count: Mapped[int] = mapped_column(Integer, nullable=False)
    required_disk_gb: Mapped[float] = mapped_column(nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DeploymentAttestationRow(Base):
    __tablename__ = "cloud_deployment_attestations"
    __table_args__ = (
        UniqueConstraint("attestation_id", "tenant_id", name="uq_cloud_deployment_attestations_id_tenant"),
        Index("ix_cloud_deployment_attestations_artifact", "tenant_id", "artifact_sha256", "created_at"),
    )

    attestation_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    artifact_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    content_type: Mapped[str] = mapped_column(String(256), nullable=False)
    builder_id: Mapped[str] = mapped_column(String(128), nullable=False)
    source_revision: Mapped[str] = mapped_column(String(256), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    key_id: Mapped[str] = mapped_column(String(64), nullable=False)
    signature: Mapped[str] = mapped_column(String(128), nullable=False)


class StorageUsageRow(Base):
    __tablename__ = "cloud_storage_usage"

    tenant_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    used_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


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
    def _as_utc(value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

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

    @staticmethod
    def _deployment_job(row: DeploymentJobRow) -> DeploymentJobRecord:
        return DeploymentJobRecord(
            job_id=row.job_id, tenant_id=row.tenant_id, deployment_id=row.deployment_id,
            state=row.state, attempt_count=row.attempt_count, max_attempts=row.max_attempts,
            lease_owner=row.lease_owner, lease_expires_at=(SqlAlchemyRepository._as_utc(row.lease_expires_at) if row.lease_expires_at else None),
            payload=row.payload, result=row.result, created_at=row.created_at, updated_at=row.updated_at,
        )

    def enqueue_deployment_job(
        self, *, tenant_id: str, deployment_id: str, job_id: str, now: datetime,
        payload: dict | None = None, max_attempts: int = 3,
    ) -> DeploymentJobRecord:
        if not tenant_id or not job_id or not 1 <= max_attempts <= 10:
            raise ValueError("invalid deployment job request")
        try:
            with self.sessions.begin() as session:
                self._set_tenant(session, tenant_id)
                deployment = session.scalar(select(DeploymentRow).where(
                    DeploymentRow.deployment_id == deployment_id,
                    DeploymentRow.tenant_id == tenant_id,
                ))
                if deployment is None:
                    raise KeyError("deployment not found")
                row = DeploymentJobRow(
                    job_id=job_id, tenant_id=tenant_id, deployment_id=deployment_id,
                    state=DeploymentJobState.QUEUED.value, attempt_count=0,
                    max_attempts=max_attempts, payload=payload or {}, result=None,
                    created_at=now, updated_at=now,
                )
                session.add(row)
                session.flush()
                self._append_audit(session, AuditEventRecord(
                    tenant_id=tenant_id, event_type="deployment.job_queued",
                    aggregate_type="deployment", aggregate_id=deployment_id,
                    details={"job_id": job_id},
                ))
                return self._deployment_job(row)
        except IntegrityError as exc:
            raise ValueError("deployment job already exists or deployment reference is invalid") from exc


    def store_artifact_attestation(self, *, tenant_id: str, attestation: dict) -> dict:
        """Persist immutable tenant-owned attestation metadata; signing keys never enter SQL."""
        required = {"tenant_id", "artifact_sha256", "size_bytes", "content_type",
                    "builder_id", "source_revision", "created_at", "key_id", "signature"}
        if not tenant_id or not isinstance(attestation, dict) or set(attestation) != required:
            raise ValueError("invalid artifact attestation payload")
        if attestation["tenant_id"] != tenant_id:
            raise ValueError("attestation tenant does not match authenticated tenant")
        digest = attestation["artifact_sha256"]
        if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("invalid artifact digest")
        if not isinstance(attestation["size_bytes"], int) or attestation["size_bytes"] < 1:
            raise ValueError("invalid artifact size")
        if not all(isinstance(attestation[k], str) and attestation[k] for k in
                   ("content_type", "builder_id", "source_revision", "created_at", "key_id", "signature")):
            raise ValueError("invalid artifact attestation fields")
        try:
            created_at = datetime.fromisoformat(attestation["created_at"])
        except ValueError as exc:
            raise ValueError("invalid attestation timestamp") from exc
        if created_at.tzinfo is None or created_at.utcoffset() is None:
            raise ValueError("attestation timestamp must include timezone")
        import uuid
        attestation_id = str(uuid.uuid4())
        values = dict(attestation)
        values["created_at"] = created_at
        with self.sessions.begin() as session:
            self._set_tenant(session, tenant_id)
            session.add(DeploymentAttestationRow(attestation_id=attestation_id, **values))
            session.flush()
        return {"attestation_id": attestation_id, **attestation}

    def list_artifact_attestations(self, *, tenant_id: str, artifact_sha256: str,
                                   limit: int = 100) -> list[dict]:
        if not tenant_id or not isinstance(artifact_sha256, str) or len(artifact_sha256) != 64:
            raise ValueError("invalid tenant or artifact digest")
        if not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")
        with self.sessions() as session:
            self._set_tenant(session, tenant_id)
            rows = session.scalars(select(DeploymentAttestationRow).where(
                DeploymentAttestationRow.tenant_id == tenant_id,
                DeploymentAttestationRow.artifact_sha256 == artifact_sha256,
            ).order_by(DeploymentAttestationRow.created_at.desc(),
                       DeploymentAttestationRow.attestation_id.desc()).limit(limit)).all()
            return [{
                "attestation_id": row.attestation_id, "tenant_id": row.tenant_id,
                "artifact_sha256": row.artifact_sha256, "size_bytes": row.size_bytes,
                "content_type": row.content_type, "builder_id": row.builder_id,
                "source_revision": row.source_revision, "created_at": row.created_at.isoformat(),
                "key_id": row.key_id, "signature": row.signature,
            } for row in rows]

    def list_deployment_jobs(self, *, tenant_id: str, limit: int = 100) -> list[DeploymentJobRecord]:
        if not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")
        with self.sessions() as session:
            self._set_tenant(session, tenant_id)
            rows = session.scalars(
                select(DeploymentJobRow).where(DeploymentJobRow.tenant_id == tenant_id)
                .order_by(DeploymentJobRow.created_at.desc(), DeploymentJobRow.job_id.desc())
                .limit(limit)
            ).all()
            return [self._deployment_job(row) for row in rows]

    def claim_next_deployment_job(
        self, *, tenant_id: str, worker_id: str, now: datetime, lease_seconds: int = 60,
    ) -> DeploymentJobRecord | None:
        if not tenant_id or not worker_id or not 10 <= lease_seconds <= 3600:
            raise ValueError("invalid deployment worker claim")
        with self.sessions.begin() as session:
            self._set_tenant(session, tenant_id)
            # Expired jobs that exhausted their retry budget must become terminal;
            # otherwise they remain RUNNING forever and disappear from the queue.
            exhausted = session.scalars(
                select(DeploymentJobRow).where(
                    DeploymentJobRow.tenant_id == tenant_id,
                    DeploymentJobRow.state == DeploymentJobState.RUNNING.value,
                    DeploymentJobRow.lease_expires_at <= self._as_utc(now),
                    DeploymentJobRow.attempt_count >= DeploymentJobRow.max_attempts,
                ).with_for_update(skip_locked=True)
            ).all()
            for expired_job in exhausted:
                expired_job.state = DeploymentJobState.FAILED.value
                expired_job.lease_owner = None
                expired_job.lease_expires_at = None
                expired_job.result = {"error": "worker_lease_expired", "retry_exhausted": True}
                expired_job.updated_at = now

            eligible = or_(
                DeploymentJobRow.state == DeploymentJobState.QUEUED.value,
                and_(
                    DeploymentJobRow.state == DeploymentJobState.RUNNING.value,
                    DeploymentJobRow.lease_expires_at <= self._as_utc(now),
                ),
            )
            row = session.scalar(
                select(DeploymentJobRow)
                .where(
                    DeploymentJobRow.tenant_id == tenant_id,
                    eligible,
                    DeploymentJobRow.attempt_count < DeploymentJobRow.max_attempts,
                )
                .order_by(DeploymentJobRow.created_at, DeploymentJobRow.job_id)
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            if row is None:
                return None
            row.state = DeploymentJobState.RUNNING.value
            row.lease_owner = worker_id
            row.lease_expires_at = self._as_utc(now) + timedelta(seconds=lease_seconds)
            row.attempt_count += 1
            row.updated_at = now
            session.flush()
            return self._deployment_job(row)

    def renew_deployment_job_lease(
        self, *, tenant_id: str, job_id: str, worker_id: str, now: datetime, lease_seconds: int = 60,
    ) -> datetime | None:
        if not 10 <= lease_seconds <= 3600:
            raise ValueError("lease must be between 10 and 3600 seconds")
        with self.sessions.begin() as session:
            self._set_tenant(session, tenant_id)
            row = session.scalar(select(DeploymentJobRow).where(
                DeploymentJobRow.job_id == job_id,
                DeploymentJobRow.tenant_id == tenant_id,
            ).with_for_update())
            if row is None or row.state != DeploymentJobState.RUNNING.value or row.lease_owner != worker_id:
                return None
            if row.lease_expires_at is None or self._as_utc(row.lease_expires_at) <= self._as_utc(now):
                return None
            row.lease_expires_at = self._as_utc(now) + timedelta(seconds=lease_seconds)
            row.updated_at = now
            session.flush()
            return self._as_utc(row.lease_expires_at)

    def finish_deployment_job(
        self, *, tenant_id: str, job_id: str, worker_id: str, success: bool,
        result: dict | None, now: datetime,
    ) -> DeploymentJobRecord | None:
        with self.sessions.begin() as session:
            self._set_tenant(session, tenant_id)
            row = session.scalar(select(DeploymentJobRow).where(
                DeploymentJobRow.job_id == job_id,
                DeploymentJobRow.tenant_id == tenant_id,
            ).with_for_update())
            if row is None or row.state != DeploymentJobState.RUNNING.value or row.lease_owner != worker_id:
                return None
            if row.lease_expires_at is None or self._as_utc(row.lease_expires_at) <= self._as_utc(now):
                return None
            row.result = result
            row.state = (
                DeploymentJobState.SUCCEEDED.value if success
                else DeploymentJobState.QUEUED.value if row.attempt_count < row.max_attempts
                else DeploymentJobState.FAILED.value
            )
            row.lease_owner = None
            row.lease_expires_at = None
            row.updated_at = now
            session.flush()
            return self._deployment_job(row)

    def list_deployments(self, tenant_id: str = "default") -> list[DeploymentRecord]:
        with self.sessions() as session:
            self._set_tenant(session, tenant_id)
            rows = session.scalars(
                select(DeploymentRow).where(DeploymentRow.tenant_id == tenant_id)
                .order_by(DeploymentRow.deployment_id)
            ).all()
            return [self._deployment(row) for row in rows]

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

    @staticmethod
    def _model_storage_id(model_id: str, tenant_id: str) -> str:
        return hashlib.sha256((tenant_id + "\\0" + model_id).encode("utf-8")).hexdigest()

    @staticmethod
    def _model_record(row: ModelRow) -> ModelRegistryRecord:
        return ModelRegistryRecord(
            model_id=row.public_model_id,
            tenant_id=row.tenant_id,
            model_name=row.model_name,
            provider=row.provider, revision=row.revision, license=row.license,
            model_format=row.model_format, quantization=row.quantization,
            context_length=row.context_length, checksum_sha256=row.checksum_sha256,
            required_ram_mb=row.required_ram_mb, required_vram_mb=row.required_vram_mb,
            capabilities=row.capabilities, status=row.status, created_at=row.created_at,
        )

    def register_model(self, model: ModelRegistryRecord) -> ModelRegistryRecord:
        storage_id = self._model_storage_id(model.model_id, model.tenant_id)
        values = model.model_dump()
        values["model_id"] = storage_id
        values["public_model_id"] = model.model_id
        try:
            with self.sessions.begin() as session:
                self._set_tenant(session, model.tenant_id)
                existing = session.get(ModelRow, storage_id)
                if existing is not None:
                    raise ValueError("model already registered")
                session.add(ModelRow(**values))
                session.flush()
        except IntegrityError as exc:
            raise ValueError("model already registered") from exc
        return model

    def get_model(self, model_id: str, tenant_id: str = "default") -> ModelRegistryRecord | None:
        storage_id = self._model_storage_id(model_id, tenant_id)
        with self.sessions() as session:
            self._set_tenant(session, tenant_id)
            row = session.scalar(select(ModelRow).where(
                ModelRow.public_model_id == model_id, ModelRow.tenant_id == tenant_id
            ))
            return self._model_record(row) if row else None

    def list_models(self, tenant_id: str = "default") -> list[ModelRegistryRecord]:
        with self.sessions() as session:
            self._set_tenant(session, tenant_id)
            rows = session.scalars(select(ModelRow).where(
                ModelRow.tenant_id == tenant_id,
                ModelRow.public_model_id.is_not(None),
            ).order_by(ModelRow.model_id)).all()
            return [self._model_record(row) for row in rows]

    def update_model(self, model: ModelRegistryRecord) -> ModelRegistryRecord:
        storage_id = self._model_storage_id(model.model_id, model.tenant_id)
        with self.sessions.begin() as session:
            self._set_tenant(session, model.tenant_id)
            row = session.scalar(select(ModelRow).where(
                ModelRow.model_id == storage_id,
                ModelRow.tenant_id == model.tenant_id,
                ModelRow.public_model_id == model.model_id,
            ).with_for_update())
            if row is None:
                raise KeyError("model not found")
            row.model_name = model.model_name
            row.status = model.status
            session.flush()
        return model

    def register_model_host(
        self, *, host_id: str, tenant_id: str, node_id: str,
        credential_hash: str, created_at: datetime,
    ) -> None:
        """Persist a host credential digest under one tenant; plaintext is never stored."""
        try:
            with self.sessions.begin() as session:
                self._set_tenant(session, tenant_id)
                session.add(ModelHostRow(
                    host_id=host_id, tenant_id=tenant_id, node_id=node_id,
                    credential_hash=credential_hash, status="pending",
                    created_at=created_at,
                ))
                session.flush()
        except IntegrityError as exc:
            raise ValueError("host already registered or credential already assigned") from exc

    def record_model_host_heartbeat(
        self, *, tenant_id: str, credential_hash: str, report: HostCapacityReport,
    ) -> bool:
        """Accept a heartbeat only for an active credential and its bound node."""
        with self.sessions.begin() as session:
            self._set_tenant(session, tenant_id)
            row = session.scalar(select(ModelHostRow).where(
                ModelHostRow.credential_hash == credential_hash,
                ModelHostRow.tenant_id == tenant_id,
                ModelHostRow.status == "active",
            ).with_for_update())
            if row is None or row.node_id != report.node_id:
                return False
            row.capacity_report = report.model_dump(mode="json")
            row.last_seen_at = report.observed_at
            session.flush()
            return True

    def activate_model_host(self, *, host_id: str, tenant_id: str) -> bool:
        with self.sessions.begin() as session:
            self._set_tenant(session, tenant_id)
            row = session.scalar(select(ModelHostRow).where(
                ModelHostRow.host_id == host_id,
                ModelHostRow.tenant_id == tenant_id,
            ).with_for_update())
            if row is None:
                return False
            row.status = "active"
            session.flush()
            return True

    def list_model_hosts(self, *, tenant_id: str) -> list[dict]:
        with self.sessions() as session:
            self._set_tenant(session, tenant_id)
            rows = session.scalars(select(ModelHostRow).where(
                ModelHostRow.tenant_id == tenant_id,
            ).order_by(ModelHostRow.created_at, ModelHostRow.host_id)).all()
            return [{
                "host_id": row.host_id, "node_id": row.node_id,
                "status": row.status, "capacity_report": row.capacity_report,
                "last_seen_at": row.last_seen_at,
            } for row in rows]


    def reserve_model_capacity(
        self, *, reservation_id: str, tenant_id: str, node_id: str,
        request: ModelPlacementRequest, now: datetime,
        heartbeat_ttl_seconds: int = 90, ram_safety_margin: float = 0.15,
        lease_ttl_seconds: int = 300,
    ) -> PlacementDecision:
        """Atomically reserve measured capacity while holding the host row lock.

        PostgreSQL advisory locks serialize the same tenant/model across nodes;
        a host row lock serializes capacity accounting on one node. SQLite is
        for functional tests, not production concurrency guarantees.
        """
        if not 0 <= ram_safety_margin < 1 or heartbeat_ttl_seconds < 1:
            raise ValueError("invalid reservation safety settings")
        if not 30 <= lease_ttl_seconds <= 3600:
            raise ValueError("reservation lease must be between 30 and 3600 seconds")
        with self.sessions.begin() as session:
            self._set_tenant(session, tenant_id)
            if session.get_bind().dialect.name == "postgresql":
                lock_key = int.from_bytes(
                    hashlib.sha256((tenant_id + chr(0) + request.model_id).encode("utf-8")).digest()[:8],
                    "big", signed=True,
                )
                session.execute(
                    text("SELECT pg_advisory_xact_lock(:lock_key)"),
                    {"lock_key": lock_key},
                )
            existing = session.scalar(select(ModelReservationRow).where(
                ModelReservationRow.tenant_id == tenant_id,
                ModelReservationRow.model_id == request.model_id,
                ModelReservationRow.status == "active",
            ).with_for_update())
            if existing is not None:
                expiry = existing.expires_at
                if expiry is not None and self._as_utc(expiry) <= self._as_utc(now):
                    existing.status = "expired"
                    existing.released_at = now
                    session.flush()
                else:
                    return PlacementDecision(accepted=False, reasons=["model already has an active capacity reservation"])
            host = session.scalar(select(ModelHostRow).where(
                ModelHostRow.tenant_id == tenant_id,
                ModelHostRow.node_id == node_id,
                ModelHostRow.status == "active",
            ).with_for_update())
            if host is None or not host.capacity_report or not host.last_seen_at:
                return PlacementDecision(accepted=False, reasons=["host is not active or has no capacity report"])
            observed = host.last_seen_at
            if observed.tzinfo is None:
                observed = observed.replace(tzinfo=timezone.utc)
            age = now.astimezone(timezone.utc) - observed.astimezone(timezone.utc)
            if age.total_seconds() < -30 or age.total_seconds() > heartbeat_ttl_seconds:
                return PlacementDecision(accepted=False, reasons=["host heartbeat is stale or from the future"])
            report = host.capacity_report
            if not report.get("runtime_ready", False):
                return PlacementDecision(accepted=False, reasons=["model runtime is not ready"])
            gpus = report.get("gpus") or []
            if (request.require_gpu or request.required_vram_mb > 0) and not gpus:
                return PlacementDecision(accepted=False, reasons=["GPU required but not detected"])

            reservations = session.scalars(select(ModelReservationRow).where(
                ModelReservationRow.node_id == node_id,
                ModelReservationRow.tenant_id == tenant_id,
                ModelReservationRow.status == "active",
            ).with_for_update()).all()
            active_reservations = []
            for row in reservations:
                if row.expires_at is not None and self._as_utc(row.expires_at) <= self._as_utc(now):
                    row.status = "expired"
                    row.released_at = now
                else:
                    active_reservations.append(row)
            used_ram = sum(row.required_ram_mb for row in active_reservations)
            used_vram = sum(row.required_vram_mb for row in active_reservations)
            used_cpu = sum(row.required_cpu_count for row in active_reservations)
            used_disk = sum(row.required_disk_gb for row in active_reservations)
            safe_ram = int(int(report["ram_available_mb"]) * (1 - ram_safety_margin))
            free_vram = max((int(gpu["vram_free_mb"]) for gpu in gpus), default=0)
            checks = [
                (safe_ram - used_ram - request.required_ram_mb, "insufficient safe RAM headroom"),
                (free_vram - used_vram - request.required_vram_mb, "insufficient free GPU VRAM"),
                (int(report["cpu_count"]) - used_cpu - request.required_cpu_count, "insufficient CPU capacity"),
                (float(report["disk_free_gb"]) - used_disk - request.required_disk_gb, "insufficient persistent disk capacity"),
            ]
            failures = [message for remaining, message in checks if remaining < 0]
            if failures:
                return PlacementDecision(accepted=False, reasons=failures)
            session.add(ModelReservationRow(
                reservation_id=reservation_id, tenant_id=tenant_id,
                model_id=request.model_id, node_id=node_id,
                required_ram_mb=request.required_ram_mb,
                required_vram_mb=request.required_vram_mb,
                required_cpu_count=request.required_cpu_count,
                required_disk_gb=request.required_disk_gb,
                status="active", created_at=now,
                expires_at=now + timedelta(seconds=lease_ttl_seconds),
            ))
            session.flush()
            return PlacementDecision(
                accepted=True, node_id=node_id,
                expires_at=now + timedelta(seconds=lease_ttl_seconds),
                reserved_ram_mb=request.required_ram_mb,
                reserved_vram_mb=request.required_vram_mb,
                reserved_cpu_count=request.required_cpu_count,
                reserved_disk_gb=request.required_disk_gb,
            )

    def reserve_model_capacity_any_host(
        self, *, reservation_id: str, tenant_id: str,
        request: ModelPlacementRequest, now: datetime,
        heartbeat_ttl_seconds: int = 90, ram_safety_margin: float = 0.15,
        lease_ttl_seconds: int = 300,
    ) -> PlacementDecision:
        """Choose the smallest healthy tenant host that can fit the request.

        Candidate discovery is advisory; every actual reservation is rechecked
        under the PostgreSQL model advisory lock and host row lock.
        """
        candidates: list[tuple[float, str]] = []
        rejected: list[str] = []
        for host in self.list_model_hosts(tenant_id=tenant_id):
            node_id = host["node_id"]
            report = host.get("capacity_report")
            last_seen = host.get("last_seen_at")
            if host.get("status") != "active" or not isinstance(report, dict) or last_seen is None:
                rejected.append(f"{node_id}: host is inactive or has no capacity report")
                continue
            age = (self._as_utc(now) - self._as_utc(last_seen)).total_seconds()
            if age < -30 or age > heartbeat_ttl_seconds:
                rejected.append(f"{node_id}: hardware heartbeat is stale")
                continue
            if not report.get("runtime_ready", False):
                rejected.append(f"{node_id}: model runtime is not ready")
                continue
            gpus = report.get("gpus") or []
            free_vram = max((int(gpu["vram_free_mb"]) for gpu in gpus), default=0)
            safe_ram = int(int(report["ram_available_mb"]) * (1 - ram_safety_margin))
            if (request.require_gpu or request.required_vram_mb > 0) and not gpus:
                rejected.append(f"{node_id}: GPU required but not detected")
                continue
            if safe_ram < request.required_ram_mb or free_vram < request.required_vram_mb:
                rejected.append(f"{node_id}: insufficient RAM or per-device VRAM")
                continue
            if int(report["cpu_count"]) < request.required_cpu_count:
                rejected.append(f"{node_id}: insufficient CPU capacity")
                continue
            if float(report["disk_free_gb"]) < request.required_disk_gb:
                rejected.append(f"{node_id}: insufficient persistent disk capacity")
                continue
            score = safe_ram + free_vram + int(report["cpu_count"]) * 1024 + float(report["disk_free_gb"]) * 1024
            candidates.append((score, node_id))

        for _, node_id in sorted(candidates, key=lambda item: (item[0], item[1])):
            decision = self.reserve_model_capacity(
                reservation_id=reservation_id, tenant_id=tenant_id,
                node_id=node_id, request=request, now=now,
                heartbeat_ttl_seconds=heartbeat_ttl_seconds,
                ram_safety_margin=ram_safety_margin,
                lease_ttl_seconds=lease_ttl_seconds,
            )
            if decision.accepted:
                return decision
            rejected.extend(f"{node_id}: {reason}" for reason in decision.reasons)
        return PlacementDecision(
            accepted=False,
            reasons=rejected or ["no healthy model host is registered for this tenant"],
        )

    def release_model_capacity(self, *, tenant_id: str, reservation_id: str, now: datetime) -> bool:
        """Release only the caller tenant's reservation; repeated release is safe."""
        with self.sessions.begin() as session:
            self._set_tenant(session, tenant_id)
            row = session.scalar(select(ModelReservationRow).where(
                ModelReservationRow.tenant_id == tenant_id,
                ModelReservationRow.reservation_id == reservation_id,
                ModelReservationRow.status == "active",
            ).with_for_update())
            if row is None:
                return False
            row.status = "released"
            row.released_at = now
            session.flush()
            return True

    def renew_model_capacity(
        self, *, tenant_id: str, reservation_id: str, now: datetime,
        lease_ttl_seconds: int = 300,
    ) -> datetime | None:
        """Renew an unexpired tenant reservation; expired leases cannot be revived."""
        if not 30 <= lease_ttl_seconds <= 3600:
            raise ValueError("reservation lease must be between 30 and 3600 seconds")
        with self.sessions.begin() as session:
            self._set_tenant(session, tenant_id)
            row = session.scalar(select(ModelReservationRow).where(
                ModelReservationRow.tenant_id == tenant_id,
                ModelReservationRow.reservation_id == reservation_id,
                ModelReservationRow.status == "active",
            ).with_for_update())
            if row is None:
                return None
            if row.expires_at is not None and self._as_utc(row.expires_at) <= self._as_utc(now):
                row.status = "expired"
                row.released_at = now
                session.flush()
                return None
            row.expires_at = now + timedelta(seconds=lease_ttl_seconds)
            session.flush()
            return row.expires_at

    def expire_model_reservations(self, *, tenant_id: str, now: datetime) -> int:
        """Expire stale leases for one tenant without crossing the RLS boundary."""
        with self.sessions.begin() as session:
            self._set_tenant(session, tenant_id)
            rows = session.scalars(select(ModelReservationRow).where(
                ModelReservationRow.tenant_id == tenant_id,
                ModelReservationRow.status == "active",
                ModelReservationRow.expires_at.is_not(None),
            ).with_for_update(skip_locked=True)).all()
            expired = 0
            for row in rows:
                if self._as_utc(row.expires_at) <= self._as_utc(now):
                    row.status = "expired"
                    row.released_at = now
                    expired += 1
            session.flush()
            return expired

    def list_model_reservations(self, *, tenant_id: str) -> list[dict]:
        with self.sessions() as session:
            self._set_tenant(session, tenant_id)
            rows = session.scalars(select(ModelReservationRow).where(
                ModelReservationRow.tenant_id == tenant_id,
            ).order_by(ModelReservationRow.created_at, ModelReservationRow.reservation_id)).all()
            return [{
                "reservation_id": row.reservation_id, "model_id": row.model_id,
                "node_id": row.node_id, "status": row.status,
                "expires_at": row.expires_at,
                "required_ram_mb": row.required_ram_mb,
                "required_vram_mb": row.required_vram_mb,
                "required_cpu_count": row.required_cpu_count,
                "required_disk_gb": row.required_disk_gb,
            } for row in rows]

    @contextmanager
    def storage_tenant_lock(self, *, tenant_id: str):
        """Hold a tenant-wide storage lock across mutations or full inventory reconciliation."""
        if not tenant_id:
            raise ValueError("tenant is required")
        with self.sessions.begin() as session:
            self._set_tenant(session, tenant_id)
            if session.get_bind().dialect.name == "postgresql":
                lock_key = int.from_bytes(
                    hashlib.sha256(("storage:" + tenant_id).encode("utf-8")).digest()[:8],
                    "big", signed=True,
                )
                session.execute(text("SELECT pg_advisory_xact_lock(:lock_key)"), {"lock_key": lock_key})
            yield

    @contextmanager
    def storage_object_lock(self, *, tenant_id: str, object_key: str):
        """Serialize read/modify/write cycles for one tenant object across API workers."""
        if not tenant_id or not object_key:
            raise ValueError("tenant and object key are required")
        with self.sessions.begin() as session:
            self._set_tenant(session, tenant_id)
            if session.get_bind().dialect.name == "postgresql":
                lock_material = "storage-object:" + tenant_id + "\\0" + object_key
                lock_key = int.from_bytes(hashlib.sha256(lock_material.encode("utf-8")).digest()[:8], "big", signed=True)
                session.execute(text("SELECT pg_advisory_xact_lock(:lock_key)"), {"lock_key": lock_key})
            yield

    def reserve_storage_bytes(self, *, tenant_id: str, delta_bytes: int, quota_bytes: int, now: datetime, lock_held: bool = False) -> bool:
        """Atomically account a tenant's storage delta before an object write."""
        if not tenant_id or delta_bytes < 0 or quota_bytes < 1:
            raise ValueError("invalid tenant storage reservation")
        with self.sessions.begin() as session:
            self._set_tenant(session, tenant_id)
            if not lock_held and session.get_bind().dialect.name == "postgresql":
                lock_key = int.from_bytes(
                    hashlib.sha256(("storage:" + tenant_id).encode("utf-8")).digest()[:8],
                    "big", signed=True,
                )
                session.execute(text("SELECT pg_advisory_xact_lock(:lock_key)"), {"lock_key": lock_key})
            row = session.scalar(
                select(StorageUsageRow).where(StorageUsageRow.tenant_id == tenant_id).with_for_update()
            )
            if row is None:
                row = StorageUsageRow(tenant_id=tenant_id, used_bytes=0, updated_at=now)
                session.add(row)
                session.flush()
            if row.used_bytes + delta_bytes > quota_bytes:
                return False
            row.used_bytes += delta_bytes
            row.updated_at = now
            session.flush()
            return True

    def release_storage_bytes(self, *, tenant_id: str, size_bytes: int, now: datetime, lock_held: bool = False) -> int:
        """Release accounted bytes without allowing a tenant balance to go negative."""
        if not tenant_id or size_bytes < 0:
            raise ValueError("invalid tenant storage release")
        with self.sessions.begin() as session:
            self._set_tenant(session, tenant_id)
            if not lock_held and session.get_bind().dialect.name == "postgresql":
                lock_key = int.from_bytes(
                    hashlib.sha256(("storage:" + tenant_id).encode("utf-8")).digest()[:8],
                    "big", signed=True,
                )
                session.execute(text("SELECT pg_advisory_xact_lock(:lock_key)"), {"lock_key": lock_key})
            row = session.scalar(
                select(StorageUsageRow).where(StorageUsageRow.tenant_id == tenant_id).with_for_update()
            )
            if row is None:
                return 0
            released = min(row.used_bytes, size_bytes)
            row.used_bytes -= released
            row.updated_at = now
            session.flush()
            return row.used_bytes

    def set_storage_usage(self, *, tenant_id: str, used_bytes: int, now: datetime, lock_held: bool = False) -> int:
        """Replace a tenant usage counter from a complete object-store inventory."""
        if not tenant_id or used_bytes < 0:
            raise ValueError("invalid tenant storage reconciliation")
        with self.sessions.begin() as session:
            self._set_tenant(session, tenant_id)
            if not lock_held and session.get_bind().dialect.name == "postgresql":
                lock_key = int.from_bytes(
                    hashlib.sha256(("storage:" + tenant_id).encode("utf-8")).digest()[:8],
                    "big", signed=True,
                )
                session.execute(text("SELECT pg_advisory_xact_lock(:lock_key)"), {"lock_key": lock_key})
            row = session.scalar(
                select(StorageUsageRow).where(StorageUsageRow.tenant_id == tenant_id).with_for_update()
            )
            if row is None:
                row = StorageUsageRow(tenant_id=tenant_id, used_bytes=used_bytes, updated_at=now)
                session.add(row)
            else:
                row.used_bytes = used_bytes
                row.updated_at = now
            session.flush()
            return row.used_bytes

    def get_storage_usage(self, *, tenant_id: str) -> int:
        with self.sessions() as session:
            self._set_tenant(session, tenant_id)
            row = session.get(StorageUsageRow, tenant_id)
            return row.used_bytes if row is not None else 0

    def close(self) -> None:
        self.engine.dispose()
