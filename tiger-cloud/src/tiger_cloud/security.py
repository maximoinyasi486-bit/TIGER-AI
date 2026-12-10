"""Fail-closed bearer-token authentication for control-plane operations."""

import hmac
import os

from fastapi import Header, HTTPException, status


def require_control_token(authorization: str | None = Header(default=None)) -> None:
    configured = os.getenv("TIGER_CLOUD_API_TOKEN")
    if not configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Control-plane authentication is not configured",
        )
    scheme, _, supplied = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not supplied or not hmac.compare_digest(supplied, configured):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
