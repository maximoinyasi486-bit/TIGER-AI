import json

import pytest
from fastapi.testclient import TestClient

import tiger_cloud.app as app_module
from tiger_cloud.object_store import LocalObjectStore
from tiger_cloud.sql_repository import SqlAlchemyRepository


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({
        "tenant-a-token": "tenant-a",
        "tenant-b-token": "tenant-b",
    }))
    monkeypatch.setenv("TIGER_CLOUD_OBJECT_MAX_BYTES", "8")
    monkeypatch.setenv("TIGER_CLOUD_TENANT_STORAGE_QUOTA_BYTES", "10")
    monkeypatch.setattr(app_module, "object_store", LocalObjectStore(tmp_path / "objects"))
    database = "sqlite:///" + str(tmp_path / "cloud.db")
    monkeypatch.setattr(app_module, "repository", SqlAlchemyRepository(database, create_schema=True))
    return TestClient(app_module.app)


def auth(token="tenant-a-token"):
    return {"Authorization": f"Bearer {token}"}


def test_object_storage_requires_tenant_authentication(client):
    response = client.put("/api/v1/storage/objects/docs/readme.txt", content=b"hello")
    assert response.status_code == 401


def test_object_storage_round_trip_and_tenant_isolation(client):
    uploaded = client.put(
        "/api/v1/storage/objects/docs/readme.txt",
        content=b"hello",
        headers={**auth(), "Content-Type": "text/plain"},
    )
    assert uploaded.status_code == 200
    assert uploaded.json() == {
        "key": "docs/readme.txt",
        "size_bytes": 5,
        "content_type": "text/plain",
    }

    own = client.get("/api/v1/storage/objects/docs/readme.txt", headers=auth())
    assert own.status_code == 200
    assert own.content == b"hello"
    assert own.headers["content-type"].startswith("text/plain")
    assert own.headers["cache-control"] == "private, no-store"

    other_tenant = client.get(
        "/api/v1/storage/objects/docs/readme.txt",
        headers=auth("tenant-b-token"),
    )
    assert other_tenant.status_code == 404

    denied_delete = client.delete(
        "/api/v1/storage/objects/docs/readme.txt",
        headers=auth("tenant-b-token"),
    )
    assert denied_delete.status_code == 404
    assert client.get("/api/v1/storage/objects/docs/readme.txt", headers=auth()).content == b"hello"

    deleted = client.delete("/api/v1/storage/objects/docs/readme.txt", headers=auth())
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True}
    assert client.get("/api/v1/storage/objects/docs/readme.txt", headers=auth()).status_code == 404


def test_object_storage_enforces_streamed_upload_limit(client):
    response = client.put(
        "/api/v1/storage/objects/too-large.bin",
        content=b"123456789",
        headers=auth(),
    )
    assert response.status_code == 413


def test_object_storage_rejects_path_traversal(client):
    response = client.put(
        "/api/v1/storage/objects/%2E%2E%2Fescape.bin",
        content=b"blocked",
        headers=auth(),
    )
    assert response.status_code in {400, 404}


def test_storage_quota_is_tenant_scoped_and_tracks_overwrite_and_delete(client):
    first = client.put("/api/v1/storage/objects/a.bin", content=b"12345", headers=auth())
    assert first.status_code == 200
    assert client.get("/api/v1/storage/usage", headers=auth()).json() == {"used_bytes": 5, "quota_bytes": 10}

    over_quota = client.put("/api/v1/storage/objects/b.bin", content=b"123456", headers=auth())
    assert over_quota.status_code == 413
    assert client.get("/api/v1/storage/usage", headers=auth()).json()["used_bytes"] == 5

    other_tenant = client.get("/api/v1/storage/usage", headers=auth("tenant-b-token"))
    assert other_tenant.json()["used_bytes"] == 0

    overwrite = client.put("/api/v1/storage/objects/a.bin", content=b"12345678", headers=auth())
    assert overwrite.status_code == 200
    assert client.get("/api/v1/storage/usage", headers=auth()).json()["used_bytes"] == 8

    delete = client.delete("/api/v1/storage/objects/a.bin", headers=auth())
    assert delete.status_code == 200
    assert client.get("/api/v1/storage/usage", headers=auth()).json()["used_bytes"] == 0
