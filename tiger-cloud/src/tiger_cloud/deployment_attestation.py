"""HMAC-signed deployment artifact attestations with explicit key rotation.

Signing keys are injected by a trusted secret manager/KMS integration. Tenant jobs
must never receive signing keys. HMAC authenticates this payload; it is not a
substitute for signed OCI provenance or proof of a clean builder.
"""
from __future__ import annotations
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import json
import re
from typing import Mapping, Protocol
from tiger_cloud.deployment_artifacts import DeploymentArtifact

_SHA256 = re.compile(r"^[a-f0-9]{64}$")
_KEY_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

@dataclass(frozen=True)
class ArtifactAttestation:
    tenant_id: str
    artifact_sha256: str
    size_bytes: int
    content_type: str
    builder_id: str
    source_revision: str
    created_at: str
    key_id: str
    signature: str

class ArtifactAttestor:
    """Create and verify canonical HMAC-SHA256 attestations for one key version."""
    def __init__(self, signing_key: bytes, *, key_id: str = "default") -> None:
        if not isinstance(signing_key, bytes) or len(signing_key) < 32:
            raise ValueError("attestation signing key must contain at least 32 bytes")
        if not isinstance(key_id, str) or not _KEY_ID.fullmatch(key_id):
            raise ValueError("invalid attestation key ID")
        self._key = signing_key
        self.key_id = key_id

    @staticmethod
    def _payload(tenant_id, artifact_sha256, size_bytes, content_type,
                 builder_id, source_revision, created_at, key_id) -> bytes:
        if not tenant_id or len(tenant_id) > 128:
            raise ValueError("invalid tenant identity")
        if not isinstance(artifact_sha256, str) or not _SHA256.fullmatch(artifact_sha256):
            raise ValueError("invalid artifact SHA-256")
        if size_bytes < 1:
            raise ValueError("artifact size must be positive")
        if not content_type or len(content_type) > 256:
            raise ValueError("invalid content type")
        if not builder_id or len(builder_id) > 128:
            raise ValueError("invalid builder identity")
        if not source_revision or len(source_revision) > 256:
            raise ValueError("invalid source revision")
        if not isinstance(key_id, str) or not _KEY_ID.fullmatch(key_id):
            raise ValueError("invalid attestation key ID")
        parsed = datetime.fromisoformat(created_at)
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("attestation timestamp must include a timezone")
        data = {
            "tenant_id": tenant_id, "artifact_sha256": artifact_sha256,
            "size_bytes": size_bytes, "content_type": content_type,
            "builder_id": builder_id, "source_revision": source_revision,
            "created_at": created_at, "key_id": key_id,
        }
        return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")

    def attest(self, artifact: DeploymentArtifact, *, builder_id: str,
               source_revision: str, created_at: datetime | None = None) -> ArtifactAttestation:
        timestamp = (created_at or datetime.now(timezone.utc)).isoformat()
        payload = self._payload(
            artifact.tenant_id, artifact.sha256, artifact.size_bytes,
            artifact.content_type, builder_id, source_revision, timestamp, self.key_id,
        )
        signature = hmac.new(self._key, payload, hashlib.sha256).hexdigest()
        return ArtifactAttestation(
            tenant_id=artifact.tenant_id, artifact_sha256=artifact.sha256,
            size_bytes=artifact.size_bytes, content_type=artifact.content_type,
            builder_id=builder_id, source_revision=source_revision,
            created_at=timestamp, key_id=self.key_id, signature=signature,
        )

    def verify(self, attestation: ArtifactAttestation, artifact: DeploymentArtifact) -> bool:
        if (attestation.key_id != self.key_id
            or attestation.tenant_id != artifact.tenant_id
            or attestation.artifact_sha256 != artifact.sha256
            or attestation.size_bytes != artifact.size_bytes
            or attestation.content_type != artifact.content_type):
            return False
        try:
            payload = self._payload(
                attestation.tenant_id, attestation.artifact_sha256,
                attestation.size_bytes, attestation.content_type,
                attestation.builder_id, attestation.source_revision,
                attestation.created_at, attestation.key_id,
            )
        except (TypeError, ValueError):
            return False
        expected = hmac.new(self._key, payload, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, attestation.signature)

    @staticmethod
    def to_dict(attestation: ArtifactAttestation) -> dict[str, str | int]:
        return asdict(attestation)


class ArtifactKeyProvider(Protocol):
    """Trusted control-plane adapter for a managed secret store or KMS."""
    def load_artifact_keys(self) -> tuple[Mapping[str, bytes], str]:
        """Return retained key versions and the active signing key ID."""
        ...

class ArtifactKeyring:
    """Sign with the active key and verify with retained historical keys."""
    def __init__(self, keys: Mapping[str, bytes], *, active_key_id: str) -> None:
        if not isinstance(keys, Mapping) or not keys:
            raise ValueError("at least one attestation key is required")
        if active_key_id not in keys:
            raise ValueError("active attestation key ID is not present in keyring")
        self._attestors = {
            key_id: ArtifactAttestor(key, key_id=key_id)
            for key_id, key in keys.items()
        }
        self.active_key_id = active_key_id

    @classmethod
    def from_provider(cls, provider: ArtifactKeyProvider) -> "ArtifactKeyring":
        """Construct a keyring from a trusted, externally managed key provider."""
        loader = getattr(provider, "load_artifact_keys", None)
        if not callable(loader):
            raise TypeError("artifact key provider must implement load_artifact_keys")
        keys, active_key_id = loader()
        return cls(keys, active_key_id=active_key_id)

    def attest(self, artifact: DeploymentArtifact, *, builder_id: str,
               source_revision: str, created_at: datetime | None = None) -> ArtifactAttestation:
        return self._attestors[self.active_key_id].attest(
            artifact, builder_id=builder_id, source_revision=source_revision, created_at=created_at,
        )

    def verify(self, attestation: ArtifactAttestation, artifact: DeploymentArtifact) -> bool:
        verifier = self._attestors.get(attestation.key_id)
        return verifier.verify(attestation, artifact) if verifier else False
