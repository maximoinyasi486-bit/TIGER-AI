"""Python symbol navigation for workspace code, using AST parsing only."""
from __future__ import annotations

import ast
import os
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .tool_gateway import RiskLevel, ToolGateway, ToolSpec
from .workspace_files import WorkspaceFileService


MAX_SYMBOL_FILES = 150
MAX_SYMBOL_FILE_BYTES = 64 * 1024
MAX_SYMBOLS = 1000
_IGNORED_DIRS = {
    ".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", "dist", "build", "target", "vendor",
}


class SymbolSearchArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(default=".", min_length=1, max_length=512)
    query: str = Field(default="", max_length=200)
    max_symbols: int = Field(default=200, ge=1, le=MAX_SYMBOLS)


class WorkspacePythonSymbols:
    """Index Python class/function declarations without importing modules."""

    def __init__(self, files: WorkspaceFileService) -> None:
        self._files = files

    @staticmethod
    def _collect(tree: ast.AST, relative: str, query: str) -> list[dict[str, Any]]:
        symbols = []
        needle = query.casefold()

        def visit(body, parent: str | None = None):
            for node in body:
                if isinstance(node, ast.ClassDef):
                    kind = "class"
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    kind = "async_function" if isinstance(node, ast.AsyncFunctionDef) else "function"
                else:
                    continue
                name = node.name
                qualified = f"{parent}.{name}" if parent else name
                if not needle or needle in name.casefold() or ("." in needle and needle in qualified.casefold()):
                    symbols.append({
                        "path": relative,
                        "name": name,
                        "qualified_name": qualified,
                        "kind": kind,
                        "line": node.lineno,
                        "end_line": getattr(node, "end_lineno", node.lineno),
                        "parent": parent,
                    })
                if isinstance(node, ast.ClassDef):
                    visit(node.body, qualified)

        visit(getattr(tree, "body", []))
        return symbols

    def search(self, context: dict[str, Any], path: str = ".", query: str = "", *, max_symbols: int = 200) -> dict[str, Any]:
        workspace_id = self._files._workspace_id(context)
        root = self._files._resolve(workspace_id, path, allow_root=True)
        if not root.exists():
            raise FileNotFoundError("Workspace symbol path was not found")
        candidate_truncated = False
        if root.is_file():
            candidates = [root] if root.suffix.lower() in {".py", ".pyi"} else []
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
                    if candidate.is_symlink() or self._files._is_sensitive(candidate.relative_to(root)):
                        continue
                    if candidate.suffix.lower() in {".py", ".pyi"}:
                        candidates.append(candidate)
                        if len(candidates) > MAX_SYMBOL_FILES:
                            candidate_truncated = True
                            break
                if candidate_truncated:
                    break
            candidates = candidates[:MAX_SYMBOL_FILES]
        else:
            raise ValueError("Symbol path must be a file or directory")

        symbols = []
        errors = []
        files_scanned = 0
        for candidate in candidates[:MAX_SYMBOL_FILES]:
            relative = candidate.relative_to(base).as_posix()
            try:
                if candidate.stat().st_size > MAX_SYMBOL_FILE_BYTES:
                    continue
                source = candidate.read_text(encoding="utf-8")
                tree = ast.parse(source, filename=relative)
            except UnicodeDecodeError:
                errors.append({"path": relative, "error": "file is not UTF-8 text"})
                continue
            except (OSError, SyntaxError) as error:
                errors.append({"path": relative, "error": str(error)[:300]})
                continue
            files_scanned += 1
            symbols.extend(self._collect(tree, relative, query))
            if len(symbols) > max_symbols:
                break

        return {
            "path": path,
            "query": query,
            "files_scanned": files_scanned,
            "symbols": symbols[:max_symbols],
            "symbol_count": min(len(symbols), max_symbols),
            "truncated": len(symbols) > max_symbols or candidate_truncated,
            "parse_errors": errors[:50],
            "execution_performed": False,
        }


def register_workspace_python_symbols_tool(
    gateway: ToolGateway,
    files: WorkspaceFileService,
) -> WorkspacePythonSymbols:
    service = WorkspacePythonSymbols(files)

    async def search_symbols(arguments, context):
        return service.search(
            context,
            arguments["path"],
            arguments["query"],
            max_symbols=arguments["max_symbols"],
        )

    gateway.register(
        ToolSpec(
            name="coding.symbols.search",
            description=(
                "Find Python classes, functions, async functions and class methods with line numbers "
                "inside the current workspace using AST parsing only; never imports or executes code."
            ),
            risk=RiskLevel.READ_ONLY,
            max_result_bytes=65_536,
        ),
        SymbolSearchArguments,
        search_symbols,
        contextual=True,
    )
    return service
