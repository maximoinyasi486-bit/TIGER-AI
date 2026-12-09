"""Docker Engine-backed isolated pytest execution for trusted workspaces.

The runner is opt-in and requires a local Docker Engine Unix socket plus a
prebuilt sandbox image. No shell command or image is accepted from the model.
"""
from __future__ import annotations

import asyncio
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
from pydantic import BaseModel, ConfigDict, Field

from .tool_gateway import RiskLevel, ToolGateway, ToolSpec
from .workspace_files import WorkspaceFileService


MAX_TEST_TIMEOUT_SECONDS = 120
MAX_LOG_BYTES = 24_000
MAX_SNAPSHOT_FILES = 2_000
MAX_SNAPSHOT_FILE_BYTES = 2 * 1024 * 1024
MAX_SNAPSHOT_TOTAL_BYTES = 50 * 1024 * 1024
_IGNORED_SNAPSHOT_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "dist", "build", "target", "vendor"}
_TEST_PATH = re.compile(r"^tests(?:/[A-Za-z0-9_.-]+)*$")
_DOCKER_API_VERSION = "v1.45"


class TestRunArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(default="tests", min_length=5, max_length=240)
    timeout_seconds: int = Field(default=60, ge=1, le=MAX_TEST_TIMEOUT_SECONDS)


class DockerSandboxError(RuntimeError):
    """The isolated runner could not create or complete a sandbox."""


