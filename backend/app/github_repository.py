"""Least-privilege GitHub repository read and task-branch write tools."""
from __future__ import annotations

import base64
import os
import re
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import quote
from uuid import UUID

import httpx
from pydantic import BaseModel, ConfigDict, Field

from .tool_gateway import RiskLevel, ToolGateway, ToolSpec


GITHUB_API = "https://api.github.com"
MAX_REPOSITORY_FILES = 200
MAX_SOURCE_BYTES = 48 * 1024
MAX_WRITE_BYTES = 48 * 1024
MAX_PATCH_FILES = 20
MAX_PATCH_BYTES = 256 * 1024
_REPOSITORY_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")
_SENSITIVE_NAMES = {
    ".env", ".git", ".ssh", ".aws", ".azure", ".kube", ".gnupg",
    ".npmrc", ".pypirc", ".netrc", "secrets", "credentials",
    "id_rsa", "id_ed25519", "authorized_keys", "known_hosts",
}
_SENSITIVE_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".p7b", ".p7c", ".crt", ".cer", ".der"}


def _safe_repository(value: str) -> str:
    if not isinstance(value, str) or not _REPOSITORY_PATTERN.fullmatch(value):
        raise ValueError("Repository must use owner/name format")
    return value


def _safe_repository_path(value: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 512 or "\x00" in value or "\\" in value:
        raise ValueError("Repository file path is invalid")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        raise PermissionError("Absolute paths and relative traversal are not allowed")
    parts = tuple(part.lower() for part in path.parts)
    if any(part in _SENSITIVE_NAMES or part.startswith(".env.") for part in parts):
        raise PermissionError("Credential and secret paths are blocked")
    if path.suffix.lower() in _SENSITIVE_SUFFIXES:
        raise PermissionError("Credential and secret files are blocked")
    return path.as_posix()


class RepositoryArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    repository: str = Field(min_length=3, max_length=201)


class RepositoryFileArguments(RepositoryArguments):
    path: str = Field(min_length=1, max_length=512)
    ref: str | None = Field(default=None, min_length=1, max_length=200)


class CreateTaskBranchArguments(RepositoryArguments):
    pass


class WriteRepositoryFileArguments(RepositoryArguments):
    path: str = Field(min_length=1, max_length=512)
    branch: str = Field(min_length=1, max_length=100)
    content: str = Field(max_length=MAX_WRITE_BYTES)
    message: str = Field(min_length=5, max_length=200)


class CreateTaskPullRequestArguments(RepositoryArguments):
    title: str = Field(min_length=5, max_length=200)
    body: str = Field(default="", max_length=10_000)


class RepositoryPatchFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=512)
    content: str = Field(max_length=MAX_PATCH_BYTES)


class ApplyRepositoryPatchArguments(RepositoryArguments):
    message: str = Field(min_length=5, max_length=200)
    files: list[RepositoryPatchFile] = Field(min_length=1, max_length=MAX_PATCH_FILES)


