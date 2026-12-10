import hashlib
import os

import pytest

from tiger_cloud.model_artifacts import ModelArtifactCache, ModelArtifactError
from tiger_cloud.model_runtime import ModelManifest


def manifest(model_id="coding-model", revision="rev-1", payload=b"model-weights"):
    return ModelManifest(
        model_id=model_id, revision=revision, license="Apache-2.0",
        model_format="gguf", context_length=4096,
        checksum_sha256=hashlib.sha256(payload).hexdigest(),
        required_ram_mb=2048, required_vram_mb=0,
        runtime="llama.cpp", capabilities=("chat", "code"),
    )


async def chunks(*parts):
    for part in parts:
        yield part


@pytest.mark.asyncio
async def test_cache_installs_verified_artifact_with_private_permissions(tmp_path):
    payload = b"model-weights"
    cache = ModelArtifactCache(tmp_path / "models", max_bytes=1024)
    path = await cache.install(manifest(payload=payload), chunks(payload[:5], payload[5:]))
    assert path.read_bytes() == payload
    assert path.stat().st_mode & 0o777 == 0o600
    assert path.parent.stat().st_mode & 0o777 == 0o700
    assert path.parent.parent.stat().st_mode & 0o777 == 0o700
    assert path.parent.parent.parent.stat().st_mode & 0o777 == 0o700


@pytest.mark.asyncio
async def test_cache_rejects_checksum_mismatch_and_cleans_temporary_file(tmp_path):
    cache = ModelArtifactCache(tmp_path / "models", max_bytes=1024)
    with pytest.raises(ModelArtifactError, match="SHA-256"):
        await cache.install(manifest(), chunks(b"tampered"))
    assert list((tmp_path / "models").rglob("model.bin")) == []
    assert list((tmp_path / "models").rglob(".model-*")) == []


@pytest.mark.asyncio
async def test_cache_enforces_total_disk_quota(tmp_path):
    cache = ModelArtifactCache(tmp_path / "models", max_bytes=10)
    first = b"123456"
    second = b"abcdef"
    await cache.install(manifest("model-a", "r1", first), chunks(first))
    with pytest.raises(ModelArtifactError, match="quota"):
        await cache.install(manifest("model-b", "r1", second), chunks(second))


@pytest.mark.asyncio
async def test_cache_rejects_path_traversal(tmp_path):
    cache = ModelArtifactCache(tmp_path / "models", max_bytes=1024)
    with pytest.raises(ModelArtifactError, match="unsafe"):
        await cache.install(manifest("../escape"), chunks(b"payload"))


@pytest.mark.asyncio
async def test_cache_explicit_delete_is_idempotent(tmp_path):
    payload = b"abc"
    cache = ModelArtifactCache(tmp_path / "models", max_bytes=1024)
    await cache.install(manifest(payload=payload), chunks(payload))
    assert await cache.delete("coding-model", "rev-1") is True
    assert await cache.delete("coding-model", "rev-1") is False
