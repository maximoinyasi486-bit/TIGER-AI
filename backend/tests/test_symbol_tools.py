from uuid import uuid4

import pytest

from backend.app.symbol_tools import WorkspacePythonSymbols, register_workspace_python_symbols_tool
from backend.app.tool_gateway import ToolGateway
from backend.app.workspace_files import WorkspaceFileService, register_workspace_file_tools


def owner():
    return {"workspace_id": str(uuid4())}


def test_symbol_search_finds_classes_functions_and_methods_with_lines(tmp_path):
    files = WorkspaceFileService(tmp_path)
    context = owner()
    files.write_text(context, "src/service.py", """class Router:
    def resolve(self, path):
        return path

async def fetch_data():
    return None
""")

    result = WorkspacePythonSymbols(files).search(context)

    assert result["symbol_count"] == 3
    assert [(item["qualified_name"], item["kind"], item["line"]) for item in result["symbols"]] == [
        ("Router", "class", 1),
        ("Router.resolve", "function", 2),
        ("fetch_data", "async_function", 5),
    ]
    assert result["execution_performed"] is False


def test_symbol_search_filters_names_and_bounds_results(tmp_path):
    files = WorkspaceFileService(tmp_path)
    context = owner()
    files.write_text(context, "one.py", "class Router:\n    def dispatch(self): pass\n\ndef other(): pass\n")

    result = WorkspacePythonSymbols(files).search(context, query="dispatch", max_symbols=1)

    assert result["symbol_count"] == 1
    assert result["symbols"][0]["qualified_name"] == "Router.dispatch"


def test_symbol_search_skips_secrets_generated_dirs_and_symlinks(tmp_path):
    files = WorkspaceFileService(tmp_path)
    context = owner()
    files.write_text(context, "src/safe.py", "def safe(): pass\n")
    workspace = files.root / context["workspace_id"]
    (workspace / ".env").write_text("def secret(): pass", encoding="utf-8")
    (workspace / "node_modules").mkdir()
    (workspace / "node_modules" / "pkg.py").write_text("def generated(): pass", encoding="utf-8")
    outside = tmp_path / "outside.py"
    outside.write_text("def outside(): pass", encoding="utf-8")
    (workspace / "linked.py").symlink_to(outside)

    result = WorkspacePythonSymbols(files).search(context)

    assert [item["name"] for item in result["symbols"]] == ["safe"]


@pytest.mark.asyncio
async def test_symbol_search_tool_is_read_only(tmp_path):
    gateway = ToolGateway()
    files = register_workspace_file_tools(gateway, tmp_path)
    register_workspace_python_symbols_tool(gateway, files)
    context = owner()
    files.write_text(context, "app.py", "def hello(): pass\n")

    spec = next(item for item in gateway.describe() if item.name == "coding.symbols.search")
    assert spec.risk.value == "read_only"
    result = await gateway.invoke("coding.symbols.search", {}, context=context)

    assert result["symbols"][0]["name"] == "hello"
