"""Static syntax/format validation for workspace source files; never executes project code."""
from __future__ import annotations

import json
import os
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .tool_gateway import RiskLevel, ToolGateway, ToolSpec
from .workspace_files import WorkspaceFileService


MAX_VALIDATION_FILES = 200
MAX_VALIDATION_FILE_BYTES = 64 * 1024
_SUPPORTED = {".py", ".pyi", ".json", ".toml", ".xml"}
_IGNORED_DIRS = {
    ".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", "dist", "build", "target", "vendor",
}


class CodeValidationArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(default=".", min_length=1, max_length=512)
    max_files: int = Field(default=100, ge=1, le=MAX_VALIDATION_FILES)


class WorkspaceCodeValidator:
    """Parse bounded Python/JSON/TOML/XML files without importing or executing them."""

    def __init__(self, files: WorkspaceFileService) -> None:
        self._files = files

    def validate(self, context: dict[str, Any], path: str = ".", *, max_files: int = 100) -> dict[str, Any]:
        workspace_id = self._files._workspace_id(context)
        root = self._files._resolve(workspace_id, path, allow_root=True)
        if not root.exists():
            raise FileNotFoundError("Workspace validation path was not found")
        if root.is_file():
            candidates = [root]
            base = root.parent
        elif root.is_dir():
            candidates = []
            base = root
            for current, dirs, names in os.walk(root, topdown=True, followlinks=False):
                current_path = Path(current)
                dirs[:] = [
                    name for name in sorted(dirs)
                    if name.lower() not in _IGNORED_DIRS
                    and not (current_path / name).is_symlink()
                    and not self._files._is_sensitive(Path(name))
                ]
                for name in sorted(names):
                    candidate = current_path / name
                    relative = candidate.relative_to(root)
                    if candidate.is_symlink() or self._files._is_sensitive(relative):
                        continue
                    if candidate.suffix.lower() in _SUPPORTED:
                        candidates.append(candidate)
                        if len(candidates) >= max_files:
                            break
                if len(candidates) >= max_files:
                    break
        else:
            raise ValueError("Validation path must be a file or directory")

        results = []
        for candidate in candidates[:max_files]:
            suffix = candidate.suffix.lower()
            relative = candidate.relative_to(base).as_posix()
            try:
                size = candidate.stat().st_size
                if size > MAX_VALIDATION_FILE_BYTES:
                    results.append({"path": relative, "status": "skipped", "reason": "file exceeds 64 KiB limit"})
                    continue
                source = candidate.read_text(encoding="utf-8")
                if suffix in {".py", ".pyi"}:
                    compile(source, relative, "exec", dont_inherit=True)
                elif suffix == ".json":
                    json.loads(source)
                elif suffix == ".toml":
                    tomllib.loads(source)
                elif suffix == ".xml":
                    ET.fromstring(source)
                results.append({"path": relative, "status": "valid", "format": suffix[1:]})
            except UnicodeDecodeError:
                results.append({"path": relative, "status": "invalid", "error": "file is not UTF-8 text"})
            except (SyntaxError, ValueError, ET.ParseError) as error:
                results.append({
                    "path": relative,
                    "status": "invalid",
                    "error": str(error)[:500],
                    "line": getattr(error, "lineno", None),
                })
            except OSError:
                results.append({"path": relative, "status": "skipped", "reason": "file could not be read"})

        invalid = sum(item["status"] == "invalid" for item in results)
        return {
            "path": path,
            "files_checked": len(results),
            "valid": len(results) - invalid,
            "invalid": invalid,
            "truncated": len(candidates) >= max_files,
            "results": results,
            "execution_performed": False,
        }


def register_workspace_code_validation_tool(
    gateway: ToolGateway,
    files: WorkspaceFileService,
) -> WorkspaceCodeValidator:
    service = WorkspaceCodeValidator(files)

    async def validate_code(arguments, context):
        return service.validate(context, arguments["path"], max_files=arguments["max_files"])

    gateway.register(
        ToolSpec(
            name="coding.code.validate",
            description=(
                "Statically validate bounded Python, JSON, TOML and XML workspace files. "
                "Does not import, execute, install, or run project code."
            ),
            risk=RiskLevel.READ_ONLY,
            max_result_bytes=65_536,
        ),
        CodeValidationArguments,
        validate_code,
        contextual=True,
    )
    return service
