"""Tenant quota parsing and admission checks."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass

from fastapi import HTTPException


class QuotaExceededError(ValueError):
    """Raised when a tenant exceeds a configured resource quota."""


@dataclass(frozen=True)
class TenantQuota:
    max_services: int | None = None
    max_deployments: int | None = None
    max_active_deployments: int | None = None
    max_storage_bytes: int | None = None


def quota_for_tenant(tenant_id: str) -> TenantQuota:
    raw = os.getenv("TIGER_CLOUD_TENANT_QUOTAS", "{}")
    try:
        config = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=503, detail="Tenant quota configuration is invalid") from exc
    if not isinstance(config, dict):
        raise HTTPException(status_code=503, detail="Tenant quota configuration is invalid")
    values = config.get(tenant_id, {})
    if not isinstance(values, dict) or set(values) - {
        "max_services", "max_deployments", "max_active_deployments", "max_storage_bytes"
    }:
        raise HTTPException(status_code=503, detail="Tenant quota configuration is invalid")
    parsed = {}
    for key in ("max_services", "max_deployments", "max_active_deployments", "max_storage_bytes"):
        value = values.get(key)
        if value is not None and (not isinstance(value, int) or isinstance(value, bool) or value < 0):
            raise HTTPException(status_code=503, detail="Tenant quota configuration is invalid")
        parsed[key] = value
    return TenantQuota(**parsed)


def check_service_quota(tenant_id: str, current_count: int) -> None:
    maximum = quota_for_tenant(tenant_id).max_services
    if maximum is not None and current_count >= maximum:
        raise QuotaExceededError("tenant service quota exceeded")


def check_deployment_quota(tenant_id: str, total_count: int, active_count: int) -> None:
    quota = quota_for_tenant(tenant_id)
    if quota.max_deployments is not None and total_count >= quota.max_deployments:
        raise QuotaExceededError("tenant deployment quota exceeded")
    if quota.max_active_deployments is not None and active_count >= quota.max_active_deployments:
        raise QuotaExceededError("tenant active deployment quota exceeded")


def validate_quota_configuration(tenant_ids: list[str]) -> None:
    for tenant_id in tenant_ids:
        quota_for_tenant(tenant_id)


def check_storage_quota(tenant_id: str, current_bytes: int, new_bytes: int) -> None:
    maximum = quota_for_tenant(tenant_id).max_storage_bytes
    if maximum is not None and current_bytes + new_bytes > maximum:
        raise QuotaExceededError("tenant object storage quota exceeded")
