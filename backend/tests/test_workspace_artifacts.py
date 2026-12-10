import io
import uuid

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.task_store import SQLiteTaskStore
from backend.app.tool_gateway import ApprovalRequired, ToolGateway
from backend.app.workspace_artifacts import (
    MAX_ARTIFACT_BYTES,
    WorkspaceArtifactStore,
    register_workspace_artifact_tools,
)
from backend.app.workspace_files import WorkspaceFileService
from backend.app.object_storage import ObjectStorageSettings, S3ObjectStorage


def context():
    return {"workspace_id": str(uuid.uuid4())}


def test_artifact_store_round_trip_and_workspace_isolation(tmp_path):
    files = WorkspaceFileService(tmp_path)
    artifacts = WorkspaceArtifactStore(files)
    alice, bob = context(), context()
    saved = artifacts.save(alice, "notes.txt", b"hello tiger")
    assert saved["bytes"] == 11
    assert len(saved["sha256"]) == 64
    assert artifacts.list_artifacts(alice)[0]["artifact_id"] == saved["artifact_id"]
    blob, metadata = artifacts.get_download(alice, uuid.UUID(saved["artifact_id"]))
    assert blob.read_bytes() == b"hello tiger"
    assert metadata["filename"] == "notes.txt"
    assert artifacts.list_artifacts(bob) == []
    with pytest.raises(FileNotFoundError):
        artifacts.get_download(bob, uuid.UUID(saved["artifact_id"]))


@pytest.mark.parametrize("filename", ["../secrets.txt", ".env", "run.py", "page.html", "vector.svg", "folder\\file.pdf"])
def test_artifact_store_rejects_unsafe_or_executable_extensions(tmp_path, filename):
    with pytest.raises(ValueError):
        WorkspaceArtifactStore(WorkspaceFileService(tmp_path)).save(context(), filename, b"x")


def test_artifact_store_rejects_empty_and_oversized_content(tmp_path):
    artifacts = WorkspaceArtifactStore(WorkspaceFileService(tmp_path))
    with pytest.raises(ValueError, match="empty"):
        artifacts.save(context(), "empty.txt", b"")
    with pytest.raises(ValueError, match="10 MiB"):
        artifacts.save(context(), "large.txt", b"x" * (MAX_ARTIFACT_BYTES + 1))


def register(client, email):
    response = client.post("/auth/register", json={
        "email": email,
        "password": "correct-horse-battery-staple",
    })
    assert response.status_code == 201
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def setup_client(tmp_path, monkeypatch):
    monkeypatch.setenv("TIGER_AI_AUTH_SECRET", "test-secret-value-with-at-least-32-bytes")
    files = WorkspaceFileService(tmp_path / "workspace-files")
    app.state.task_store = SQLiteTaskStore(tmp_path / "artifacts.sqlite3")
    app.state.workspace_files = files
    app.state.artifact_store = WorkspaceArtifactStore(files)
    return TestClient(app)


def test_authenticated_artifact_upload_list_download_and_tenant_isolation(tmp_path, monkeypatch):
    with setup_client(tmp_path, monkeypatch) as client:
        alice = register(client, "artifact-alice@example.com")
        bob = register(client, "artifact-bob@example.com")
        uploaded = client.post("/artifacts?filename=brief.txt", headers=alice, content=b"Project evidence")
        assert uploaded.status_code == 201
        metadata = uploaded.json()
        assert metadata["filename"] == "brief.txt"
        assert metadata["bytes"] == len(b"Project evidence")
        artifact_id = metadata["artifact_id"]
        assert len(client.get("/artifacts", headers=alice).json()) == 1
        assert client.get("/artifacts", headers=bob).json() == []
        assert client.get(f"/artifacts/{artifact_id}/download", headers=bob).status_code == 404
        downloaded = client.get(f"/artifacts/{artifact_id}/download", headers=alice)
        assert downloaded.status_code == 200
        assert downloaded.content == b"Project evidence"
        assert "attachment" in downloaded.headers["content-disposition"]


def test_artifact_upload_requires_auth_and_rejects_unsafe_filename(tmp_path, monkeypatch):
    with setup_client(tmp_path, monkeypatch) as client:
        assert client.post("/artifacts?filename=note.txt", content=b"data").status_code == 401
        alice = register(client, "artifact-safe@example.com")
        assert client.post("/artifacts?filename=../../run.py", headers=alice, content=b"code").status_code == 400
        assert client.post("/artifacts?filename=run.py", headers=alice, content=b"code").status_code == 400


