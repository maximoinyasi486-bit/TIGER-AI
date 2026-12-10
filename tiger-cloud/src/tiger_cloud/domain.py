"""Typed, provider-neutral TIGER CLOUD domain contracts."""

from enum import StrEnum
from datetime import datetime
from pydantic import BaseModel, Field


class DeploymentState(StrEnum):
    REQUESTED = "requested"
    VALIDATING = "validating"
    BUILDING = "building"
    DEPLOYING = "deploying"
    HEALTHY = "healthy"
    FAILED = "failed"
    ROLLED_BACK = "rolled_back"


class ServiceRecord(BaseModel):
    tenant_id: str = Field(default="default", min_length=1, max_length=128)
    service_id: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=128)
    endpoint: str | None = None
    status: str = "unknown"
    labels: dict[str, str] = Field(default_factory=dict)
    last_heartbeat: datetime | None = None


class DeploymentRecord(BaseModel):
    tenant_id: str = Field(default="default", min_length=1, max_length=128)
    deployment_id: str = Field(min_length=1, max_length=128)
    service_id: str = Field(min_length=1, max_length=128)
    state: DeploymentState = DeploymentState.REQUESTED
    revision: str | None = None
    message: str | None = None



from datetime import datetime, timezone
from uuid import uuid4


class AuditEventRecord(BaseModel):
    tenant_id: str = Field(default="default", min_length=1, max_length=128)
    event_id: str = Field(default_factory=lambda: str(uuid4()), min_length=1, max_length=64)
    event_type: str = Field(min_length=1, max_length=128)
    aggregate_type: str = Field(min_length=1, max_length=64)
    aggregate_id: str = Field(min_length=1, max_length=128)
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    details: dict[str, str] = Field(default_factory=dict)
