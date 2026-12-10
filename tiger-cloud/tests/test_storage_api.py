import asyncio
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

 

def test_object_inventory_is_tenant_scoped_and_paginated(client):
    assert client.put("/api/v1/storage/objects/docs/a.txt", content=b"a", headers=auth()).status_code == 200
    assert client.put("/api/v1/storage/objects/docs/b.txt", content=b"bb", headers=auth()).status_code == 200
    assert client.put("/api/v1/storage/objects/docs/private.txt", content=b"x", headers=auth("tenant-b-token")).status_code == 200

    first = client.get("/api/v1/storage/objects?prefix=docs/&limit=1", headers=auth())
    assert first.status_code == 200
    assert len(first.json()["items"]) == 1
    assert first.json()["items"][0]["key"] == "docs/a.txt"
    cursor = first.json()["next_cursor"]
    assert cursor

    second = client.get("/api/v1/storage/objects?prefix=docs/&limit=1&cursor=" + cursor, headers=auth())
    assert second.status_code == 200
    assert [item["key"] for item in second.json()["items"]] == ["docs/b.txt"]
    assert second.json()["next_cursor"] is None

    tenant_b = client.get("/api/v1/storage/objects", headers=auth("tenant-b-token"))
    assert [item["key"] for item in tenant_b.json()["items"]] == ["docs/private.txt"]


def test_object_inventory_requires_auth_and_rejects_unsafe_prefix(client):
    assert client.get("/api/v1/storage/objects").status_code == 401
    invalid = client.get("/api/v1/storage/objects?prefix=..%2Fother", headers=auth())
    assert invalid.status_code == 400


def test_storage_reconciliation_repairs_usage_counter_from_tenant_inventory(client, monkeypatch):
    assert client.put("/api/v1/storage/objects/a.bin", content=b"12345", headers=auth()).status_code == 200
    assert client.put("/api/v1/storage/objects/b.bin", content=b"123", headers=auth()).status_code == 200
    app_module.repository.set_storage_usage(
        tenant_id="tenant-a", used_bytes=1, now=__import__("datetime").datetime.now(__import__("datetime").timezone.utc),
    )

    response = client.post("/api/v1/storage/reconcile", headers=auth())
    assert response.status_code == 200
    assert response.json() == {
        "reconciled": True,
        "objects_count": 2,
        "used_bytes": 8,
        "quota_bytes": 10,
        "quota_exceeded": False,
    }
    assert client.get("/api/v1/storage/usage", headers=auth()).json()["used_bytes"] == 8
    assert client.get("/api/v1/storage/usage", headers=auth("tenant-b-token")).json()["used_bytes"] == 0


def test_storage_reconciliation_requires_tenant_authentication(client):
    assert client.post("/api/v1/storage/reconcile").status_code == 401


def test_crash_after_quota_reservation_is_repaired_by_reconciliation(client, monkeypatch):
    original_put = app_module.object_store.put
    def crash_before_object_write(*args, **kwargs):
        raise SystemExit("simulated process death after quota reservation")
    monkeypatch.setattr(app_module.object_store, "put", crash_before_object_write)
    with pytest.raises(SystemExit, match="simulated process death"):
        app_module._put_storage_object_sync("tenant-a", "crash.bin", b"12345", "application/octet-stream")
    assert app_module.repository.get_storage_usage(tenant_id="tenant-a") == 5
    assert app_module._reconcile_storage_usage_sync("tenant-a")["used_bytes"] == 0
    monkeypatch.setattr(app_module.object_store, "put", original_put)


def test_crash_after_object_write_is_reconciled_to_actual_inventory(client, monkeypatch):
    original_put = app_module.object_store.put
    def crash_after_object_write(*args, **kwargs):
        original_put(*args, **kwargs)
        raise SystemExit("simulated process death after object write")
    monkeypatch.setattr(app_module.object_store, "put", crash_after_object_write)
    with pytest.raises(SystemExit, match="after object write"):
        app_module._put_storage_object_sync("tenant-a", "written.bin", b"12345", "application/octet-stream")
    assert app_module.repository.get_storage_usage(tenant_id="tenant-a") == 5
    assert app_module._reconcile_storage_usage_sync("tenant-a")["used_bytes"] == 5
    assert app_module.object_store.get("tenant-a/written.bin").body == b"12345"


def test_crash_after_object_delete_before_quota_release_is_reconciled(client, monkeypatch):
    assert client.put("/api/v1/storage/objects/delete.bin", content=b"12345", headers=auth()).status_code == 200
    original_release = app_module.repository.release_storage_bytes
    def crash_before_quota_release(*args, **kwargs):
        raise SystemExit("simulated process death after object delete")
    monkeypatch.setattr(app_module.repository, "release_storage_bytes", crash_before_quota_release)
    with pytest.raises(SystemExit, match="after object delete"):
        app_module._delete_storage_object_sync("tenant-a", "delete.bin")
    assert app_module.repository.get_storage_usage(tenant_id="tenant-a") == 5
    assert app_module._reconcile_storage_usage_sync("tenant-a")["used_bytes"] == 0
    with pytest.raises(FileNotFoundError):
        app_module.object_store.get("tenant-a/delete.bin")
    monkeypatch.setattr(app_module.repository, "release_storage_bytes", original_release)


def test_periodic_storage_reconciler_visits_each_configured_tenant_once(monkeypatch):
    monkeypatch.setenv("TIGER_CLOUD_TENANT_TOKENS", json.dumps({
        "token-a": "tenant-a",
        "token-a-secondary": "tenant-a",
        "token-b": "tenant-b",
    }))
    reconciled = []

    def reconcile(tenant_id):
        reconciled.append(tenant_id)
        return {"objects_count": 0, "used_bytes": 0}

    async def stop_after_first_cycle(_interval):
        raise asyncio.CancelledError

    monkeypatch.setattr(app_module, "_reconcile_storage_usage_sync", reconcile)
    monkeypatch.setattr(app_module.asyncio, "sleep", stop_after_first_cycle)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(app_module._storage_reconciler_loop())

    assert reconciled == ["tenant-a", "tenant-b"]
