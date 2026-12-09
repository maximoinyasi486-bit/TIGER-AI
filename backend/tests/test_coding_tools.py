from uuid import uuid4

import pytest

from backend.app.coding_tools import WorkspaceCodeSearch, register_workspace_code_search_tool
from backend.app.tool_gateway import ToolGateway
from backend.app.workspace_files import WorkspaceFileService, register_workspace_file_tools


def owner():
    return {"workspace_id": str(uuid4())}


def test_code_search_returns_paths_line_numbers_and_case_insensitive_matches(tmp_path):
    files = WorkspaceFileService(tmp_path)
    context = owner()
    files.write_text(context, "src/service.py", "class Router:\n    pass\n")
    files.write_text(context, "README.md", "Use the ROUTER carefully.\n")
    search = WorkspaceCodeSearch(files)

    result = search.search(context, "router")

    assert result["files_scanned"] == 2
    assert [(item["path"], item["line"]) for item in result["matches"]] == [
        ("README.md", 1),
        ("src/service.py", 1),
    ]
    assert result["truncated"] is False


def test_code_search_respects_case_and_match_limits(tmp_path):
    files = WorkspaceFileService(tmp_path)
    context = owner()
    files.write_text(context, "one.py", "Router\nrouter\n")
    search = WorkspaceCodeSearch(files)

    result = search.search(context, "Router", case_sensitive=True, max_matches=1)

    assert len(result["matches"]) == 1
    assert result["matches"][0]["line"] == 1
    assert result["truncated"] is True


def test_code_search_skips_credentials_generated_folders_and_symlinks(tmp_path):
    files = WorkspaceFileService(tmp_path)
    context = owner()
    files.write_text(context, "src/safe.py", "needle = True\n")
    workspace = files.root / context["workspace_id"]
    (workspace / ".env").write_text("needle=secret", encoding="utf-8")
    (workspace / ".git").mkdir()
    (workspace / ".git" / "config").write_text("needle=secret", encoding="utf-8")
    (workspace / "node_modules").mkdir()
    (workspace / "node_modules" / "bundle.js").write_text("needle", encoding="utf-8")
    outside = tmp_path / "outside.py"
    outside.write_text("needle outside", encoding="utf-8")
    (workspace / "linked.py").symlink_to(outside)

    result = WorkspaceCodeSearch(files).search(context, "needle")

    assert [(item["path"], item["line"]) for item in result["matches"]] == [("src/safe.py", 1)]


@pytest.mark.asyncio
async def test_code_search_tool_is_registered_as_read_only_and_requires_workspace_context(tmp_path):
    gateway = ToolGateway()
    files = register_workspace_file_tools(gateway, tmp_path)
    register_workspace_code_search_tool(gateway, files)
    context = owner()
    files.write_text(context, "src/app.py", "app = 'TIGER'\n")

    spec = next(item for item in gateway.describe() if item.name == "coding.code.search")
    assert spec.risk.value == "read_only"
    result = await gateway.invoke(
        "coding.code.search",
        {"query": "TIGER"},
        context=context,
    )
    assert result["matches"][0]["path"] == "src/app.py"

    with pytest.raises(Exception, match="trusted task context"):
        await gateway.invoke("coding.code.search", {"query": "TIGER"})
