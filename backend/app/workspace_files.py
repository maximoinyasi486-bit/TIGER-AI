"""Workspace-scoped file tools with path, size and secret-file protections."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .tool_gateway import RiskLevel, ToolGateway, ToolSpec


MAX_TEXT_BYTES = 48 * 1024
MAX_LIST_ENTRIES = 100
_SENSITIVE_PARTS = {
    ".env", ".ssh", ".aws", ".azure", ".kube", ".gnupg", ".git",
    ".config", ".npmrc", ".pypirc", ".netrc", "secrets", "credentials",
    "authorized_keys", "known_hosts", "credentials.json", "secrets.json", "artifacts",
}
_SENSITIVE_PREFIXES = (".env.", "id_rsa", "id_ed25519", "service-account")
_SENSITIVE_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".p7b", ".p7c", ".crt", ".cer", ".der"}


class FileReadArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=512)


class FileWriteArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=512)
    content: str = Field(max_length=MAX_TEXT_BYTES)


class FileListArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(default=".", min_length=1, max_length=512)


class WorkspaceFileService:
    """Read/write small UTF-8 text files inside a single workspace directory."""

    def __init__(self, root: str | Path | None = None) -> None:
        configured = root or os.getenv("TIGER_AI_WORKSPACE_ROOT", "data/tiger_ai_workspaces")
        configured_root = Path(configured).expanduser()
        configured_root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if configured_root.is_symlink():
            raise PermissionError("Workspace storage root must not be a symbolic link")
        self.root = configured_root.resolve()
        os.chmod(self.root, 0o700)

    @staticmethod
    def _workspace_id(context: dict[str, Any]) -> UUID:
        try:
            return UUID(str(context["workspace_id"]))
        except (KeyError, ValueError, TypeError) as error:
            raise PermissionError("Trusted workspace context is required") from error

    def _root_for(self, workspace_id: UUID) -> Path:
        root = self.root / str(workspace_id)
        if root.is_symlink():
            raise PermissionError("Workspace directory must not be a symbolic link")
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(root, 0o700)
        return root.resolve()

    @staticmethod
    def _is_sensitive(path: Path) -> bool:
        parts = tuple(part.lower() for part in path.parts)
        if any(part in _SENSITIVE_PARTS or part.startswith(_SENSITIVE_PREFIXES) for part in parts):
            return True
        return path.suffix.lower() in _SENSITIVE_SUFFIXES

    def _resolve(self, workspace_id: UUID, raw_path: str, *, allow_root: bool = False) -> Path:
        if not isinstance(raw_path, str) or not raw_path or len(raw_path) > 512 or "\x00" in raw_path:
            raise ValueError("File path is invalid")
        posix = PurePosixPath(raw_path)
        windows = PureWindowsPath(raw_path)
        if posix.is_absolute() or windows.is_absolute() or windows.drive or "\\" in raw_path:
            raise PermissionError("Absolute paths and platform-specific path separators are not allowed")
        if any(part in {".", ".."} for part in posix.parts) and not (allow_root and raw_path == "."):
            raise PermissionError("Relative traversal is not allowed")
        if raw_path == "." and not allow_root:
            raise ValueError("A file path is required")
        workspace_root = self._root_for(workspace_id)
        if self._is_sensitive(posix):
            raise PermissionError("Access to credential and secret files is blocked")
        candidate = workspace_root
        for part in posix.parts:
            candidate = candidate / part
            if candidate.is_symlink():
                raise PermissionError("Symbolic links are not allowed in workspace paths")
        resolved = candidate.resolve(strict=False)
        if not resolved.is_relative_to(workspace_root):
            raise PermissionError("File path escapes the workspace")
        return resolved

    def read_text(self, context: dict[str, Any], raw_path: str) -> dict[str, Any]:
        workspace_id = self._workspace_id(context)
        path = self._resolve(workspace_id, raw_path)
        if not path.is_file():
            raise FileNotFoundError("Workspace file was not found")
        size = path.stat().st_size
        if size > MAX_TEXT_BYTES:
            raise ValueError(f"Text files are limited to {MAX_TEXT_BYTES} bytes")
        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeDecodeError as error:
            raise ValueError("Only UTF-8 text files can be read by this tool") from error
        return {"path": raw_path, "content": content, "bytes": size}

    def write_text(self, context: dict[str, Any], raw_path: str, content: str) -> dict[str, Any]:
        workspace_id = self._workspace_id(context)
        encoded = content.encode("utf-8")
        if len(encoded) > MAX_TEXT_BYTES:
            raise ValueError(f"Text files are limited to {MAX_TEXT_BYTES} bytes")
        path = self._resolve(workspace_id, raw_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Re-resolve after directory creation to reject symlinked parent components.
        path = self._resolve(workspace_id, raw_path)
        temporary_name = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".tiger-ai-", delete=False) as handle:
                temporary_name = handle.name
                handle.write(encoded)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_name, path)
        finally:
            if temporary_name and os.path.exists(temporary_name):
                os.unlink(temporary_name)
        return {"path": raw_path, "bytes_written": len(encoded)}

    def list_directory(self, context: dict[str, Any], raw_path: str = ".") -> dict[str, Any]:
        workspace_id = self._workspace_id(context)
        directory = self._resolve(workspace_id, raw_path, allow_root=True)
        if not directory.is_dir():
            raise NotADirectoryError("Workspace path is not a directory")
        items = []
        for entry in sorted(directory.iterdir(), key=lambda item: item.name.lower()):
            if self._is_sensitive(Path(entry.name)):
                continue
            if entry.is_symlink():
                kind, size = "symlink", None
            elif entry.is_dir():
                kind, size = "directory", None
            elif entry.is_file():
                kind, size = "file", entry.stat().st_size
            else:
                kind, size = "other", None
            items.append({"name": entry.name, "kind": kind, "bytes": size})
            if len(items) >= MAX_LIST_ENTRIES:
                break
        return {"path": raw_path, "items": items}


def register_workspace_file_tools(
    gateway: ToolGateway,
    root: str | Path | None = None,
) -> WorkspaceFileService:
    """Register read/list tools and approval-gated write tool on a gateway."""
    service = WorkspaceFileService(root)

    async def read_file(arguments, context):
        return service.read_text(context, arguments["path"])

    async def list_files(arguments, context):
        return service.list_directory(context, arguments["path"])

    async def write_file(arguments, context):
        return service.write_text(context, arguments["path"], arguments["content"])

    gateway.register(
        ToolSpec(
            name="workspace.file.read",
            description="Read a UTF-8 text file within the current workspace (48 KiB limit).",
            risk=RiskLevel.READ_ONLY,
            max_result_bytes=65_536,
        ),
        FileReadArguments,
        read_file,
        contextual=True,
    )
    gateway.register(
        ToolSpec(
            name="workspace.file.list",
            description="List up to 100 entries in a workspace directory.",
            risk=RiskLevel.READ_ONLY,
            max_result_bytes=65_536,
        ),
        FileListArguments,
        list_files,
        contextual=True,
    )
    gateway.register(
        ToolSpec(
            name="workspace.file.write",
            description="Write or replace a UTF-8 text file inside the workspace; requires user approval.",
            risk=RiskLevel.REVERSIBLE,
            requires_approval=True,
            max_result_bytes=4096,
        ),
        FileWriteArguments,
        write_file,
        contextual=True,
    )
    return service
