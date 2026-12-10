"""Credential primitives for authenticated model-host agents.

Host credentials are generated once, stored as SHA-256 digests, and never
persisted or logged in plaintext. Persistence and tenant authorization are
deliberately handled by the control-plane repository, not this module.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass


TOKEN_PREFIX = "tch_"


@dataclass(frozen=True, slots=True)
class IssuedHostCredential:
    """One-time credential response; callers must display it only once."""

    token: str
    token_hash: str


def issue_host_credential() -> IssuedHostCredential:
    """Create a high-entropy host token and its persistence-safe digest."""
    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    return IssuedHostCredential(token=token, token_hash=hash_host_credential(token))


def hash_host_credential(token: str) -> str:
    """Return a deterministic SHA-256 digest for database storage."""
    if not isinstance(token, str) or not token.startswith(TOKEN_PREFIX):
        raise ValueError("invalid host credential format")
    if len(token) > 256 or len(token) < 32:
        raise ValueError("invalid host credential length")
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def verify_host_credential(token: str, expected_hash: str) -> bool:
    """Constant-time digest comparison; malformed inputs fail closed."""
    if not isinstance(expected_hash, str) or len(expected_hash) != 64:
        return False
    try:
        supplied_hash = hash_host_credential(token)
    except (TypeError, ValueError):
        return False
    return hmac.compare_digest(supplied_hash, expected_hash.lower())
