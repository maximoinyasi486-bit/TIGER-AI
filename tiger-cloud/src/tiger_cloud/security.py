"""Fail-closed bearer-token authentication with overlap-safe rotation."""

import hmac
import json
import os

from fastapi import Header, HTTPException, status


def _configured_tokens() -> list[str]:
    tokens: list[str] = []
    current = os.getenv("TIGER_CLOUD_API_TOKEN", "")
    if current:
        tokens.append(current)
    # During rotation, accept a JSON array of previous tokens until clients migrate.
    previous = os.getenv("TIGER_CLOUD_API_PREVIOUS_TOKENS", "[]")
    try:
        parsed = json.loads(previous)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Control-plane token rotation configuration is invalid",
        ) from exc
    if not isinstance(parsed, list) or any(not isinstance(item, str) or not item for item in parsed):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Control-plane token rotation configuration is invalid",
        )
    tokens.extend(parsed)
    return tokens


def require_control_token(authorization: str | None = Header(default=None)) -> None:
    configured = _configured_tokens()
    if not configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Control-plane authentication is not configured",
        )
    scheme, _, supplied = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not supplied:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    # Evaluate every candidate to avoid revealing which active key matched.
    valid = False
    for token in configured:
        valid = hmac.compare_digest(supplied, token) or valid
    if not valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
