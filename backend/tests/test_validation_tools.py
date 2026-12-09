from uuid import uuid4

import pytest

from backend.app.tool_gateway import ToolGateway
from backend.app.validation_tools import WorkspaceCodeValidator, register_workspace_code_validation_tool
from backend.app.workspace_files import WorkspaceFileService, register_workspace_file_tools


def owner():
    return {"workspace_id": str(uuid4())}


def test_static_validator_checks_python_json_toml_and_xml_without_execution(tmp_path):
    files = WorkspaceFileService(tmp_path)
    context = owner()
    files.write_text(context, "src/good.py", "VALUE = 42\n")
    files.write_text(context, "config.json", '{"enabled": true}\n')
    files.write_text(context, "pyproject.toml", '[tool.tiger]\nname = "tiger"\n')
    files.write_text(context, "layout.xml", '<root><item /></root>\n')

    result = WorkspaceCodeValidator(files).validate(context)

    assert result["files_checked"] == 4
    assert result["valid"] == 4
    assert result["invalid"] == 0
    assert result["execution_performed"] is False


def test_static_validator_reports_syntax_and_data_format_errors(tmp_path):
    files = WorkspaceFileService(tmp_path)
    context = owner()
    files.write_text(context, "broken.py", "def missing_colon()\n    pass\n")
    files.write_text(context, "broken.json", '{"enabled": }')
    files.write_text(context, "broken.toml", '[tool]\nvalue = "unterminated')

    result = WorkspaceCodeValidator(files).validate(context)

    assert result["invalid"] == 3
    assert {item["path"] for item in result["results"] if item["status"] == "invalid"} == {
        "broken.py", "broken.json", "broken.toml",
    }


def test_static_validator_skips_secrets_generated_folders_and_symlinks(tmp_path):
    files = WorkspaceFileService(tmp_path)
    context = owner()
    files.write_text(context, "src/safe.py", "answer = 42\n")
    workspace = files.root / context["workspace_id"]
    (workspace / ".env").write_text("TOKEN=do-not-read", encoding="utf-8")
    (workspace / "node_modules").mkdir()
    (workspace / "node_modules" / "package.json").write_text('{"secret": true}', encoding="utf-8")
    outside = tmp_path / "outside.py"
    outside.write_text("def outside(: pass", encoding="utf-8")
    (workspace / "linked.py").symlink_to(outside)

    result = WorkspaceCodeValidator(files).validate(context)

    assert [item["path"] for item in result["results"]] == ["src/safe.py"]
    assert result["invalid"] == 0


@pytest.mark.asyncio
async def test_static_validator_tool_is_read_only_and_registered(tmp_path):
    gateway = ToolGateway()
    files = register_workspace_file_tools(gateway, tmp_path)
    register_workspace_code_validation_tool(gateway, files)
    context = owner()
    files.write_text(context, "app.py", "print('not executed')\n")

    spec = next(item for item in gateway.describe() if item.name == "coding.code.validate")
    assert spec.risk.value == "read_only"
    result = await gateway.invoke("coding.code.validate", {}, context=context)

    assert result["valid"] == 1
    assert result["execution_performed"] is False