def test_artifact_upload_enforces_streamed_size_limit(tmp_path, monkeypatch):
    with setup_client(tmp_path, monkeypatch) as client:
        alice = register(client, "artifact-size@example.com")
        response = client.post(
            "/artifacts?filename=large.txt",
            headers={**alice, "Content-Length": str(MAX_ARTIFACT_BYTES + 1)},
            content=b"x",
        )
        assert response.status_code == 413


def test_artifact_download_rejects_modified_blob(tmp_path):
    artifacts = WorkspaceArtifactStore(WorkspaceFileService(tmp_path))
    owner = context()
    saved = artifacts.save(owner, "report.txt", b"original content")
    blob, _ = artifacts.get_download(owner, uuid.UUID(saved["artifact_id"]))
    blob.write_bytes(b"tampered content")
    with pytest.raises(PermissionError, match="integrity"):
        artifacts.get_download(owner, uuid.UUID(saved["artifact_id"]))


@pytest.mark.asyncio
async def test_generated_text_artifact_tool_requires_approval_and_is_downloadable(tmp_path):
    files = WorkspaceFileService(tmp_path)
    artifacts = WorkspaceArtifactStore(files)
    gateway = ToolGateway()
    register_workspace_artifact_tools(gateway, artifacts)
    owner = {"task_id": str(uuid.uuid4()), **context()}
    arguments = {"filename": "final-report.md", "content": "# TIGER AI report\\nVerified output."}

    with pytest.raises(ApprovalRequired):
        await gateway.invoke("workspace.artifact.create_text", arguments, context=owner)

    created = await gateway.invoke(
        "workspace.artifact.create_text",
        arguments,
        approved=True,
        context=owner,
    )
    assert created["filename"] == "final-report.md"
    path, metadata = artifacts.get_download(owner, uuid.UUID(created["artifact_id"]))
    assert path.read_text(encoding="utf-8") == arguments["content"]
    assert metadata["sha256"] == created["sha256"]


class MemoryS3:
    def __init__(self):
        self.objects = {}

    def put_object(self, **kwargs):
        self.objects[(kwargs["Bucket"], kwargs["Key"])] = {
            "Body": kwargs["Body"], "Metadata": kwargs["Metadata"]
        }

    def get_object(self, **kwargs):
        item = self.objects[(kwargs["Bucket"], kwargs["Key"])]
        return {"Body": io.BytesIO(item["Body"]), "Metadata": item["Metadata"]}

    def delete_object(self, **kwargs):
        self.objects.pop((kwargs["Bucket"], kwargs["Key"]), None)

    def get_paginator(self, operation):
        assert operation == "list_objects_v2"
        client = self
        class Paginator:
            def paginate(self, **kwargs):
                keys = [key for bucket, key in client.objects if bucket == kwargs["Bucket"] and key.startswith(kwargs["Prefix"])]
                return [{"Contents": [{"Key": key} for key in keys]}]
        return Paginator()


def test_artifact_store_uses_object_storage_for_persistent_upload_list_and_download(tmp_path):
    client = MemoryS3()
    object_store = S3ObjectStorage(
        ObjectStorageSettings("http://minio:9000", "tiger-cloud-data", "access", "secret"),
        client=client,
    )
    files = WorkspaceFileService(tmp_path / "workspace-files")
    artifacts = WorkspaceArtifactStore(files, object_store)
    alice, bob = context(), context()

    saved = artifacts.save(alice, "cloud-report.txt", b"stored outside the app container")
    assert saved["storage"] == "object"
    assert artifacts.list_artifacts(alice)[0]["artifact_id"] == saved["artifact_id"]
    assert artifacts.list_artifacts(bob) == []

    path, metadata = artifacts.get_download(alice, uuid.UUID(saved["artifact_id"]))
    assert path.read_bytes() == b"stored outside the app container"
    assert metadata["sha256"] == saved["sha256"]
    assert not list((tmp_path / "workspace-files" / alice["workspace_id"]).glob("artifacts/*"))


def test_object_storage_artifact_integrity_failure_is_rejected(tmp_path):
    client = MemoryS3()
    object_store = S3ObjectStorage(
        ObjectStorageSettings("http://minio:9000", "tiger-cloud-data", "access", "secret"),
        client=client,
    )
    artifacts = WorkspaceArtifactStore(WorkspaceFileService(tmp_path), object_store)
    owner = context()
    saved = artifacts.save(owner, "proof.txt", b"trusted")
    key = object_store._key(owner["workspace_id"], f"artifacts/{saved['artifact_id']}.blob")
    client.objects[("tiger-cloud-data", key)]["Body"] = b"modified"
    with pytest.raises(PermissionError, match="integrity"):
        artifacts.get_download(owner, uuid.UUID(saved["artifact_id"]))
