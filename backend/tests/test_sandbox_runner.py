import json
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from backend.app.sandbox_runner import DockerSandboxRunner, register_workspace_test_runner_tool
from backend.app.tool_gateway import ApprovalRequired, RiskLevel, ToolGateway
from backend.app.workspace_files import WorkspaceFileService


def workspace_context():
    return {"workspace_id": str(uuid4()), "task_id": str(uuid4())}


def docker_response(request, status=200, payload=None, content=None):
    if content is not None:
        return httpx.Response(status, content=content, request=request)
    return httpx.Response(status, json=payload or {}, request=request)


@pytest.mark.asyncio
async def test_docker_test_runner_uses_fixed_hardened_container_and_cleans_up(tmp_path):
    files = WorkspaceFileService(tmp_path)
    context = workspace_context()
    files.write_text(context, "tests/test_demo.py", "def test_ok(): assert True\n")
    workspace_root = files.root / context["workspace_id"]
    (workspace_root / ".env").write_text("MODEL_API_KEY=must-not-enter-sandbox", encoding="utf-8")
    requests = []

    def handler(request):
        requests.append(request)
        if request.method == "POST" and request.url.path == "/v1.45/containers/create":
            body = json.loads(request.content)
            assert body["Cmd"] == [
                "python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "pytest_asyncio.plugin",
                f"/workspace/tests/test_demo.py",
            ]
            host = body["HostConfig"]
            assert host["NetworkMode"] == "none"
            assert host["ReadonlyRootfs"] is True
            assert host["CapDrop"] == ["ALL"]
            assert host["SecurityOpt"] == ["no-new-privileges:true"]
            assert host["Memory"] == 536870912
            assert host["NanoCpus"] == 500000000
            assert host["PidsLimit"] == 128
            assert host["LogConfig"] == {
                "Type": "json-file",
                "Config": {"max-size": "1m", "max-file": "1"},
            }
            assert host["Mounts"][0]["ReadOnly"] is True
            snapshot = Path(host["Mounts"][0]["Source"])
            assert snapshot != workspace_root
            assert (snapshot / "tests/test_demo.py").is_file()
            assert not (snapshot / ".env").exists()
            assert body["User"] == "65534:65534"
            assert "PYTEST_DISABLE_PLUGIN_AUTOLOAD=1" in body["Env"]
            return docker_response(request, status=201, payload={"Id": "container-123"})
        if request.method == "POST" and request.url.path == "/v1.45/containers/container-123/start":
            return docker_response(request, status=204)
        if request.method == "POST" and request.url.path == "/v1.45/containers/container-123/wait":
            return docker_response(request, payload={"StatusCode": 0})
        if request.method == "GET" and request.url.path == "/v1.45/containers/container-123/logs":
            return docker_response(request, content=b"2 passed in 0.01s\n")
        if request.method == "DELETE" and request.url.path == "/v1.45/containers/container-123":
            return docker_response(request, status=204)
        raise AssertionError((request.method, request.url))

    async with httpx.AsyncClient(base_url="http://docker", transport=httpx.MockTransport(handler)) as client:
        runner = DockerSandboxRunner(
            files, socket_path="/var/run/docker.sock", image="tiger-ai-test-sandbox:1",
            client=client,
        )
        result = await runner.run(context, "tests/test_demo.py", timeout_seconds=20)

    assert result == {
        "status": "passed",
        "exit_code": 0,
        "timeout_seconds": 20,
        "output": "2 passed in 0.01s\n",
        "output_truncated": False,
        "sandbox": "docker_network_disabled",
    }
    assert [request.method for request in requests] == ["POST", "POST", "POST", "GET", "DELETE"]


