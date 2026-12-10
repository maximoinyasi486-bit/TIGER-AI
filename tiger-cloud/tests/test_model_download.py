import hashlib

import httpx
import pytest

from tiger_cloud.model_artifacts import ModelArtifactCache
from tiger_cloud.model_download import AllowlistedModelDownloader, ModelDownloadError
from tiger_cloud.model_runtime import ModelManifest


def manifest(payload=b"weights"):
    return ModelManifest(
        model_id="coder", revision="pinned-rev", license="Apache-2.0",
        model_format="gguf", context_length=4096,
        checksum_sha256=hashlib.sha256(payload).hexdigest(),
        required_ram_mb=2048, required_vram_mb=0,
        runtime="llama.cpp", capabilities=("code",),
    )


@pytest.mark.asyncio
async def test_downloader_follows_only_allowlisted_https_redirects(tmp_path):
    payload = b"verified model"
    seen = []

    def handler(request):
        seen.append(request.url.host)
        if request.url.host == "huggingface.co":
            return httpx.Response(302, headers={"Location": "https://cdn-lfs.huggingface.co/model.bin"})
        return httpx.Response(200, content=payload)

    cache = ModelArtifactCache(tmp_path / "cache", max_bytes=1024)
    downloader = AllowlistedModelDownloader(
        cache,
        allowed_hosts={"huggingface.co", "cdn-lfs.huggingface.co"},
        transport=httpx.MockTransport(handler),
    )
    size = await downloader.acquire(manifest(payload), "https://huggingface.co/org/model/resolve/main/model.gguf", tenant_id="tenant-a")
    assert size == len(payload)
    assert seen == ["huggingface.co", "cdn-lfs.huggingface.co"]


@pytest.mark.asyncio
async def test_downloader_blocks_unlisted_redirect_host(tmp_path):
    def handler(request):
        return httpx.Response(302, headers={"Location": "https://attacker.invalid/steal"})

    cache = ModelArtifactCache(tmp_path / "cache", max_bytes=1024)
    downloader = AllowlistedModelDownloader(
        cache, allowed_hosts={"huggingface.co"}, transport=httpx.MockTransport(handler)
    )
    with pytest.raises(ModelDownloadError, match="not permitted"):
        await downloader.acquire(manifest(), "https://huggingface.co/model.gguf", tenant_id="tenant-a")


@pytest.mark.asyncio
async def test_downloader_rejects_http_and_credential_urls(tmp_path):
    cache = ModelArtifactCache(tmp_path / "cache", max_bytes=1024)
    downloader = AllowlistedModelDownloader(cache, allowed_hosts={"huggingface.co"})
    for url in (
        "http://huggingface.co/model.gguf",
        "https://user:pass@huggingface.co/model.gguf",
        "https://huggingface.co:8443/model.gguf",
    ):
        with pytest.raises(ModelDownloadError):
            await downloader.acquire(manifest(), url, tenant_id="tenant-a")


@pytest.mark.asyncio
async def test_downloader_enforces_redirect_limit(tmp_path):
    def handler(request):
        return httpx.Response(302, headers={"Location": "/again"})

    cache = ModelArtifactCache(tmp_path / "cache", max_bytes=1024)
    downloader = AllowlistedModelDownloader(
        cache, allowed_hosts={"huggingface.co"}, max_redirects=1,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(ModelDownloadError, match="redirect limit"):
        await downloader.acquire(manifest(), "https://huggingface.co/model.gguf", tenant_id="tenant-a")


@pytest.mark.asyncio
async def test_downloader_rejects_bad_checksum_and_sanitizes_failure(tmp_path):
    def handler(request):
        return httpx.Response(200, content=b"tampered")
    cache = ModelArtifactCache(tmp_path / "cache", max_bytes=1024)
    downloader = AllowlistedModelDownloader(
        cache, allowed_hosts={"huggingface.co"}, transport=httpx.MockTransport(handler)
    )
    with pytest.raises(ModelDownloadError, match="model acquisition failed"):
        await downloader.acquire(manifest(b"expected"), "https://huggingface.co/model.gguf", tenant_id="tenant-a")
