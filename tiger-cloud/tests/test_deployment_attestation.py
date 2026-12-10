from dataclasses import replace
from datetime import datetime, timezone

from tiger_cloud.deployment_artifacts import DeploymentArtifact
from tiger_cloud.deployment_attestation import ArtifactAttestor


def artifact(**changes):
    values = {
        "tenant_id": "tenant-a",
        "sha256": "a" * 64,
        "size_bytes": 4096,
        "content_type": "application/zip",
    }
    values.update(changes)
    return DeploymentArtifact(**values)


def test_attestation_signs_and_verifies_exact_artifact_and_builder():
    signer = ArtifactAttestor(b"k" * 32)
    item = artifact()
    attestation = signer.attest(
        item, builder_id="trusted-builder-01", source_revision="git:abc123",
        created_at=datetime(2026, 12, 10, tzinfo=timezone.utc),
    )
    assert signer.verify(attestation, item)
    assert attestation.builder_id == "trusted-builder-01"
    assert attestation.source_revision == "git:abc123"


def test_attestation_rejects_changed_artifact_tenant_and_provenance():
    signer = ArtifactAttestor(b"k" * 32)
    item = artifact()
    signed = signer.attest(item, builder_id="builder", source_revision="commit-a")
    assert not signer.verify(signed, artifact(tenant_id="tenant-b"))
    assert not signer.verify(signed, artifact(sha256="b" * 64))
    assert not signer.verify(replace(signed, source_revision="commit-b"), item)
    assert not signer.verify(replace(signed, builder_id="untrusted"), item)


def test_attestation_key_must_be_strong_enough():
    import pytest

    with pytest.raises(ValueError, match="32 bytes"):
        ArtifactAttestor(b"short")


def test_attestation_rejects_naive_timestamp():
    import pytest

    signer = ArtifactAttestor(b"k" * 32)
    with pytest.raises(ValueError, match="timezone"):
        signer.attest(
            artifact(), builder_id="builder", source_revision="commit",
            created_at=datetime(2026, 12, 10),
        )
