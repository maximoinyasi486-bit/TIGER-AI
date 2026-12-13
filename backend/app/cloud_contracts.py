"""Typed contracts shared by TIGER CLOUD control-plane adapters.

Contracts describe observations and bounded operations. Implementations must
still authorize each request and must not report success without provider
evidence.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, Protocol


class CloudJobState(StrEnum):
    QUEUED = "queued"
    DEPLOYING = "deploying"
    RUNNING = "running"
    FAILED = "failed"


class CloudOperation(StrEnum):
    HEALTH = "health"
    DEPLOY_MODEL = "deploy_model"
    START = "start"
    STOP = "stop"
    RESTART = "restart"


@dataclass(frozen=True)
class CloudObservation:
    provider_id: str
    observed_at: datetime
    status: str
    details: dict[str, Any]


@dataclass(frozen=True)
class CloudOperationResult:
    operation_id: str
    state: CloudJobState
    message: str | None = None
    evidence: dict[str, Any] | None = None


class CloudProvider(Protocol):
    """Boundary for real local or remote infrastructure providers."""

    provider_id: str

    async def observe(self) -> CloudObservation: ...

    async def submit(
        self,
        operation: CloudOperation,
        resource_id: str,
        parameters: dict[str, Any],
        *,
        timeout_seconds: int,
    ) -> CloudOperationResult: ...


class CloudServiceAdapter(Protocol):
    """Service-specific operations exposed only when an adapter supports them."""

    service_id: str

    async def health(self) -> CloudObservation: ...

    async def operate(
        self,
        operation: CloudOperation,
        *,
        timeout_seconds: int,
    ) -> CloudOperationResult: ...


MAX_DEPLOYMENT_ATTEMPTS = 3
DEPLOYMENT_LEASE_SECONDS = 2 * 60 * 60


class ModelRuntimeAdapter(Protocol):
    """Real model runtime used by a registered remote compute worker."""

    runtime_id: str

    def install_model(self, model_id: str, *, timeout_seconds: int) -> None: ...

    def verify_inference(self, model_id: str, *, timeout_seconds: int) -> str: ...