class DockerSandboxRunner:
    """Execute only pytest inside a constrained, network-disabled container."""

    def __init__(
        self,
        files: WorkspaceFileService,
        *,
        socket_path: str,
        image: str,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not socket_path.startswith("/") or "\x00" in socket_path:
            raise ValueError("Docker Engine must be addressed through an absolute Unix socket")
        if not image or len(image) > 256 or any(char.isspace() for char in image):
            raise ValueError("A valid prebuilt sandbox image is required")
        self._files = files
        self._socket_path = socket_path
        self._image = image
        self._client = client

    @classmethod
    def from_env(cls, files: WorkspaceFileService) -> "DockerSandboxRunner | None":
        socket_path = os.getenv("TIGER_AI_SANDBOX_DOCKER_SOCKET", "").strip()
        image = os.getenv("TIGER_AI_SANDBOX_IMAGE", "").strip()
        if not socket_path or not image:
            return None
        return cls(files, socket_path=socket_path, image=image)

    def _validate_test_path(self, context: dict[str, Any], raw_path: str) -> Path:
        if not _TEST_PATH.fullmatch(raw_path) or any(part in {".", ".."} for part in raw_path.split("/")):
            raise PermissionError("Only test paths beneath the workspace tests/ directory are allowed")
        workspace_id = self._files._workspace_id(context)
        root = self._files._root_for(workspace_id)
        candidate = root
        for part in raw_path.split("/"):
            candidate = candidate / part
            if candidate.is_symlink():
                raise PermissionError("Symbolic links are not allowed in test paths")
        resolved = candidate.resolve(strict=True)
        if not resolved.is_relative_to(root) or not (resolved.is_file() or resolved.is_dir()):
            raise PermissionError("Test path must remain inside the workspace tests/ directory")
        if resolved.is_file() and resolved.suffix != ".py":
            raise ValueError("Only Python test files can be executed")
        if resolved.is_dir() and resolved != (root / "tests").resolve():
            raise PermissionError("Nested test directories are not accepted as a test root")
        return root

    def _copy_workspace_snapshot(self, source: Path, destination: Path) -> tuple[int, int]:
        """Copy only bounded, non-sensitive regular files into a disposable mount."""
        files_copied = 0
        bytes_copied = 0
        for current, directories, filenames in os.walk(source, topdown=True, followlinks=False):
            current_path = Path(current)
            safe_directories = []
            for name in sorted(directories):
                candidate = current_path / name
                relative = candidate.relative_to(source)
                if name.lower() in _IGNORED_SNAPSHOT_DIRS or self._files._is_sensitive(relative):
                    continue
                if candidate.is_symlink():
                    continue
                safe_directories.append(name)
                (destination / relative).mkdir(parents=True, exist_ok=True)
            directories[:] = safe_directories

            for name in sorted(filenames):
                candidate = current_path / name
                relative = candidate.relative_to(source)
                if candidate.is_symlink() or self._files._is_sensitive(relative):
                    continue
                try:
                    metadata = candidate.stat()
                except OSError:
                    continue
                if not candidate.is_file():
                    continue
                if metadata.st_size > MAX_SNAPSHOT_FILE_BYTES:
                    raise ValueError(f"Workspace file exceeds the {MAX_SNAPSHOT_FILE_BYTES}-byte sandbox snapshot limit")
                files_copied += 1
                bytes_copied += metadata.st_size
                if files_copied > MAX_SNAPSHOT_FILES or bytes_copied > MAX_SNAPSHOT_TOTAL_BYTES:
                    raise ValueError("Workspace exceeds the bounded sandbox snapshot limits")
                target = destination / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(candidate, target)
                os.chmod(target, 0o444)

        for current, directories, _ in os.walk(destination, topdown=False):
            for name in directories:
                os.chmod(Path(current) / name, 0o755)
            os.chmod(current, 0o755)
        os.chmod(destination, 0o755)
        return files_copied, bytes_copied

    async def _request(
        self, client: httpx.AsyncClient, method: str, path: str, *,
        json_body: dict[str, Any] | None = None,
    ) -> httpx.Response:
        response = await client.request(method, f"/{_DOCKER_API_VERSION}{path}", json=json_body)
        if response.status_code >= 400:
            raise DockerSandboxError(f"Docker Engine rejected sandbox request (HTTP {response.status_code})")
        return response

    async def run(
        self, context: dict[str, Any], path: str = "tests", timeout_seconds: int = 60,
    ) -> dict[str, Any]:
        workspace_root = self._validate_test_path(context, path)
        snapshot = tempfile.TemporaryDirectory(prefix="tiger-ai-sandbox-")
        snapshot_root = Path(snapshot.name)
        container_id: str | None = None
        created = False
        client = self._client
        owns_client = client is None
        if client is None:
            transport = httpx.AsyncHTTPTransport(uds=self._socket_path)
            client = httpx.AsyncClient(
                base_url="http://docker",
                transport=transport,
                timeout=httpx.Timeout(10.0, read=timeout_seconds + 10),
            )
        try:
            self._copy_workspace_snapshot(workspace_root, snapshot_root)
            create = await self._request(
                client,
                "POST",
                "/containers/create",
                json_body={
                    "Image": self._image,
                    "Cmd": ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "pytest_asyncio.plugin", f"/workspace/{path}"],
                    "WorkingDir": "/workspace",
                    "User": "65534:65534",
                    "Tty": True,
                    "Env": [
                        "HOME=/tmp",
                        "TMPDIR=/tmp",
                        "PYTHONDONTWRITEBYTECODE=1",
                        "PYTEST_DISABLE_PLUGIN_AUTOLOAD=1",
                    ],
                    "HostConfig": {
                        "NetworkMode": "none",
                        "ReadonlyRootfs": True,
                        "CapDrop": ["ALL"],
                        "SecurityOpt": ["no-new-privileges:true"],
                        "Memory": 536870912,
                        "NanoCpus": 500000000,
                        "PidsLimit": 128,
                        "LogConfig": {
                            "Type": "json-file",
                            "Config": {"max-size": "1m", "max-file": "1"},
                        },
                        "ReadonlyPaths": ["/proc/bus", "/proc/fs", "/proc/irq", "/proc/sys", "/proc/sysrq-trigger"],
                        "Tmpfs": {"/tmp": "rw,noexec,nosuid,nodev,size=64m"},
                        "Mounts": [{
                            "Type": "bind",
                            "Source": str(snapshot_root),
                            "Target": "/workspace",
                            "ReadOnly": True,
                            "BindOptions": {"Propagation": "rprivate"},
                        }],
                    },
                },
            )
            container_id = create.json().get("Id")
            if not isinstance(container_id, str) or not container_id:
                raise DockerSandboxError("Docker Engine did not return a container ID")
            created = True
            await self._request(client, "POST", f"/containers/{quote(container_id, safe='')}/start")
            try:
                waited = await asyncio.wait_for(
                    self._request(
                        client, "POST",
                        f"/containers/{quote(container_id, safe='')}/wait?condition=not-running",
                    ),
                    timeout=timeout_seconds,
                )
            except asyncio.TimeoutError:
                try:
                    await self._request(client, "POST", f"/containers/{quote(container_id, safe='')}/kill")
                except Exception:
                    pass
                return {
                    "status": "timeout",
                    "exit_code": None,
                    "timeout_seconds": timeout_seconds,
                    "output": "Test execution exceeded its time limit; the sandbox was terminated.",
                    "sandbox": "docker_network_disabled",
                }
            exit_code = waited.json().get("StatusCode")
            if not isinstance(exit_code, int):
                raise DockerSandboxError("Docker Engine returned an invalid container exit status")
            logs = await self._request(
                client, "GET",
                f"/containers/{quote(container_id, safe='')}/logs?stdout=1&stderr=1&tail=250",
            )
            output = logs.content[:MAX_LOG_BYTES].decode("utf-8", errors="replace")
            return {
                "status": "passed" if exit_code == 0 else "failed",
                "exit_code": exit_code,
                "timeout_seconds": timeout_seconds,
                "output": output,
                "output_truncated": len(logs.content) > MAX_LOG_BYTES,
                "sandbox": "docker_network_disabled",
            }
        finally:
            if created and container_id:
                try:
                    await self._request(
                        client, "DELETE",
                        f"/containers/{quote(container_id, safe='')}?force=true&v=true",
                    )
                except Exception:
                    # Cleanup is best effort; never mask the primary execution result.
                    pass
            snapshot.cleanup()
            if owns_client:
                await client.aclose()


def register_workspace_test_runner_tool(
    gateway: ToolGateway,
    runner: DockerSandboxRunner,
) -> None:
    """Register the fixed-command test runner as high-impact and approval-gated."""

    async def run_tests(arguments, context):
        return await runner.run(
            context,
            arguments["path"],
            arguments["timeout_seconds"],
        )

    gateway.register(
        ToolSpec(
            name="coding.tests.run",
            description=(
                "Run Python tests under tests/ in a Docker sandbox with no network, "
                "read-only workspace, no Linux capabilities, non-root user and strict resource limits. "
                "Only the fixed pytest command is supported and explicit user approval is required."
            ),
            risk=RiskLevel.HIGH_IMPACT,
            requires_approval=True,
            timeout_seconds=MAX_TEST_TIMEOUT_SECONDS + 20,
            max_result_bytes=MAX_LOG_BYTES + 2048,
        ),
        TestRunArguments,
        run_tests,
        contextual=True,
    )
