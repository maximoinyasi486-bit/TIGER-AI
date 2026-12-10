"""HMAC-signed deployment artifact attestations.

The signing key must be held by a trusted build controller, not supplied by a
tenant job. This authenticates the attestation payload; it does not prove that
the builder itself was uncompromised or replace signed OCI provenance.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import json
import re

from tiger_cloud.deployment_artifacts import DeploymentArtifact, DeploymentArtifactError


_SHA256 = re.compile(r"^[a-f0-9]{64}$")


@dataclass(frozen=True)
class ArtifactAttestation:
    tenant_id: str
    artifact_sha256: str
    size_bytes: int
    content_type: str
    builder_id: str
    source_revision: str
    created_at: str
    signature: str


class ArtifactAttestor:
    """Create and verify canonical HMAC-SHA256 attestations."""

    def __init__(self, signing_key: bytes) -> None:
        if not isinstance(signing_key, bytes) or len(signing_key) < 32:
            raise ValueError("attestation signing key must contain at least 32 bytes")
        self._key = signing_key

    @staticmethod
    def _payload(
        tenant_id: str,
        artifact_sha256: str,
        size_bytes: int,
        content_type: str,
        builder_id: str,
        source_revision: str,
        created_at: str,
    ) -> bytes:
        if not tenant_id or len(tenant_id) > 128:
            raise ValueError("invalid tenant identity")
        if not _SHA256.fullmatch(artifact_sha256):
            raise ValueError("invalid artifact SHA-256")
        if size_bytes < 1:
            raise ValueError("artifact size must be positive")
        if not content_type or len(content_type) > 256:
            raise ValueError("invalid content type")
        if not builder_id or len(builder_id) > 128:
            raise ValueError("invalid builder identity")
        if not source_revision or len(source_revision) > 256:
            raise ValueError("invalid source revision")
        parsed = datetime.fromisoformat(created_at)
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("attestation timestamp must include a timezone")
        data = {
            "tenant_id": tenant_id,
            "artifact_sha256": artifact_sha256,
            "size_bytes": size_bytes,
            "content_type": content_type,
            "builder_id": builder_id,
            "source_revision": source_revision,
            "created_at": created_at,
        }
        return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")

    def attest(
        self,
        artifact: DeploymentArtifact,
        *,
        builder_id: str,
        source_revision: str,
        created_at: datetime | None = None,
    ) -> ArtifactAttestation:
        timestamp = (created_at or datetime.now(timezone.utc)).isoformat()
        payload = self._payload(
            artifact.tenant_id, artifact.sha256, artifact.size_bytes,
            artifact.content_type, builder_id, source_revision, timestamp,
        )
        signature = hmac.new(self._key, payload, hashlib.sha256).hexdigest()
        return ArtifactAttestation(
            tenant_id=artifact.tenant_id,
            artifact_sha256=artifact.sha256,
            size_bytes=artifact.size_bytes,
            content_type=artifact.content_type,
            builder_id=builder_id,
            source_revision=source_revision,
            created_at=timestamp,
            signature=signature,
        )

    def verify(self, attestation: ArtifactAttestation, artifact: DeploymentArtifact) -> bool:
        if (
            attestation.tenant_id != artifact.tenant_id
            or attestation.artifact_sha256 != artifact.sha256
            or attestation.size_bytes != artifact.size_bytes
            or attestation.content_type != artifact.content_type
        ):
            return False
        try:
            payload = self._payload(
                attestation.tenant_id, attestation.artifact_sha256,
                attestation.size_bytes, attestation.content_type,
                attestation.builder_id, attestation.source_revision,
                attestation.created_at,
            )
        except (TypeError, ValueError):
            return False
        expected = hmac.new(self._key, payload, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, attestation.signature)

    @staticmethod
    def to_dict(attestation: ArtifactAttestation) -> dict[str, str | int]:
        return asdict(attestation)
