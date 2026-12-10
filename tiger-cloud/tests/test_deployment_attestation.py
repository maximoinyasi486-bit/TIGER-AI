from dataclasses import replace
from datetime import datetime, timezone
import pytest
from tiger_cloud.deployment_artifacts import DeploymentArtifact
from tiger_cloud.deployment_attestation import ArtifactAttestor, ArtifactKeyring

def artifact(**changes):
    values = {"tenant_id":"tenant-a","sha256":"a"*64,"size_bytes":4096,"content_type":"application/zip"}
    values.update(changes)
    return DeploymentArtifact(**values)

def test_attestation_signs_and_verifies_exact_artifact_and_builder():
    signer=ArtifactAttestor(b"k"*32,key_id="key-v1")
    item=artifact()
    att=signer.attest(item,builder_id="trusted-builder-01",source_revision="git:abc123",
                      created_at=datetime(2026,12,10,tzinfo=timezone.utc))
    assert signer.verify(att,item)
    assert att.key_id=="key-v1" and att.builder_id=="trusted-builder-01"
    assert att.source_revision=="git:abc123"

def test_attestation_rejects_changed_artifact_tenant_and_provenance():
    signer=ArtifactAttestor(b"k"*32,key_id="key-v1")
    item=artifact()
    signed=signer.attest(item,builder_id="builder",source_revision="commit-a")
    assert not signer.verify(signed,artifact(tenant_id="tenant-b"))
    assert not signer.verify(signed,artifact(sha256="b"*64))
    assert not signer.verify(replace(signed,source_revision="commit-b"),item)
    assert not signer.verify(replace(signed,builder_id="untrusted"),item)
    assert not signer.verify(replace(signed,key_id="key-v2"),item)

def test_attestation_key_must_be_strong_enough():
    with pytest.raises(ValueError,match="32 bytes"): ArtifactAttestor(b"short")

def test_attestation_rejects_naive_timestamp():
    with pytest.raises(ValueError,match="timezone"):
        ArtifactAttestor(b"k"*32).attest(
            artifact(),builder_id="builder",source_revision="commit",
            created_at=datetime(2026,12,10))

def test_keyring_rotates_signing_key_but_verifies_retained_old_attestations():
    item=artifact()
    old=ArtifactKeyring({"v1":b"1"*32},active_key_id="v1")
    old_att=old.attest(item,builder_id="builder",source_revision="commit-1")
    rotated=ArtifactKeyring({"v1":b"1"*32,"v2":b"2"*32},active_key_id="v2")
    new_att=rotated.attest(item,builder_id="builder",source_revision="commit-2")
    assert new_att.key_id=="v2"
    assert rotated.verify(old_att,item) and rotated.verify(new_att,item)
    assert not old.verify(new_att,item)

def test_keyring_rejects_unknown_key_and_invalid_configuration():
    with pytest.raises(ValueError,match="active"):
        ArtifactKeyring({"v1":b"1"*32},active_key_id="v2")
    with pytest.raises(ValueError,match="key ID"):
        ArtifactKeyring({"../v1":b"1"*32},active_key_id="../v1")
    ring=ArtifactKeyring({"v2":b"2"*32},active_key_id="v2")
    unknown=replace(ArtifactAttestor(b"x"*32,key_id="v3").attest(
        artifact(),builder_id="builder",source_revision="commit"),key_id="v3")
    assert not ring.verify(unknown,artifact())


def test_keyring_loads_from_trusted_provider_and_fails_closed():
    class Provider:
        def load_artifact_keys(self):
            return {"v1": b"1" * 32, "v2": b"2" * 32}, "v2"

    item = artifact()
    ring = ArtifactKeyring.from_provider(Provider())
    signed = ring.attest(item, builder_id="trusted-builder", source_revision="rev-2")
    assert signed.key_id == "v2"
    assert ring.verify(signed, item)

    class MissingProvider:
        pass

    with pytest.raises(TypeError, match="load_artifact_keys"):
        ArtifactKeyring.from_provider(MissingProvider())

    class EmptyProvider:
        def load_artifact_keys(self):
            return {}, "missing"

    with pytest.raises(ValueError, match="at least one"):
        ArtifactKeyring.from_provider(EmptyProvider())