@pytest.mark.asyncio
async def test_test_runner_tool_requires_approval_before_docker_api_access(tmp_path):
    files = WorkspaceFileService(tmp_path)
    context = workspace_context()
    files.write_text(context, "tests/test_demo.py", "def test_ok(): pass\n")
    calls = []

    def handler(request):
        calls.append(request)
        if request.url.path.endswith("/containers/create"):
            return docker_response(request, status=201, payload={"Id": "c1"})
        if request.url.path.endswith("/start"):
            return docker_response(request, status=204)
        if request.url.path.endswith("/wait"):
            return docker_response(request, payload={"StatusCode": 0})
        if request.url.path.endswith("/logs"):
            return docker_response(request, content=b"1 passed\n")
        if request.method == "DELETE":
            return docker_response(request, status=204)
        raise AssertionError(request.url)

    async with httpx.AsyncClient(base_url="http://docker", transport=httpx.MockTransport(handler)) as client:
        gateway = ToolGateway()
        runner = DockerSandboxRunner(files, socket_path="/var/run/docker.sock", image="sandbox:1", client=client)
        register_workspace_test_runner_tool(gateway, runner)
        spec = next(item for item in gateway.describe() if item.name == "coding.tests.run")
        assert spec.risk is RiskLevel.HIGH_IMPACT
        assert spec.requires_approval is True

        with pytest.raises(ApprovalRequired):
            await gateway.invoke("coding.tests.run", {}, context=context)
        assert calls == []

        result = await gateway.invoke("coding.tests.run", {}, approved=True, context=context)

    assert result["status"] == "passed"
    assert len(calls) == 5


@pytest.mark.asyncio
async def test_test_runner_rejects_paths_outside_tests_and_symlinks(tmp_path):
    files = WorkspaceFileService(tmp_path)
    context = workspace_context()
    files.write_text(context, "tests/test_demo.py", "def test_ok(): pass\n")
    files.write_text(context, "src/not_a_test.py", "print('no')\n")
    root = files.root / context["workspace_id"]
    outside = tmp_path / "outside.py"
    outside.write_text("def test_bad(): pass\n")
    (root / "tests" / "linked.py").symlink_to(outside)

    runner = DockerSandboxRunner(files, socket_path="/var/run/docker.sock", image="sandbox:1")
    with pytest.raises(PermissionError, match="tests/"):
        await runner.run(context, "src/not_a_test.py")
    with pytest.raises(PermissionError, match="Symbolic links"):
        await runner.run(context, "tests/linked.py")
    with pytest.raises(PermissionError, match="tests/"):
        await runner.run(context, "../outside.py")


def test_runner_is_disabled_without_explicit_docker_socket_and_image(tmp_path, monkeypatch):
    monkeypatch.delenv("TIGER_AI_SANDBOX_DOCKER_SOCKET", raising=False)
    monkeypatch.delenv("TIGER_AI_SANDBOX_IMAGE", raising=False)
    assert DockerSandboxRunner.from_env(WorkspaceFileService(tmp_path)) is None


@pytest.mark.asyncio
async def test_test_runner_kills_and_removes_container_after_timeout(tmp_path):
    import asyncio

    files = WorkspaceFileService(tmp_path)
    context = workspace_context()
    files.write_text(context, "tests/test_slow.py", "def test_slow(): pass\\n")
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path))
        if request.url.path.endswith("/containers/create"):
            return docker_response(request, status=201, payload={"Id": "slow-container"})
        if request.url.path.endswith("/start"):
            return docker_response(request, status=204)
        if request.url.path.endswith("/kill") or request.method == "DELETE":
            return docker_response(request, status=204)
        raise AssertionError(request.url)

    async with httpx.AsyncClient(
        base_url="http://docker",
        transport=httpx.MockTransport(handler),
        timeout=5,
    ) as client:
        runner = DockerSandboxRunner(files, socket_path="/var/run/docker.sock", image="sandbox:1", client=client)
        original_request = runner._request

        async def slow_wait(http_client, method, path, *, json_body=None):
            if path.endswith("/wait?condition=not-running"):
                await asyncio.sleep(2)
            return await original_request(http_client, method, path, json_body=json_body)

        runner._request = slow_wait
        result = await runner.run(context, "tests/test_slow.py", timeout_seconds=1)

    assert result["status"] == "timeout"
    assert ("POST", "/v1.45/containers/slow-container/kill") in calls
    assert ("DELETE", "/v1.45/containers/slow-container") in calls
