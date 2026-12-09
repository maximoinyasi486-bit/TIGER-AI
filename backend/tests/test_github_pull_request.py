import json
from uuid import uuid4

import httpx
import pytest

from backend.app.github_repository import GitHubRepositoryService, register_github_repository_tools
from backend.app.tool_gateway import ApprovalRequired, ToolGateway


REPO = "maximoinyasi486-bit/TIGER-AI"


def response(request, status=200, payload=None):
    return httpx.Response(status, json=payload or {}, request=request)


@pytest.mark.asyncio
async def test_task_pull_request_is_draft_scoped_to_task_branch_and_default_base():
    task_id = str(uuid4())
    context = {"task_id": task_id, "workspace_id": str(uuid4())}
    calls = []

    def handler(request):
        calls.append(request)
        if request.method == "GET" and request.url.path == f"/repos/{REPO}":
            return response(request, payload={"default_branch": "main"})
        if request.method == "POST" and request.url.path == f"/repos/{REPO}/pulls":
            body = json.loads(request.content)
            assert body == {
                "title": "Implement coding improvements",
                "head": f"maximoinyasi486-bit:tiger-ai/{task_id}",
                "base": "main",
                "body": "Automated coding task summary",
                "draft": True,
            }
            return response(request, status=201, payload={
                "number": 42,
                "html_url": "https://github.com/" + REPO + "/pull/42",
                "state": "open",
                "draft": True,
            })
        raise AssertionError(request.url)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        service = GitHubRepositoryService({REPO}, token="server-token", client=client)
        gateway = ToolGateway()
        register_github_repository_tools(gateway, service)
        arguments = {
            "repository": REPO,
            "title": "Implement coding improvements",
            "body": "Automated coding task summary",
        }

        with pytest.raises(ApprovalRequired):
            await gateway.invoke("github.repo.pull_request.create", arguments, context=context)
        assert calls == []

        result = await gateway.invoke(
            "github.repo.pull_request.create", arguments, approved=True, context=context,
        )

    assert result == {
        "repository": REPO,
        "number": 42,
        "url": "https://github.com/" + REPO + "/pull/42",
        "state": "open",
        "draft": True,
        "base": "main",
        "head": f"tiger-ai/{task_id}",
    }
    assert len(calls) == 2
    assert all(request.headers["Authorization"] == "Bearer server-token" for request in calls)


import pytest


@pytest.mark.asyncio
async def test_task_pull_request_rejects_unallowlisted_repository():
    service = GitHubRepositoryService({REPO}, token="server-token")
    with pytest.raises(PermissionError, match="allowlist"):
        await service.create_task_pull_request(
            "someone/else", "Create a draft PR", "", {"task_id": str(uuid4())},
        )


def test_pull_request_tool_is_not_registered_without_server_side_github_token():
    gateway = ToolGateway()
    service = GitHubRepositoryService({REPO}, token=None)
    register_github_repository_tools(gateway, service)
    names = {spec.name for spec in gateway.describe()}
    assert "github.repo.pull_request.create" not in names
