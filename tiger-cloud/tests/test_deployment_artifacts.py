import hashlib

import pytest

from tiger_cloud.deployment_artifacts import DeploymentArtifactError, DeploymentArtifactStore
from tiger_cloud.object_store import LocalObjectStore


def make_store(tmp_path, limit=1024):
    return DeploymentArtifactStore(LocalObjectStore(tmp_path / "objects"), max_artifact_bytes=limit)


def test_artifact_is_content_addressed_and_verified_after_restart(tmp_path):
    payload = b"trusted build output"
    digest = hashlib.sha256(payload).hexdigest()
    store = make_store(tmp_path)
    descriptor = store.put("tenant-a", payload, expected_sha256=digest, content_type="application/zip")

    reopened = make_store(tmp_path)
    restored, body = reopened.get("tenant-a", digest)
    assert descriptor == restored
    assert body == payload


def test_same_digest_is_idempotent_but_content_type_is_immutable(tmp_path):
    payload = b"artifact"
    digest = hashlib.sha256(payload).hexdigest()
    store = make_store(tmp_path)
    store.put("tenant-a", payload, expected_sha256=digest)
    store.put("tenant-a", payload, expected_sha256=digest)
    with pytest.raises(DeploymentArtifactError, match="cannot change"):
        store.put("tenant-a", payload, expected_sha256=digest, content_type="application/zip")


def test_tenants_cannot_read_each_others_artifacts(tmp_path):
    payload = b"private artifact"
    digest = hashlib.sha256(payload).hexdigest()
    store = make_store(tmp_path)
    store.put("tenant-a", payload, expected_sha256=digest)
    with pytest.raises(DeploymentArtifactError, match="not found"):
        store.get("tenant-b", digest)


def test_rejects_bad_digest_and_tampered_bytes(tmp_path):
    store = make_store(tmp_path)
    with pytest.raises(DeploymentArtifactError, match="64 lowercase"):
        store.put("tenant-a", b"x", expected_sha256="not-a-digest")

    payload = b"good"
    digest = hashlib.sha256(payload).hexdigest()
    store.put("tenant-a", payload, expected_sha256=digest)
    key = f"deployment-artifacts/tenant-a/{digest}"
    store.object_store.put(key, b"evil", metadata={
        "tenant_id": "tenant-a", "sha256": digest, "size_bytes": "4",
    })
    with pytest.raises(DeploymentArtifactError, match="integrity"):
        store.get("tenant-a", digest)


def test_rejects_unsafe_tenant_empty_and_oversized_artifacts(tmp_path):
    store = make_store(tmp_path, limit=4)
    digest = hashlib.sha256(b"data").hexdigest()
    with pytest.raises(DeploymentArtifactError, match="tenant"):
        store.put("../tenant", b"data", expected_sha256=digest)
    with pytest.raises(DeploymentArtifactError, match="empty or exceeds"):
        store.put("tenant-a", b"", expected_sha256=hashlib.sha256(b"").hexdigest())
    with pytest.raises(DeploymentArtifactError, match="empty or exceeds"):
        store.put("tenant-a", b"12345", expected_sha256=hashlib.sha256(b"12345").hexdigest())
