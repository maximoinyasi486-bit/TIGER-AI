"""Quota-enforced, checksum-verifying local model artifact cache.

The cache accepts an already-authorized byte stream. It does not resolve URLs,
follow redirects, or fetch arbitrary hosts, avoiding an SSRF-capable downloader.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import re
import tempfile
from collections.abc import AsyncIterable
from pathlib import Path

from tiger_cloud.model_runtime import ModelManifest


_SAFE_COMPONENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class ModelArtifactError(ValueError):
    """Safe, user-facing artifact cache failure."""


class ModelArtifactCache:
    def __init__(self, root: str | Path, *, max_bytes: int, max_tenant_bytes: int | None = None) -> None:
        if max_bytes < 1:
            raise ValueError("max_bytes must be positive")
        if max_tenant_bytes is None:
            max_tenant_bytes = max_bytes
        if max_tenant_bytes < 1 or max_tenant_bytes > max_bytes:
            raise ValueError("max_tenant_bytes must be positive and no greater than max_bytes")
        configured_root = Path(root).expanduser()
        if configured_root.is_symlink():
            raise ModelArtifactError("model cache root must not be a symlink")
        self.root = configured_root.resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.root.is_symlink():
            raise ModelArtifactError("model cache root must not be a symlink")
        os.chmod(self.root, 0o700)
        self.max_bytes = max_bytes
        self.max_tenant_bytes = max_tenant_bytes
        self._lock = asyncio.Lock()

    @staticmethod
    def _component(value: str) -> str:
        if not _SAFE_COMPONENT.fullmatch(value) or value in {".", ".."}:
            raise ModelArtifactError("model identity contains an unsafe path component")
        return value

    def _target(self, manifest: ModelManifest, tenant_id: str = "shared") -> Path:
        tenant = self._component(tenant_id)
        model_id = self._component(manifest.model_id)
        revision = self._component(manifest.revision)
        filename = "model.gguf" if manifest.model_format.lower() == "gguf" else "model.bin"
        target = self.root / tenant / model_id / revision / filename
        if not target.resolve().is_relative_to(self.root):
            raise ModelArtifactError("model artifact path escapes cache root")
        return target

    def _used_bytes(self, tenant_id: str | None = None) -> int:
        scope = self.root if tenant_id is None else self.root / self._component(tenant_id)
        if not scope.exists():
            return 0
        if scope.is_symlink():
            raise ModelArtifactError("symlinks are not allowed in model cache")
        total = 0
        for path in scope.rglob("*"):
            if path.is_symlink():
                raise ModelArtifactError("symlinks are not allowed in model cache")
            if path.is_file():
                total += path.stat().st_size
        return total

    def verified_path(self, manifest: ModelManifest, *, tenant_id: str) -> Path:
        """Return an installed artifact only after rechecking its pinned digest."""
        target = self._target(manifest, tenant_id)
        ancestor = target.parent
        while ancestor != self.root:
            if ancestor.is_symlink():
                raise ModelArtifactError("symlinks are not allowed in model cache")
            ancestor = ancestor.parent
        if target.is_symlink() or not target.is_file():
            raise ModelArtifactError("verified model artifact is not installed")
        digest = hashlib.sha256()
        try:
            with target.open("rb") as source:
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(chunk)
        except OSError as exc:
            raise ModelArtifactError("verified model artifact is unavailable") from exc
        if digest.hexdigest() != manifest.checksum_sha256:
            raise ModelArtifactError("cached model artifact SHA-256 no longer matches its manifest")
        return target

    async def install(self, manifest: ModelManifest, chunks: AsyncIterable[bytes], *, tenant_id: str = "shared") -> Path:
        target = self._target(manifest, tenant_id)
        async with self._lock:
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            ancestor = target.parent
            while ancestor != self.root:
                if ancestor.is_symlink():
                    raise ModelArtifactError("symlinks are not allowed in model cache")
                os.chmod(ancestor, 0o700)
                ancestor = ancestor.parent
            if target.exists() and target.is_symlink():
                raise ModelArtifactError("symlinks are not allowed in model cache")
            current_size = target.stat().st_size if target.exists() else 0
            used = self._used_bytes() - current_size
            tenant_used = self._used_bytes(tenant_id) - current_size
            digest = hashlib.sha256()
            written = 0
            fd, temporary_name = tempfile.mkstemp(prefix=".model-", dir=target.parent)
            temporary = Path(temporary_name)
            try:
                os.fchmod(fd, 0o600)
                with os.fdopen(fd, "wb") as output:
                    async for chunk in chunks:
                        if not isinstance(chunk, bytes):
                            raise ModelArtifactError("model artifact stream must yield bytes")
                        written += len(chunk)
                        if written > self.max_bytes or used + written > self.max_bytes:
                            raise ModelArtifactError("model artifact exceeds configured global cache quota")
                        if written > self.max_tenant_bytes or tenant_used + written > self.max_tenant_bytes:
                            raise ModelArtifactError("model artifact exceeds configured tenant cache quota")
                        digest.update(chunk)
                        output.write(chunk)
                    output.flush()
                    os.fsync(output.fileno())
                if digest.hexdigest() != manifest.checksum_sha256:
                    raise ModelArtifactError("model artifact SHA-256 does not match its manifest")
                os.replace(temporary, target)
                os.chmod(target.parent, 0o700)
                return target
            except Exception:
                temporary.unlink(missing_ok=True)
                raise

    def usage_bytes(self, *, tenant_id: str) -> int:
        """Return the current byte usage for one tenant without exposing other tenants."""
        return self._used_bytes(self._component(tenant_id))

    def inspect_artifact(self, manifest: ModelManifest, *, tenant_id: str) -> dict[str, int | str]:
        """Report missing, verified or checksum-invalid state without returning filesystem paths."""
        target = self._target(manifest, tenant_id)
        ancestor = target.parent
        while ancestor != self.root:
            if ancestor.is_symlink():
                return {"status": "invalid", "size_bytes": 0}
            ancestor = ancestor.parent
        if target.is_symlink():
            return {"status": "invalid", "size_bytes": 0}
        if not target.is_file():
            return {"status": "missing", "size_bytes": 0}
        size_bytes = target.stat().st_size
        try:
            self.verified_path(manifest, tenant_id=tenant_id)
        except ModelArtifactError:
            return {"status": "invalid", "size_bytes": size_bytes}
        return {"status": "verified", "size_bytes": size_bytes}

    async def delete(self, model_id: str, revision: str, *, tenant_id: str = "shared") -> bool:
        tenant_id = self._component(tenant_id)
        model_id = self._component(model_id)
        revision = self._component(revision)
        revision_dir = self.root / tenant_id / model_id / revision
        if not revision_dir.resolve().is_relative_to(self.root):
            raise ModelArtifactError("model artifact path escapes cache root")
        ancestor = revision_dir
        while ancestor != self.root:
            if ancestor.is_symlink():
                raise ModelArtifactError("symlinks are not allowed in model cache")
            ancestor = ancestor.parent
        async with self._lock:
            removed = False
            for filename in ("model.bin", "model.gguf"):
                target = revision_dir / filename
                if target.is_symlink():
                    raise ModelArtifactError("symlinks are not allowed in model cache")
                if target.exists():
                    target.unlink()
                    removed = True
            if not removed:
                return False
            try:
                revision_dir.rmdir()
                revision_dir.parent.rmdir()
            except OSError:
                pass
            return True
