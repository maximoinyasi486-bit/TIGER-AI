import base64
import json
from uuid import uuid4

import httpx
import pytest

from backend.app.github_repository import (
    GitHubRepositoryService,
    register_github_repository_tools,
)
from backend.app.tool_gateway import ApprovalRequired, ToolGateway


REPO = "maximoinyasi486-bit/TIGER-AI"


def response(request, status=200, payload=None):
    return httpx.Response(
        status,
        json=payload or {},
        request=request,
    )


@pytest.mark.asyncio
async def test_inspect_allowlisted_repository_and_discover_instruction_files():
    def handler(request):
        if request.url.path == f"/repos/{REPO}":
            return response(request, payload={"default_branch": "main", "description": "TIGER AI"})
        if request.url.path.endswith("/git/trees/main"):
            return response(request, payload={"truncated": False, "tree": [
                {"type": "blob", "path": "AGENTS.md", "size": 200},
                {"type": "blob", "path": "README.md", "size": 100},
                {"type": "blob", "path": ".env", "size": 20},
                {"type": "blob", "path": "node_modules/pkg/index.js", "size": 20},
                {"type": "tree", "path": "backend"},
            ]})
        raise AssertionError(request.url)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        service = GitHubRepositoryService({REPO}, client=client)
        result = await service.inspect(REPO)

    assert result["default_branch"] == "main"
    assert [item["path"] for item in result["files"]] == ["AGENTS.md", "README.md"]
    assert result["instruction_files"] == ["AGENTS.md", "README.md"]


@pytest.mark.asyncio
async def test_read_file_decodes_bounded_utf8_text():
    encoded = base64.b64encode(b"print('TIGER')").decode()

    def handler(request):
        assert request.url.path.endswith("/contents/backend/app.py")
        assert request.url.params["ref"] == "main"
        return response(request, payload={
            "type": "file", "size": 14, "encoding": "base64",
            "content": encoded, "sha": "blob-sha",
        })

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        service = GitHubRepositoryService({REPO}, client=client)
        result = await service.read_file(REPO, "backend/app.py", "main")

    assert result["content"] == "print('TIGER')"
    assert result["sha"] == "blob-sha"


@pytest.mark.asyncio
async def test_repository_allowlist_and_sensitive_paths_are_enforced():
    service = GitHubRepositoryService({REPO})
    with pytest.raises(PermissionError, match="allowlist"):
        await service.inspect("someone/else")
    with pytest.raises(PermissionError, match="traversal"):
        await service.read_file(REPO, "../outside.py")
    with pytest.raises(PermissionError, match="secret"):
        await service.read_file(REPO, ".env")


@pytest.mark.asyncio
async def test_remote_file_write_is_task_branch_scoped_and_approval_gated():
    task_id = str(uuid4())
    context = {"task_id": task_id, "workspace_id": str(uuid4())}
    requests = []

    def handler(request):
        requests.append(request)
        if request.method == "GET":
            return response(request, payload={"sha": "old-blob"})
        body = json.loads(request.content)
        assert body["branch"] == f"tiger-ai/{task_id}"
        assert body["sha"] == "old-blob"
        assert base64.b64decode(body["content"]) == b"print('new')"
        return response(request, payload={
            "content": {"sha": "new-blob"},
            "commit": {"sha": "new-commit"},
        })

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        service = GitHubRepositoryService({REPO}, token="server-token", client=client)
        gateway = ToolGateway()
        register_github_repository_tools(gateway, service)

        arguments = {
            "repository": REPO,
            "path": "src/app.py",
            "branch": f"tiger-ai/{task_id}",
            "content": "print('new')",
            "message": "Update source file",
        }
        with pytest.raises(ApprovalRequired):
            await gateway.invoke("github.repo.file.write", arguments, context=context)

        result = await gateway.invoke(
            "github.repo.file.write", arguments, approved=True, context=context,
        )

    assert result["commit_sha"] == "new-commit"
    assert len(requests) == 2
    assert all(request.headers["Authorization"] == "Bearer server-token" for request in requests)


@pytest.mark.asyncio
async def test_remote_write_rejects_main_and_other_tasks_branches():
    task_id = str(uuid4())
    service = GitHubRepositoryService({REPO}, token="server-token")
    with pytest.raises(PermissionError, match="this task"):
        await service.write_file(
            REPO, "src/app.py", "main", "print('x')", "Update source", {"task_id": task_id},
        )
    with pytest.raises(PermissionError, match="this task"):
        await service.write_file(
            REPO, "src/app.py", f"tiger-ai/{uuid4()}", "print('x')", "Update source", {"task_id": task_id},
        )


@pytest.mark.asyncio
async def test_branch_creation_uses_default_branch_sha_and_task_scoped_ref():
    task_id = str(uuid4())
    context = {"task_id": task_id}
    calls = []

    def handler(request):
        calls.append(request)
        if request.method == "GET" and request.url.path.endswith("/repos/" + REPO):
            return response(request, payload={"default_branch": "main"})
        if request.method == "GET" and request.url.path.endswith("/git/ref/heads/main"):
            return response(request, payload={"object": {"sha": "base-commit"}})
        if request.method == "POST":
            body = json.loads(request.content)
            assert body == {"ref": f"refs/heads/tiger-ai/{task_id}", "sha": "base-commit"}
            return response(request, status=201, payload={"object": {"sha": "branch-commit"}})
        raise AssertionError(request.url)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        service = GitHubRepositoryService({REPO}, token="server-token", client=client)
        result = await service.create_task_branch(REPO, context)

    assert result["branch"] == f"tiger-ai/{task_id}"
    assert result["commit_sha"] == "branch-commit"
    assert len(calls) == 3


def test_write_tools_are_not_registered_without_server_side_github_token():
    gateway = ToolGateway()
    service = GitHubRepositoryService({REPO}, token=None)
    register_github_repository_tools(gateway, service)
    names = {spec.name for spec in gateway.describe()}
    assert "github.repo.inspect" in names
    assert "github.repo.read_file" in names
    assert "github.repo.branch.create" not in names
    assert "github.repo.file.write" not in names
