"""Workspace-scoped artifact upload, listing and download with bounded storage."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from .tool_gateway import RiskLevel, ToolGateway, ToolSpec
from .workspace_files import WorkspaceFileService
from .object_storage import S3ObjectStorage

MAX_ARTIFACT_BYTES = 10 * 1024 * 1024
MAX_ARTIFACTS_PER_WORKSPACE = 100
MAX_TEXT_ARTIFACT_BYTES = 48 * 1024
_ALLOWED_TYPES = {
    ".pdf": ("application/pdf",),
    ".docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document",),
    ".xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",),
    ".txt": ("text/plain",),
    ".md": ("text/markdown",),
    ".csv": ("text/csv",),
    ".png": ("image/png",),
    ".jpg": ("image/jpeg",),
    ".jpeg": ("image/jpeg",),
    ".webp": ("image/webp",),
}


class CreateTextArtifactArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    filename: str = Field(min_length=1, max_length=180)
    content: str = Field(min_length=1, max_length=MAX_TEXT_ARTIFACT_BYTES)


class WorkspaceArtifactStore:
    """Stores immutable user-uploaded artifacts under an authenticated workspace."""

    def __init__(self, files: WorkspaceFileService, object_storage: S3ObjectStorage | None = None) -> None:
        self.files = files
        self.object_storage = object_storage

    @staticmethod
    def _filename(value: str) -> str:
        if not isinstance(value, str) or not value or len(value) > 180:
            raise ValueError("Artifact filename is invalid")
        if "/" in value or "\\" in value or any(ord(ch) < 32 for ch in value):
            raise ValueError("Artifact filename must be a plain filename")
        if value in {".", ".."} or value.startswith("."):
            raise ValueError("Hidden and reserved filenames are not allowed")
        suffix = Path(value).suffix.lower()
        if suffix not in _ALLOWED_TYPES:
            raise ValueError("This artifact file type is not allowed")
        return value

    def _directory(self, context: dict[str, Any]) -> Path:
        workspace_id = self.files._workspace_id(context)
        root = self.files._root_for(workspace_id)
        directory = root / "artifacts"
        if directory.is_symlink():
            raise PermissionError("Artifact directory must not be a symbolic link")
        directory.mkdir(mode=0o700, exist_ok=True)
        if directory.is_symlink() or not directory.resolve().is_relative_to(root):
            raise PermissionError("Artifact directory escapes the workspace")
        os.chmod(directory, 0o700)
        return directory

    def list_artifacts(self, context: dict[str, Any]) -> list[dict[str, Any]]:
        if self.object_storage is not None:
            workspace_id = self.files._workspace_id(context)
            items = []
            for name in self.object_storage.list(workspace_id, "artifacts"):
                if not name.startswith("artifacts/") or not name.endswith(".json"):
                    continue
                try:
                    item = json.loads(self.object_storage.get(workspace_id, name).decode("utf-8"))
                    UUID(item["artifact_id"])
                    items.append(item)
                except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError, UnicodeDecodeError):
                    continue
            return sorted(items, key=lambda item: item.get("created_at", ""), reverse=True)[:MAX_ARTIFACTS_PER_WORKSPACE]
        directory = self._directory(context)
        items = []
        for metadata_path in sorted(directory.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            if metadata_path.is_symlink():
                continue
            try:
                item = json.loads(metadata_path.read_text(encoding="utf-8"))
                artifact_id = UUID(item["artifact_id"])
                blob = directory / f"{artifact_id}.blob"
                if blob.is_symlink() or not blob.is_file():
                    continue
                items.append(item)
            except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
                continue
            if len(items) >= MAX_ARTIFACTS_PER_WORKSPACE:
                break
        return items

    def save(self, context: dict[str, Any], filename: str, content: bytes) -> dict[str, Any]:
        safe_name = self._filename(filename)
        if not isinstance(content, bytes) or not content:
            raise ValueError("Artifact content must not be empty")
        if len(content) > MAX_ARTIFACT_BYTES:
            raise ValueError("Artifacts are limited to 10 MiB")
        if len(self.list_artifacts(context)) >= MAX_ARTIFACTS_PER_WORKSPACE:
            raise ValueError("Workspace artifact limit reached")
        artifact_id = uuid4()
        if self.object_storage is not None:
            workspace_id = self.files._workspace_id(context)
            metadata = {
                "artifact_id": str(artifact_id),
                "filename": safe_name,
                "extension": Path(safe_name).suffix.lower(),
                "content_type": _ALLOWED_TYPES[Path(safe_name).suffix.lower()][0],
                "bytes": len(content),
                "sha256": hashlib.sha256(content).hexdigest(),
                "created_at": datetime.now(timezone.utc).isoformat(),
                "download_url": f"/artifacts/{artifact_id}/download",
                "storage": "object",
            }
            prefix = f"artifacts/{artifact_id}"
            self.object_storage.put(workspace_id, f"{prefix}.blob", content, metadata["content_type"])
            try:
                self.object_storage.put(workspace_id, f"{prefix}.json", json.dumps(metadata, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), "application/json")
            except Exception:
                self.object_storage.delete(workspace_id, f"{prefix}.blob")
                raise
            return metadata
        directory = self._directory(context)
        blob_path = directory / f"{artifact_id}.blob"
        metadata_path = directory / f"{artifact_id}.json"
        if blob_path.exists() or metadata_path.exists():
            raise FileExistsError("Artifact identifier collision")
        blob_tmp = metadata_tmp = None
        try:
            with tempfile.NamedTemporaryFile(dir=directory, prefix=".upload-", delete=False) as handle:
                blob_tmp = Path(handle.name)
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            metadata = {
                "artifact_id": str(artifact_id),
                "filename": safe_name,
                "extension": Path(safe_name).suffix.lower(),
                "content_type": _ALLOWED_TYPES[Path(safe_name).suffix.lower()][0],
                "bytes": len(content),
                "sha256": hashlib.sha256(content).hexdigest(),
                "created_at": datetime.now(timezone.utc).isoformat(),
                "download_url": f"/artifacts/{artifact_id}/download",
            }
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory, prefix=".metadata-", delete=False) as handle:
                metadata_tmp = Path(handle.name)
                json.dump(metadata, handle, ensure_ascii=False, separators=(",", ":"))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(blob_tmp, blob_path)
            blob_tmp = None
            os.replace(metadata_tmp, metadata_path)
            metadata_tmp = None
            return metadata
        finally:
            for temporary in (blob_tmp, metadata_tmp):
                if temporary is not None:
                    temporary.unlink(missing_ok=True)

    def create_text(self, context: dict[str, Any], filename: str, content: str) -> dict[str, Any]:
        extension = Path(self._filename(filename)).suffix.lower()
        if extension not in {".txt", ".md", ".csv"}:
            raise ValueError("Generated text artifacts must use .txt, .md or .csv")
        encoded = content.encode("utf-8")
        if len(encoded) > MAX_TEXT_ARTIFACT_BYTES:
            raise ValueError("Generated text artifacts are limited to 48 KiB")
        return self.save(context, filename, encoded)

    def get_download(self, context: dict[str, Any], artifact_id: UUID) -> tuple[Path, dict[str, Any]]:
        if self.object_storage is not None:
            workspace_id = self.files._workspace_id(context)
            prefix = f"artifacts/{artifact_id}"
            try:
                metadata = json.loads(self.object_storage.get(workspace_id, f"{prefix}.json").decode("utf-8"))
                content = self.object_storage.get(workspace_id, f"{prefix}.blob")
            except (OSError, ValueError, KeyError, json.JSONDecodeError, UnicodeDecodeError) as error:
                if isinstance(error, OSError) and not isinstance(error, FileNotFoundError):
                    raise
                raise FileNotFoundError("Artifact was not found") from error
            if metadata.get("artifact_id") != str(artifact_id):
                raise FileNotFoundError("Artifact was not found")
            if len(content) != metadata.get("bytes") or hashlib.sha256(content).hexdigest() != metadata.get("sha256"):
                raise PermissionError("Artifact integrity verification failed")
            cache_root = Path(tempfile.gettempdir()) / "tiger-cloud-artifact-downloads"
            cache_root.mkdir(mode=0o700, parents=True, exist_ok=True)
            cached = cache_root / f"{artifact_id}.download"
            with tempfile.NamedTemporaryFile(dir=cache_root, prefix=".download-", delete=False) as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
                temporary = Path(handle.name)
            os.replace(temporary, cached)
            return cached, metadata
        directory = self._directory(context)
        metadata_path = directory / f"{artifact_id}.json"
        blob_path = directory / f"{artifact_id}.blob"
        if metadata_path.is_symlink() or blob_path.is_symlink():
            raise PermissionError("Artifact symbolic links are not allowed")
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, json.JSONDecodeError) as error:
            raise FileNotFoundError("Artifact was not found") from error
        if metadata.get("artifact_id") != str(artifact_id) or not blob_path.is_file():
            raise FileNotFoundError("Artifact was not found")
        digest = hashlib.sha256()
        size = 0
        with blob_path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(64 * 1024), b""):
                size += len(chunk)
                digest.update(chunk)
        if size != metadata.get("bytes") or digest.hexdigest() != metadata.get("sha256"):
            raise PermissionError("Artifact integrity verification failed")
        return blob_path, metadata


def register_workspace_artifact_tools(gateway: ToolGateway, artifacts: WorkspaceArtifactStore) -> None:
    """Register approval-gated text artifact creation for final task deliverables."""
    if "workspace.artifact.create_text" in {spec.name for spec in gateway.describe()}:
        return

    async def create_text(arguments, context):
        return artifacts.create_text(context, arguments["filename"], arguments["content"])

    gateway.register(
        ToolSpec(
            name="workspace.artifact.create_text",
            description=(
                "Save a new Markdown, CSV or plain-text deliverable in the current workspace artifact library. "
                "Creates a downloadable artifact and requires explicit user approval."
            ),
            risk=RiskLevel.REVERSIBLE,
            requires_approval=True,
            timeout_seconds=10,
            max_result_bytes=4096,
        ),
        CreateTextArtifactArguments,
        create_text,
        contextual=True,
    )
