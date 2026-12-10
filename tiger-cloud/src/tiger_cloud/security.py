"""Fail-closed control-plane authentication with tenant identity and key rotation."""
import hmac
import json
import os
from fastapi import Depends, Header, HTTPException, status


def _tenant_tokens() -> dict[str, list[str]]:
    """Load tenant->tokens mapping; each token is bound to exactly one tenant."""
    raw = os.getenv("TIGER_CLOUD_TENANT_TOKENS", "")
    if raw:
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=503, detail="Tenant token configuration is invalid") from exc
        if not isinstance(parsed, dict) or not parsed:
            raise HTTPException(status_code=503, detail="Tenant token configuration is invalid")
        mapping: dict[str, list[str]] = {}
        for tenant, tokens in parsed.items():
            if not isinstance(tenant, str) or not tenant or len(tenant) > 128:
                raise HTTPException(status_code=503, detail="Tenant token configuration is invalid")
            if isinstance(tokens, str):
                tokens = [tokens]
            if not isinstance(tokens, list) or not tokens or any(not isinstance(t, str) or not t for t in tokens):
                raise HTTPException(status_code=503, detail="Tenant token configuration is invalid")
            mapping[tenant] = tokens
        return mapping

    current = os.getenv("TIGER_CLOUD_API_TOKEN", "")
    if not current:
        return {}
    previous = os.getenv("TIGER_CLOUD_API_PREVIOUS_TOKENS", "[]")
    try:
        parsed_previous = json.loads(previous)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=503, detail="Control-plane token rotation configuration is invalid") from exc
    if not isinstance(parsed_previous, list) or any(not isinstance(t, str) or not t for t in parsed_previous):
        raise HTTPException(status_code=503, detail="Control-plane token rotation configuration is invalid")
    return {"default": [current, *parsed_previous]}


def require_control_token(authorization: str | None = Header(default=None)) -> str:
    tenant_tokens = _tenant_tokens()
    if not tenant_tokens:
        raise HTTPException(status_code=503, detail="Control-plane authentication is not configured")
    scheme, _, supplied = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not supplied:
        raise HTTPException(status_code=401, detail="Invalid or missing bearer token", headers={"WWW-Authenticate": "Bearer"})
    matched_tenant = None
    for tenant, tokens in tenant_tokens.items():
        tenant_match = False
        for token in tokens:
            tenant_match = hmac.compare_digest(supplied, token) or tenant_match
        if tenant_match:
            if matched_tenant is not None:
                raise HTTPException(status_code=503, detail="A token is configured for multiple tenants")
            matched_tenant = tenant
    if matched_tenant is None:
        raise HTTPException(status_code=401, detail="Invalid or missing bearer token", headers={"WWW-Authenticate": "Bearer"})
    return matched_tenant


def _role_for_tenant(tenant_id: str) -> str:
    raw = os.getenv("TIGER_CLOUD_TENANT_ROLES", "{}")
    try:
        roles = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=503, detail="Tenant role configuration is invalid") from exc
    if not isinstance(roles, dict) or any(
        not isinstance(key, str) or not isinstance(value, str)
        or value not in {"owner", "admin", "operator", "viewer"}
        for key, value in roles.items()
    ):
        raise HTTPException(status_code=503, detail="Tenant role configuration is invalid")
    return roles.get(tenant_id, "admin")


def require_control_reader(tenant_id: str = Depends(require_control_token)) -> str:
    _role_for_tenant(tenant_id)
    return tenant_id


def require_control_operator(tenant_id: str = __import__("fastapi").Depends(require_control_token)) -> str:
    if _role_for_tenant(tenant_id) not in {"owner", "admin", "operator"}:
        raise HTTPException(status_code=403, detail="Tenant role does not permit this operation")
    return tenant_id


def require_control_admin(tenant_id: str = __import__("fastapi").Depends(require_control_token)) -> str:
    if _role_for_tenant(tenant_id) not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="Tenant administrator role is required")
    return tenant_id
