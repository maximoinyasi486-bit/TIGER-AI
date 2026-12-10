"""Tenant-scoped, content-addressed deployment artifact storage.

This is a storage primitive, not an image registry or a build executor. It accepts
bytes produced by a trusted caller, pins them by SHA-256, and verifies them again
on every read. ObjectStore must be backed by persistent storage in production.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from tiger_cloud.object_store import ObjectStore


_SAFE_COMPONENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_SHA256 = re.compile(r"^[a-f0-9]{64}$")


class DeploymentArtifactError(ValueError):
    """Artifact validation, integrity, or tenant-boundary failure."""


@dataclass(frozen=True)
class DeploymentArtifact:
    tenant_id: str
    sha256: str
    size_bytes: int
    content_type: str = "application/octet-stream"


class DeploymentArtifactStore:
    """Store immutable tenant-owned artifacts under tenant-prefixed object keys."""

    def __init__(self, object_store: ObjectStore, *, max_artifact_bytes: int = 512 * 1024 * 1024) -> None:
        if max_artifact_bytes < 1:
            raise ValueError("max_artifact_bytes must be positive")
        self.object_store = object_store
        self.max_artifact_bytes = max_artifact_bytes

    @staticmethod
    def _tenant(tenant_id: str) -> str:
        if not isinstance(tenant_id, str) or not _SAFE_COMPONENT.fullmatch(tenant_id):
            raise DeploymentArtifactError("invalid tenant identity")
        return tenant_id

    @staticmethod
    def _digest(value: str) -> str:
        if not isinstance(value, str) or not _SHA256.fullmatch(value):
            raise DeploymentArtifactError("artifact SHA-256 must be 64 lowercase hexadecimal characters")
        return value

    def _key(self, tenant_id: str, digest: str) -> str:
        return f"deployment-artifacts/{self._tenant(tenant_id)}/{self._digest(digest)}"

    def put(
        self,
        tenant_id: str,
        body: bytes,
        *,
        expected_sha256: str,
        content_type: str = "application/octet-stream",
    ) -> DeploymentArtifact:
        tenant = self._tenant(tenant_id)
        expected = self._digest(expected_sha256)
        if not isinstance(body, bytes):
            raise DeploymentArtifactError("artifact body must be bytes")
        if not body or len(body) > self.max_artifact_bytes:
            raise DeploymentArtifactError("artifact is empty or exceeds the configured size limit")
        if not isinstance(content_type, str) or not content_type or len(content_type) > 256:
            raise DeploymentArtifactError("invalid artifact content type")
        actual = hashlib.sha256(body).hexdigest()
        if actual != expected:
            raise DeploymentArtifactError("artifact SHA-256 does not match the expected digest")
        key = self._key(tenant, expected)
        metadata = {"tenant_id": tenant, "sha256": expected, "size_bytes": str(len(body))}
        if self.object_store.exists(key):
            stored = self.object_store.get(key)
            if stored.body != body or stored.metadata != metadata:
                raise DeploymentArtifactError("immutable artifact key already contains conflicting data")
            if stored.content_type != content_type:
                raise DeploymentArtifactError("artifact content type cannot change after registration")
        else:
            self.object_store.put(key, body, content_type=content_type, metadata=metadata)
        return DeploymentArtifact(tenant, expected, len(body), content_type)

    def get(self, tenant_id: str, sha256: str) -> tuple[DeploymentArtifact, bytes]:
        tenant = self._tenant(tenant_id)
        digest = self._digest(sha256)
        try:
            stored = self.object_store.get(self._key(tenant, digest))
        except FileNotFoundError as exc:
            raise DeploymentArtifactError("artifact not found") from exc
        actual = hashlib.sha256(stored.body).hexdigest()
        expected_metadata = {
            "tenant_id": tenant,
            "sha256": digest,
            "size_bytes": str(len(stored.body)),
        }
        if actual != digest or stored.metadata != expected_metadata:
            raise DeploymentArtifactError("stored artifact failed integrity or tenant metadata verification")
        if not stored.body or len(stored.body) > self.max_artifact_bytes:
            raise DeploymentArtifactError("stored artifact violates configured size limit")
        return DeploymentArtifact(tenant, digest, len(stored.body), stored.content_type), stored.body
