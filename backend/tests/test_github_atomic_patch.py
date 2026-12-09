import json
from urllib.parse import unquote
from uuid import uuid4

import httpx
import pytest

from backend.app.github_repository import GitHubRepositoryService, register_github_repository_tools
from backend.app.tool_gateway import ApprovalRequired, ToolGateway


REPO = "maximoinyasi486-bit/TIGER-AI"


def response(request, status=200, payload=None):
    return httpx.Response(status, json=payload or {}, request=request)


@pytest.mark.asyncio
async def test_atomic_multi_file_patch_creates_one_task_branch_commit_and_requires_approval():
    task_id = str(uuid4())
    context = {"task_id": task_id, "workspace_id": str(uuid4())}
    requests = []

    def handler(request):
        requests.append(request)
        path = unquote(request.url.path)
        if request.method == "GET" and path.endswith(f"/git/ref/heads/tiger-ai/{task_id}"):
            return response(request, payload={"object": {"sha": "parent-commit"}})
        if request.method == "GET" and path.endswith("/git/commits/parent-commit"):
            return response(request, payload={"tree": {"sha": "base-tree"}})
        if request.method == "POST" and path.endswith("/git/trees"):
            body = json.loads(request.content)
            assert body["base_tree"] == "base-tree"
            assert body["tree"] == [
                {"path": "src/app.py", "mode": "100644", "type": "blob", "content": "print('updated')\n"},
                {"path": "tests/test_app.py", "mode": "100644", "type": "blob", "content": "def test_ok(): pass\n"},
            ]
            return response(request, status=201, payload={"sha": "new-tree"})
        if request.method == "POST" and path.endswith("/git/commits"):
            body = json.loads(request.content)
            assert body == {"message": "Update app and tests", "tree": "new-tree", "parents": ["parent-commit"]}
            return response(request, status=201, payload={"sha": "new-commit"})
        if request.method == "PATCH" and path.endswith(f"/git/refs/heads/tiger-ai/{task_id}"):
            assert json.loads(request.content) == {"sha": "new-commit", "force": False}
            return response(request, payload={"object": {"sha": "new-commit"}})
        raise AssertionError((request.method, request.url))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        service = GitHubRepositoryService({REPO}, token="server-token", client=client)
        gateway = ToolGateway()
        register_github_repository_tools(gateway, service)
        arguments = {
            "repository": REPO,
            "message": "Update app and tests",
            "files": [
                {"path": "src/app.py", "content": "print('updated')\n"},
                {"path": "tests/test_app.py", "content": "def test_ok(): pass\n"},
            ],
        }

        with pytest.raises(ApprovalRequired):
            await gateway.invoke("github.repo.patch.apply", arguments, context=context)
        assert requests == []

        result = await gateway.invoke(
            "github.repo.patch.apply", arguments, approved=True, context=context,
        )

    assert result == {
        "repository": REPO,
        "branch": f"tiger-ai/{task_id}",
        "commit_sha": "new-commit",
        "files_changed": 2,
        "paths": ["src/app.py", "tests/test_app.py"],
        "bytes_written": len("print('updated')\n".encode()) + len("def test_ok(): pass\n".encode()),
        "atomic_commit": True,
    }
    assert [request.method for request in requests] == ["GET", "GET", "POST", "POST", "PATCH"]
    assert all(request.headers["Authorization"] == "Bearer server-token" for request in requests)


@pytest.mark.asyncio
async def test_atomic_patch_rejects_duplicate_sensitive_and_traversal_paths():
    service = GitHubRepositoryService({REPO}, token="server-token")
    context = {"task_id": str(uuid4())}
    with pytest.raises(ValueError, match="duplicate"):
        await service.apply_patch(REPO, [
            {"path": "src/a.py", "content": "one"},
            {"path": "src/a.py", "content": "two"},
        ], "Duplicate path", context)
    with pytest.raises(PermissionError, match="secret"):
        await service.apply_patch(REPO, [
            {"path": ".env", "content": "SECRET=x"},
        ], "Secret path", context)
    with pytest.raises(PermissionError, match="traversal"):
        await service.apply_patch(REPO, [
            {"path": "../escape.py", "content": "bad"},
        ], "Traversal path", context)


def test_atomic_patch_tool_is_not_registered_without_server_token():
    gateway = ToolGateway()
    service = GitHubRepositoryService({REPO}, token=None)
    register_github_repository_tools(gateway, service)
    names = {spec.name for spec in gateway.describe()}
    assert "github.repo.patch.apply" not in names
