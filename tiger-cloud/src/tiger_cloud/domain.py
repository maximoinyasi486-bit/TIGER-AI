"""Typed, provider-neutral TIGER CLOUD domain contracts."""

from datetime import datetime, timezone
from enum import StrEnum
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator


class DeploymentState(StrEnum):
    REQUESTED = "requested"
    VALIDATING = "validating"
    BUILDING = "building"
    DEPLOYING = "deploying"
    HEALTHY = "healthy"
    FAILED = "failed"
    ROLLED_BACK = "rolled_back"


class ServiceRecord(BaseModel):
    service_id: str = Field(min_length=1, max_length=128)
    tenant_id: str = Field(default="default", min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=128)
    endpoint: str | None = None
    status: str = "unknown"
    labels: dict[str, str] = Field(default_factory=dict)


class DeploymentRecord(BaseModel):
    deployment_id: str = Field(min_length=1, max_length=128)
    tenant_id: str = Field(default="default", min_length=1, max_length=128)
    service_id: str = Field(min_length=1, max_length=128)
    state: DeploymentState = DeploymentState.REQUESTED
    revision: str | None = None
    message: str | None = None


class AuditEventRecord(BaseModel):
    event_id: str = Field(default_factory=lambda: str(uuid4()), min_length=1, max_length=64)
    tenant_id: str = Field(default="default", min_length=1, max_length=128)
    event_type: str = Field(min_length=1, max_length=128)
    aggregate_type: str = Field(min_length=1, max_length=64)
    aggregate_id: str = Field(min_length=1, max_length=128)
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    details: dict[str, str] = Field(default_factory=dict)


class ApprovalState(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"


class WorkspaceRecord(BaseModel):
    workspace_id: str = Field(min_length=1, max_length=128)
    tenant_id: str = Field(default="default", min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=2048)
    labels: dict[str, str] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class TaskRecord(BaseModel):
    task_id: str = Field(min_length=1, max_length=128)
    tenant_id: str = Field(default="default", min_length=1, max_length=128)
    workspace_id: str = Field(min_length=1, max_length=128)
    task_type: str = Field(min_length=1, max_length=64)
    status: str = Field(default="queued", min_length=1, max_length=32)
    input_data: dict = Field(default_factory=dict)
    output_data: dict | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class TaskEventRecord(BaseModel):
    event_id: str = Field(default_factory=lambda: str(uuid4()), min_length=1, max_length=64)
    tenant_id: str = Field(default="default", min_length=1, max_length=128)
    task_id: str = Field(min_length=1, max_length=128)
    event_type: str = Field(min_length=1, max_length=128)
    payload: dict = Field(default_factory=dict)
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class CheckpointRecord(BaseModel):
    checkpoint_id: str = Field(default_factory=lambda: str(uuid4()), min_length=1, max_length=64)
    tenant_id: str = Field(default="default", min_length=1, max_length=128)
    task_id: str = Field(min_length=1, max_length=128)
    sequence: int = Field(ge=1)
    state: dict = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ApprovalRecord(BaseModel):
    approval_id: str = Field(default_factory=lambda: str(uuid4()), min_length=1, max_length=64)
    tenant_id: str = Field(default="default", min_length=1, max_length=128)
    task_id: str = Field(min_length=1, max_length=128)
    action: str = Field(min_length=1, max_length=128)
    status: ApprovalState = ApprovalState.PENDING
    request_data: dict = Field(default_factory=dict)
    decided_by: str | None = Field(default=None, max_length=128)
    decision_note: str | None = Field(default=None, max_length=2048)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    decided_at: datetime | None = None


class ModelRegistryRecord(BaseModel):
    model_id: str = Field(min_length=1, max_length=128)
    tenant_id: str = Field(default="default", min_length=1, max_length=128)
    model_name: str = Field(min_length=1, max_length=256)
    provider: str = Field(min_length=1, max_length=64)
    revision: str | None = Field(default=None, max_length=128)
    license: str | None = Field(default=None, max_length=128)
    model_format: str = Field(default="unknown", max_length=64)
    quantization: str | None = Field(default=None, max_length=64)
    context_length: int | None = Field(default=None, ge=1)
    checksum_sha256: str | None = Field(default=None, min_length=64, max_length=64)
    required_ram_mb: int | None = Field(default=None, ge=1)
    required_vram_mb: int | None = Field(default=None, ge=0)
    capabilities: list[str] = Field(default_factory=list)
    status: str = Field(default="registered", max_length=32)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @field_validator("checksum_sha256")
    @classmethod
    def valid_optional_checksum(cls, value: str | None) -> str | None:
        if value is None:
            return value
        normalized = value.lower()
        if len(normalized) != 64 or any(char not in "0123456789abcdef" for char in normalized):
            raise ValueError("checksum_sha256 must be a 64-character hexadecimal SHA-256")
        return normalized


class UserRecord(BaseModel):
    user_id: str = Field(min_length=1, max_length=128)
    tenant_id: str = Field(default="default", min_length=1, max_length=128)
    external_subject: str = Field(min_length=1, max_length=256)
    email: str | None = Field(default=None, max_length=320)
    display_name: str | None = Field(default=None, max_length=128)
    role: str = Field(default="member", min_length=1, max_length=32)
    status: str = Field(default="active", min_length=1, max_length=32)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
