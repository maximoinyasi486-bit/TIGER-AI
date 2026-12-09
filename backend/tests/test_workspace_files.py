from uuid import uuid4

import pytest

from backend.app.tool_gateway import ApprovalRequired, ToolGateway
from backend.app.workspace_files import (
    MAX_TEXT_BYTES,
    WorkspaceFileService,
    register_workspace_file_tools,
)


def context(workspace_id=None):
    return {"workspace_id": str(workspace_id or uuid4())}


def test_workspace_files_read_write_list_and_isolate_workspaces(tmp_path):
    service = WorkspaceFileService(tmp_path)
    first = context()
    second = context()

    written = service.write_text(first, "notes/plan.txt", "TIGER AI workspace")
    assert written["bytes_written"] == len("TIGER AI workspace")
    assert service.read_text(first, "notes/plan.txt")["content"] == "TIGER AI workspace"
    assert service.list_directory(first, "notes")["items"][0]["name"] == "plan.txt"

    with pytest.raises(FileNotFoundError):
        service.read_text(second, "notes/plan.txt")


def test_workspace_files_reject_traversal_absolute_paths_and_symlinks(tmp_path):
    service = WorkspaceFileService(tmp_path)
    owner = context()
    with pytest.raises(PermissionError):
        service.read_text(owner, "../outside.txt")
    with pytest.raises(PermissionError):
        service.read_text(owner, "/etc/passwd")

    workspace_root = service.root / owner["workspace_id"]
    workspace_root.mkdir(parents=True, exist_ok=True)
    outside = tmp_path / "outside.txt"
    outside.write_text("not for this workspace", encoding="utf-8")
    (workspace_root / "escape.txt").symlink_to(outside)
    with pytest.raises(PermissionError, match="Symbolic links"):
        service.read_text(owner, "escape.txt")


def test_workspace_files_block_credential_files_and_large_text(tmp_path):
    service = WorkspaceFileService(tmp_path)
    owner = context()
    for protected in (".env", ".env.local", ".git/config", "id_rsa", "credentials.json"):
        with pytest.raises(PermissionError, match="credential"):
            service.read_text(owner, protected)
    with pytest.raises(ValueError, match="limited"):
        service.write_text(owner, "large.txt", "x" * (MAX_TEXT_BYTES + 1))


@pytest.mark.asyncio
async def test_registered_workspace_write_tool_requires_approval(tmp_path):
    gateway = ToolGateway()
    service = register_workspace_file_tools(gateway, tmp_path)
    owner = context()

    with pytest.raises(ApprovalRequired):
        await gateway.invoke(
            "workspace.file.write",
            {"path": "approved.txt", "content": "written only after approval"},
            context=owner,
        )

    result = await gateway.invoke(
        "workspace.file.write",
        {"path": "approved.txt", "content": "written only after approval"},
        approved=True,
        context=owner,
    )
    assert result["bytes_written"] == len("written only after approval")
    read_result = await gateway.invoke(
        "workspace.file.read",
        {"path": "approved.txt"},
        context=owner,
    )
    assert read_result["content"] == "written only after approval"


@pytest.mark.asyncio
async def test_workspace_tools_require_trusted_context_and_list_hides_secrets(tmp_path):
    gateway = ToolGateway()
    register_workspace_file_tools(gateway, tmp_path)
    with pytest.raises(Exception, match="trusted task context"):
        await gateway.invoke("workspace.file.list", {"path": "."})

    owner = context()
    service = WorkspaceFileService(tmp_path)
    service.write_text(owner, "notes.txt", "safe")
    workspace_root = service.root / owner["workspace_id"]
    (workspace_root / ".env").write_text("SECRET=value", encoding="utf-8")
    result = await gateway.invoke(
        "workspace.file.list",
        {"path": "."},
        context=owner,
    )
    assert [item["name"] for item in result["items"]] == ["notes.txt"]



def test_workspace_directory_cannot_be_redirected_by_symlink(tmp_path):
    service = WorkspaceFileService(tmp_path / "root")
    owner = context()
    outside = tmp_path / "outside"
    outside.mkdir()
    workspace_root = service.root / owner["workspace_id"]
    workspace_root.symlink_to(outside, target_is_directory=True)

    with pytest.raises(PermissionError, match="Workspace directory"):
        service.list_directory(owner, ".")


def test_workspace_file_tools_cannot_access_internal_artifact_storage(tmp_path):
    service = WorkspaceFileService(tmp_path)
    owner = context()
    with pytest.raises(PermissionError, match="credential and secret"):
        service.list_directory(owner, "artifacts")
    with pytest.raises(PermissionError, match="credential and secret"):
        service.read_text(owner, "artifacts/private.json")
    assert all(item["name"] != "artifacts" for item in service.list_directory(owner, ".")["items"])