class GitHubRepositoryService:
    """Read allowlisted repositories and write only to task-scoped branches."""

    def __init__(
        self,
        allowed_repositories: set[str],
        *,
        token: str | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.allowed_repositories = {_safe_repository(item).lower() for item in allowed_repositories}
        self.token = token.strip() if token and token.strip() else None
        self._client = client

    @classmethod
    def from_env(cls) -> "GitHubRepositoryService | None":
        allowed = {
            item.strip().lower()
            for item in os.getenv("TIGER_AI_GITHUB_ALLOWED_REPOS", "").split(",")
            if item.strip()
        }
        if not allowed:
            return None
        return cls(allowed, token=os.getenv("TIGER_AI_GITHUB_TOKEN"))

    def _check_repository(self, repository: str) -> str:
        normalized = _safe_repository(repository)
        if normalized.lower() not in self.allowed_repositories:
            raise PermissionError("Repository is not in the TIGER AI allowlist")
        return normalized

    def _headers(self, *, write: bool = False) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if write and not self.token:
            raise PermissionError("GitHub write access is not configured on the server")
        return headers

    async def _request(self, method: str, path: str, *, write: bool = False,
                       params: dict[str, str] | None = None,
                       json_body: dict[str, Any] | None = None) -> dict[str, Any]:
        url = f"{GITHUB_API}{path}"
        headers = self._headers(write=write)
        if self._client is not None:
            response = await self._client.request(
                method, url, headers=headers, params=params, json=json_body,
                timeout=15, follow_redirects=False,
            )
        else:
            async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
                response = await client.request(
                    method, url, headers=headers, params=params, json=json_body,
                )
        if response.status_code == 404:
            raise FileNotFoundError("GitHub repository resource was not found")
        if response.status_code == 409:
            raise ValueError("GitHub reported a repository conflict")
        if response.status_code >= 400:
            raise RuntimeError(f"GitHub API request failed (HTTP {response.status_code})")
        if response.status_code == 204 or not response.content:
            return {}
        try:
            payload = response.json()
        except ValueError as error:
            raise RuntimeError("GitHub API returned an invalid response") from error
        if not isinstance(payload, dict):
            raise RuntimeError("GitHub API returned an unexpected response")
        return payload

    async def inspect(self, repository: str) -> dict[str, Any]:
        repo = self._check_repository(repository)
        metadata = await self._request("GET", f"/repos/{repo}")
        default_branch = metadata.get("default_branch")
        if not isinstance(default_branch, str) or not default_branch:
            raise RuntimeError("GitHub repository has no readable default branch")
        tree = await self._request(
            "GET",
            f"/repos/{repo}/git/trees/{quote(default_branch, safe='')}",
            params={"recursive": "1"},
        )
        rows = tree.get("tree", [])
        if not isinstance(rows, list):
            raise RuntimeError("GitHub returned an invalid repository tree")
        files = []
        instructions = []
        for item in rows:
            if not isinstance(item, dict) or item.get("type") != "blob":
                continue
            path = item.get("path")
            if not isinstance(path, str):
                continue
            try:
                safe_path = _safe_repository_path(path)
            except (ValueError, PermissionError):
                continue
            if any(part in {"node_modules", ".venv", "venv", "__pycache__", "vendor", "dist", "build"} for part in PurePosixPath(safe_path).parts):
                continue
            row = {"path": safe_path, "bytes": item.get("size")}
            if len(files) < MAX_REPOSITORY_FILES:
                files.append(row)
            if PurePosixPath(safe_path).name.lower() in {"agents.md", "readme.md", "contributing.md"} or PurePosixPath(safe_path).name.lower().startswith("agents."):
                instructions.append(safe_path)
        return {
            "repository": repo,
            "default_branch": default_branch,
            "description": metadata.get("description"),
            "files": files,
            "file_count_returned": len(files),
            "tree_truncated": bool(tree.get("truncated")) or len(rows) > MAX_REPOSITORY_FILES,
            "instruction_files": sorted(set(instructions))[:50],
        }

    async def read_file(self, repository: str, path: str, ref: str | None = None) -> dict[str, Any]:
        repo = self._check_repository(repository)
        safe_path = _safe_repository_path(path)
        params = {"ref": ref} if ref else None
        payload = await self._request(
            "GET",
            f"/repos/{repo}/contents/{quote(safe_path, safe='/')}",
            params=params,
        )
        if payload.get("type") != "file":
            raise ValueError("Repository path is not a file")
        size = payload.get("size")
        if not isinstance(size, int) or size > MAX_SOURCE_BYTES:
            raise ValueError(f"Repository text files are limited to {MAX_SOURCE_BYTES} bytes")
        if payload.get("encoding") != "base64" or not isinstance(payload.get("content"), str):
            raise ValueError("GitHub file is not available as bounded base64 text")
        try:
            decoded = base64.b64decode(payload["content"], validate=False)
            content = decoded.decode("utf-8")
        except (ValueError, UnicodeDecodeError) as error:
            raise ValueError("Only UTF-8 text repository files can be read") from error
        if len(decoded) > MAX_SOURCE_BYTES:
            raise ValueError(f"Repository text files are limited to {MAX_SOURCE_BYTES} bytes")
        return {
            "repository": repo,
            "path": safe_path,
            "ref": ref or payload.get("html_url"),
            "content": content,
            "bytes": len(decoded),
            "sha": payload.get("sha"),
        }

    @staticmethod
    def _task_branch(context: dict[str, Any]) -> str:
        try:
            task_id = UUID(str(context["task_id"]))
        except (KeyError, ValueError, TypeError) as error:
            raise PermissionError("Trusted task context is required for branch operations") from error
        return f"tiger-ai/{task_id}"

    async def create_task_branch(self, repository: str, context: dict[str, Any]) -> dict[str, Any]:
        repo = self._check_repository(repository)
        branch = self._task_branch(context)
        metadata = await self._request("GET", f"/repos/{repo}")
        default_branch = metadata.get("default_branch")
        if not isinstance(default_branch, str) or not default_branch:
            raise RuntimeError("GitHub repository has no readable default branch")
        source = await self._request(
            "GET",
            f"/repos/{repo}/git/ref/heads/{quote(default_branch, safe='')}",
        )
        source_sha = source.get("object", {}).get("sha")
        if not isinstance(source_sha, str):
            raise RuntimeError("GitHub default branch reference is invalid")
        try:
            created = await self._request(
                "POST",
                f"/repos/{repo}/git/refs",
                write=True,
                json_body={"ref": f"refs/heads/{branch}", "sha": source_sha},
            )
            result_sha = created.get("object", {}).get("sha", source_sha)
            return {"repository": repo, "branch": branch, "created": True, "commit_sha": result_sha}
        except RuntimeError as error:
            if "HTTP 422" not in str(error):
                raise
            existing = await self._request(
                "GET",
                f"/repos/{repo}/git/ref/heads/{quote(branch, safe='')}",
            )
            return {
                "repository": repo,
                "branch": branch,
                "created": False,
                "commit_sha": existing.get("object", {}).get("sha"),
            }

    async def create_task_pull_request(
        self, repository: str, title: str, body: str, context: dict[str, Any],
    ) -> dict[str, Any]:
        repo = self._check_repository(repository)
        task_branch = self._task_branch(context)
        # The PR target is deliberately fixed to the repository's default branch.
        metadata = await self._request("GET", f"/repos/{repo}")
        base_branch = metadata.get("default_branch")
        if not isinstance(base_branch, str) or not base_branch:
            raise RuntimeError("GitHub repository has no readable default branch")
        owner = repo.split("/", 1)[0]
        payload = await self._request(
            "POST",
            f"/repos/{repo}/pulls",
            write=True,
            json_body={
                "title": title,
                "head": f"{owner}:{task_branch}",
                "base": base_branch,
                "body": body,
                "draft": True,
            },
        )
        number = payload.get("number")
        html_url = payload.get("html_url")
        if not isinstance(number, int) or not isinstance(html_url, str):
            raise RuntimeError("GitHub did not return a valid draft pull request")
        return {
            "repository": repo,
            "number": number,
            "url": html_url,
            "state": payload.get("state"),
            "draft": payload.get("draft", True),
            "base": base_branch,
            "head": task_branch,
        }

    async def apply_patch(
        self, repository: str, files: list[dict[str, str]], message: str,
        context: dict[str, Any],
    ) -> dict[str, Any]:
        repo = self._check_repository(repository)
        task_branch = self._task_branch(context)
        if not files or len(files) > MAX_PATCH_FILES:
            raise ValueError(f"A patch must contain 1 to {MAX_PATCH_FILES} files")
        tree_entries = []
        seen_paths: set[str] = set()
        total_bytes = 0
        for item in files:
            safe_path = _safe_repository_path(item["path"])
            if safe_path in seen_paths:
                raise ValueError("A patch cannot contain duplicate file paths")
            seen_paths.add(safe_path)
            encoded = item["content"].encode("utf-8")
            total_bytes += len(encoded)
            if total_bytes > MAX_PATCH_BYTES:
                raise ValueError(f"Combined patch content is limited to {MAX_PATCH_BYTES} bytes")
            tree_entries.append({
                "path": safe_path,
                "mode": "100644",
                "type": "blob",
                "content": item["content"],
            })

        reference = await self._request(
            "GET",
            f"/repos/{repo}/git/ref/heads/{quote(task_branch, safe='')}",
        )
        parent_sha = reference.get("object", {}).get("sha")
        if not isinstance(parent_sha, str):
            raise RuntimeError("Task branch does not have a valid commit")
        parent = await self._request("GET", f"/repos/{repo}/git/commits/{quote(parent_sha, safe='')}")
        base_tree_sha = parent.get("tree", {}).get("sha")
        if not isinstance(base_tree_sha, str):
            raise RuntimeError("Task branch commit does not have a valid tree")
        tree = await self._request(
            "POST",
            f"/repos/{repo}/git/trees",
            write=True,
            json_body={"base_tree": base_tree_sha, "tree": tree_entries},
        )
        tree_sha = tree.get("sha")
        if not isinstance(tree_sha, str):
            raise RuntimeError("GitHub did not return a patch tree")
        commit = await self._request(
            "POST",
            f"/repos/{repo}/git/commits",
            write=True,
            json_body={
                "message": message,
                "tree": tree_sha,
                "parents": [parent_sha],
            },
        )
        commit_sha = commit.get("sha")
        if not isinstance(commit_sha, str):
            raise RuntimeError("GitHub did not return a patch commit")
        # force=false is essential: a concurrent branch update must fail, not overwrite.
        await self._request(
            "PATCH",
            f"/repos/{repo}/git/refs/heads/{quote(task_branch, safe='')}",
            write=True,
            json_body={"sha": commit_sha, "force": False},
        )
        return {
            "repository": repo,
            "branch": task_branch,
            "commit_sha": commit_sha,
            "files_changed": len(tree_entries),
            "paths": [entry["path"] for entry in tree_entries],
            "bytes_written": total_bytes,
            "atomic_commit": True,
        }

    async def write_file(self, repository: str, path: str, branch: str,
                         content: str, message: str, context: dict[str, Any]) -> dict[str, Any]:
        repo = self._check_repository(repository)
        safe_path = _safe_repository_path(path)
        expected_branch = self._task_branch(context)
        if branch != expected_branch:
            raise PermissionError("Repository writes are restricted to this task's tiger-ai branch")
        encoded = content.encode("utf-8")
        if len(encoded) > MAX_WRITE_BYTES:
            raise ValueError(f"Repository writes are limited to {MAX_WRITE_BYTES} bytes")
        endpoint = f"/repos/{repo}/contents/{quote(safe_path, safe='/')}"
        body: dict[str, Any] = {
            "message": message,
            "content": base64.b64encode(encoded).decode("ascii"),
            "branch": expected_branch,
        }
        try:
            existing = await self._request("GET", endpoint, params={"ref": expected_branch})
            if isinstance(existing.get("sha"), str):
                body["sha"] = existing["sha"]
        except FileNotFoundError:
            pass
        result = await self._request("PUT", endpoint, write=True, json_body=body)
        commit = result.get("commit", {})
        return {
            "repository": repo,
            "path": safe_path,
            "branch": expected_branch,
            "commit_sha": commit.get("sha"),
            "content_sha": result.get("content", {}).get("sha"),
            "bytes_written": len(encoded),
        }


def register_github_repository_tools(
    gateway: ToolGateway,
    service: GitHubRepositoryService | None = None,
) -> GitHubRepositoryService | None:
    """Register allowlisted repository reads and optional approval-gated branch writes."""
    service = service or GitHubRepositoryService.from_env()
    if service is None:
        return None

    async def inspect_repository(arguments):
        return await service.inspect(arguments["repository"])

    async def read_repository_file(arguments):
        return await service.read_file(arguments["repository"], arguments["path"], arguments["ref"])

    gateway.register(
        ToolSpec(
            name="github.repo.inspect",
            description="Inspect an allowlisted GitHub repository tree and discover AGENTS.md/README instructions.",
            risk=RiskLevel.READ_ONLY,
            max_result_bytes=65_536,
        ),
        RepositoryArguments,
        inspect_repository,
    )
    gateway.register(
        ToolSpec(
            name="github.repo.read_file",
            description="Read a bounded UTF-8 text file from an allowlisted GitHub repository and ref.",
            risk=RiskLevel.READ_ONLY,
            max_result_bytes=65_536,
        ),
        RepositoryFileArguments,
        read_repository_file,
    )

    if service.token:
        async def create_branch(arguments, context):
            return await service.create_task_branch(arguments["repository"], context)

        async def write_repository_file(arguments, context):
            return await service.write_file(
                arguments["repository"], arguments["path"], arguments["branch"],
                arguments["content"], arguments["message"], context,
            )

        async def create_pull_request(arguments, context):
            return await service.create_task_pull_request(
                arguments["repository"], arguments["title"], arguments["body"], context,
            )

        async def apply_repository_patch(arguments, context):
            return await service.apply_patch(
                arguments["repository"],
                [item.model_dump() for item in arguments["files"]],
                arguments["message"],
                context,
            )

        gateway.register(
            ToolSpec(
                name="github.repo.branch.create",
                description="Create this task's isolated tiger-ai/<task UUID> branch from the repository default branch; requires user approval.",
                risk=RiskLevel.REVERSIBLE,
                requires_approval=True,
                max_result_bytes=4096,
            ),
            CreateTaskBranchArguments,
            create_branch,
            contextual=True,
        )
        gateway.register(
            ToolSpec(
                name="github.repo.patch.apply",
                description="Apply up to 20 UTF-8 text-file changes as one atomic commit on this task's tiger-ai branch; requires user approval.",
                risk=RiskLevel.REVERSIBLE,
                requires_approval=True,
                max_result_bytes=8192,
            ),
            ApplyRepositoryPatchArguments,
            apply_repository_patch,
            contextual=True,
        )
        gateway.register(
            ToolSpec(
                name="github.repo.pull_request.create",
                description="Create a draft pull request from this task's tiger-ai branch to the repository default branch; requires user approval.",
                risk=RiskLevel.HIGH_IMPACT,
                requires_approval=True,
                max_result_bytes=4096,
            ),
            CreateTaskPullRequestArguments,
            create_pull_request,
            contextual=True,
        )
        gateway.register(
            ToolSpec(
                name="github.repo.file.write",
                description="Create or update a UTF-8 file only on this task's tiger-ai branch; requires user approval.",
                risk=RiskLevel.REVERSIBLE,
                requires_approval=True,
                max_result_bytes=4096,
            ),
            WriteRepositoryFileArguments,
            write_repository_file,
            contextual=True,
        )
    return service
