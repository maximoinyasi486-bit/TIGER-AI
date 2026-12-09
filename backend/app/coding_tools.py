"""Bounded source-code search inside an authenticated TIGER AI workspace."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .tool_gateway import RiskLevel, ToolGateway, ToolSpec
from .workspace_files import WorkspaceFileService


MAX_SEARCH_FILES = 300
MAX_MATCHES = 100
MAX_MATCH_LINE_CHARS = 400
MAX_SOURCE_FILE_BYTES = 48 * 1024
_SOURCE_SUFFIXES = {
    ".py", ".pyi", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs",
    ".java", ".kt", ".kts", ".go", ".rs", ".c", ".h", ".cpp", ".hpp",
    ".cs", ".php", ".rb", ".swift", ".scala", ".sh", ".bash", ".zsh",
    ".sql", ".html", ".css", ".scss", ".sass", ".json", ".yaml", ".yml",
    ".toml", ".ini", ".md", ".txt", ".xml", ".gradle", ".properties",
}
_IGNORED_DIRS = {
    ".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", "dist", "build",
    "target", "vendor", "artifacts",
}


class CodeSearchArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=2, max_length=200)
    path: str = Field(default=".", min_length=1, max_length=512)
    case_sensitive: bool = False
    max_matches: int = Field(default=50, ge=1, le=MAX_MATCHES)


class WorkspaceCodeSearch:
    """Search source-like UTF-8 files without following symlinks or hidden secrets."""

    def __init__(self, files: WorkspaceFileService) -> None:
        self._files = files

    def search(self, context: dict[str, Any], query: str, path: str = ".", *,
               case_sensitive: bool = False, max_matches: int = 50) -> dict[str, Any]:
        workspace_id = self._files._workspace_id(context)
        root = self._files._resolve(workspace_id, path, allow_root=True)
        if not root.is_dir():
            raise NotADirectoryError("Code search path is not a directory")

        needle = query if case_sensitive else query.casefold()
        matches: list[dict[str, Any]] = []
        files_scanned = 0
        truncated = False

        for current, dirs, filenames in os.walk(root, topdown=True, followlinks=False):
            current_path = Path(current)
            safe_dirs = []
            for name in sorted(dirs):
                candidate = current_path / name
                relative = candidate.relative_to(root)
                if name.lower() in _IGNORED_DIRS or self._files._is_sensitive(relative):
                    continue
                if candidate.is_symlink():
                    continue
                safe_dirs.append(name)
            dirs[:] = safe_dirs

            for filename in sorted(filenames):
                candidate = current_path / filename
                relative = candidate.relative_to(root)
                if candidate.is_symlink() or self._files._is_sensitive(relative):
                    continue
                if candidate.suffix.lower() not in _SOURCE_SUFFIXES:
                    continue
                try:
                    size = candidate.stat().st_size
                except OSError:
                    continue
                if size > MAX_SOURCE_FILE_BYTES:
                    continue
                files_scanned += 1
                if files_scanned > MAX_SEARCH_FILES:
                    truncated = True
                    break
                try:
                    lines = candidate.read_text(encoding="utf-8").splitlines()
                except (OSError, UnicodeDecodeError):
                    continue
                for line_number, line in enumerate(lines, start=1):
                    haystack = line if case_sensitive else line.casefold()
                    if needle not in haystack:
                        continue
                    matches.append({
                        "path": relative.as_posix(),
                        "line": line_number,
                        "text": line[:MAX_MATCH_LINE_CHARS],
                    })
                    if len(matches) >= max_matches:
                        truncated = True
                        break
                if truncated and len(matches) >= max_matches:
                    break
            if truncated:
                break

        return {
            "query": query,
            "path": path,
            "files_scanned": min(files_scanned, MAX_SEARCH_FILES),
            "matches": matches,
            "truncated": truncated,
        }


def register_workspace_code_search_tool(
    gateway: ToolGateway,
    files: WorkspaceFileService,
) -> WorkspaceCodeSearch:
    """Register read-only code search against the trusted current workspace."""
    service = WorkspaceCodeSearch(files)

    async def search_code(arguments, context):
        return service.search(
            context,
            arguments["query"],
            arguments["path"],
            case_sensitive=arguments["case_sensitive"],
            max_matches=arguments["max_matches"],
        )

    gateway.register(
        ToolSpec(
            name="coding.code.search",
            description=(
                "Search source-code and text files in the current workspace. "
                "Skips secrets, symlinks, generated folders and files above 48 KiB; "
                "returns bounded file paths, line numbers and matching lines."
            ),
            risk=RiskLevel.READ_ONLY,
            max_result_bytes=65_536,
        ),
        CodeSearchArguments,
        search_code,
        contextual=True,
    )
    return service
