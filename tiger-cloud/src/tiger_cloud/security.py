"""Fail-closed per-tenant bearer authentication for control-plane operations."""

import hmac
import json
import os
import re

from fastapi import Header, HTTPException, status


def require_tenant_id(authorization: str | None = Header(default=None)) -> str:
    """Resolve tenant identity from a server-owned token map, never from caller input."""
    raw_mapping = os.getenv("TIGER_CLOUD_TENANT_TOKENS")
    if not raw_mapping:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Tenant authentication is not configured",
        )
    try:
        token_map = json.loads(raw_mapping)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Tenant authentication configuration is invalid",
        ) from exc
    if not isinstance(token_map, dict) or not token_map:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Tenant authentication configuration is invalid",
        )
    scheme, _, supplied = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not supplied:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    matched_tenant = None
    for token, tenant_id in token_map.items():
        if isinstance(token, str) and isinstance(tenant_id, str) and hmac.compare_digest(supplied, token):
            matched_tenant = tenant_id
    if not matched_tenant:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", matched_tenant):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Tenant authentication configuration is invalid",
        )
    return matched_tenant
