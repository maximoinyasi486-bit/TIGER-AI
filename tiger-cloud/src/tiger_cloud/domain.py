"""Typed, provider-neutral TIGER CLOUD domain contracts."""

from enum import StrEnum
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
    service_id: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=128)
    endpoint: str | None = None
    status: str = "unknown"
    labels: dict[str, str] = Field(default_factory=dict)


class DeploymentRecord(BaseModel):
    deployment_id: str = Field(min_length=1, max_length=128)
    service_id: str = Field(min_length=1, max_length=128)
    state: DeploymentState = DeploymentState.REQUESTED
    revision: str | None = None
    message: str | None = None
