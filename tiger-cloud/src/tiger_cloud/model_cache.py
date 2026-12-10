"""Quota-bounded model artifact cache with HTTPS-only download and SHA-256 verification."""
from __future__ import annotations

import asyncio
import hashlib
import os
import shutil
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from tiger_cloud.model_manifest import ModelManifest


class ModelArtifactError(RuntimeError):
    """Safe model artifact download/cache failure."""


class ModelArtifactCache:
    def __init__(
        self,
        root: str | Path,
        *,
        max_cache_bytes: int,
        max_artifact_bytes: int,
        allowed_hosts: set[str] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if max_cache_bytes < 1 or max_artifact_bytes < 1 or max_artifact_bytes > max_cache_bytes:
            raise ValueError("artifact and cache quotas must be positive and artifact quota cannot exceed cache quota")
        self.root = Path(root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.root, 0o700)
        self.max_cache_bytes = max_cache_bytes
        self.max_artifact_bytes = max_artifact_bytes
        self.transport = transport
        self.allowed_hosts = frozenset(host.strip().lower().rstrip(".") for host in (allowed_hosts or set()) if host.strip())
        self._download_lock = asyncio.Lock()

    @staticmethod
    def _key(manifest: ModelManifest) -> str:
        identity = f"{manifest.model_id}:{manifest.revision}:{manifest.model_format}:{manifest.quantization or 'none'}"
        digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        extension = ".gguf" if manifest.model_format.value == "gguf" else ".model"
        return digest + extension

    def _path(self, manifest: ModelManifest) -> Path:
        path = (self.root / self._key(manifest)).resolve()
        if not path.is_relative_to(self.root):
            raise ModelArtifactError("invalid model artifact cache key")
        return path

    def _used_bytes(self) -> int:
        return sum(item.stat().st_size for item in self.root.iterdir() if item.is_file() and not item.name.startswith(".tmp-"))

    def get_cached(self, manifest: ModelManifest) -> Path | None:
        path = self._path(manifest)
        if not path.is_file():
            return None
        hasher = hashlib.sha256()
        with path.open("rb") as cached_stream:
            for chunk in iter(lambda: cached_stream.read(1024 * 1024), b""):
                hasher.update(chunk)
        digest = hasher.hexdigest()
        if digest != manifest.checksum_sha256:
            path.unlink(missing_ok=True)
            raise ModelArtifactError("cached model artifact checksum mismatch")
        return path

    async def download(self, manifest: ModelManifest) -> Path:
        async with self._download_lock:
            return await self._download_locked(manifest)

    async def _download_locked(self, manifest: ModelManifest) -> Path:
        if manifest.source_url is None:
            raise ModelArtifactError("model manifest has no artifact source URL")
        source_url = str(manifest.source_url)
        parsed = urlsplit(source_url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ModelArtifactError("model artifacts must be downloaded from credential-free HTTPS URLs")
        host = parsed.hostname.lower().rstrip(".")
        if not self.allowed_hosts or not any(host == allowed or host.endswith("." + allowed) for allowed in self.allowed_hosts):
            raise ModelArtifactError("model artifact host is not in the configured allowlist")
        if manifest.artifact_size_bytes and manifest.artifact_size_bytes > self.max_artifact_bytes:
            raise ModelArtifactError("model artifact exceeds the configured per-artifact quota")
        cached = self.get_cached(manifest)
        if cached is not None:
            return cached
        if manifest.artifact_size_bytes and self._used_bytes() + manifest.artifact_size_bytes > self.max_cache_bytes:
            raise ModelArtifactError("model cache quota would be exceeded")
        if shutil.disk_usage(self.root).free < (manifest.artifact_size_bytes or 1):
            raise ModelArtifactError("insufficient free disk space for model artifact")

        descriptor, temporary_name = tempfile.mkstemp(prefix=".tmp-model-", dir=self.root)
        temporary_path = Path(temporary_name)
        digest = hashlib.sha256()
        size = 0
        timeout = httpx.Timeout(60.0, connect=10.0)
        try:
            with os.fdopen(descriptor, "wb") as output:
                async with httpx.AsyncClient(
                    timeout=timeout, transport=self.transport, follow_redirects=False
                ) as client:
                    async with client.stream("GET", source_url) as response:
                        if response.status_code != 200:
                            raise ModelArtifactError(f"model download returned HTTP {response.status_code}")
                        async for chunk in response.aiter_bytes(1024 * 1024):
                            size += len(chunk)
                            if (size > self.max_artifact_bytes or size + self._used_bytes() > self.max_cache_bytes
                                    or shutil.disk_usage(self.root).free < len(chunk)):
                                raise ModelArtifactError("model download exceeded the configured disk quota")
                            digest.update(chunk)
                            output.write(chunk)
                output.flush()
                os.fsync(output.fileno())
            if manifest.artifact_size_bytes is not None and size != manifest.artifact_size_bytes:
                raise ModelArtifactError("model artifact size did not match its manifest")
            if digest.hexdigest() != manifest.checksum_sha256:
                raise ModelArtifactError("model artifact checksum did not match its manifest")
            target = self._path(manifest)
            os.chmod(temporary_path, 0o600)
            os.replace(temporary_path, target)
            return target
        except ModelArtifactError:
            raise
        except (OSError, httpx.HTTPError) as exc:
            raise ModelArtifactError("model artifact download failed") from exc
        finally:
            temporary_path.unlink(missing_ok=True)

    def delete(self, manifest: ModelManifest) -> bool:
        path = self._path(manifest)
        existed = path.is_file()
        path.unlink(missing_ok=True)
        return existed


def model_artifact_cache_from_env() -> ModelArtifactCache:
    """Build a cache with explicit host allowlist and bounded disk quotas."""
    allowed_hosts = {
        item.strip().lower()
        for item in os.getenv("TIGER_CLOUD_MODEL_ALLOWED_HOSTS", "").split(",")
        if item.strip()
    }
    return ModelArtifactCache(
        os.getenv("TIGER_CLOUD_MODEL_CACHE_DIR", "./.tiger-cloud-model-cache"),
        max_cache_bytes=int(os.getenv("TIGER_CLOUD_MODEL_CACHE_MAX_BYTES", str(20 * 1024**3))),
        max_artifact_bytes=int(os.getenv("TIGER_CLOUD_MODEL_MAX_ARTIFACT_BYTES", str(12 * 1024**3))),
        allowed_hosts=allowed_hosts,
    )
