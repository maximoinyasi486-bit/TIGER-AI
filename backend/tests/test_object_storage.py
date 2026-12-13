import io
import uuid

import pytest

from backend.app.object_storage import ObjectStorageNotConfigured, ObjectStorageSettings, S3ObjectStorage


class FakeS3:
    def __init__(self):
        self.objects = {}

    def head_bucket(self, **kwargs):
        return {}

    def put_object(self, **kwargs):
        self.objects[(kwargs["Bucket"], kwargs["Key"])] = {
            "Body": kwargs["Body"], "Metadata": kwargs["Metadata"], "ContentType": kwargs["ContentType"]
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
                prefix = kwargs["Prefix"]
                keys = [key for bucket, key in client.objects if bucket == kwargs["Bucket"] and key.startswith(prefix)]
                return [{"Contents": [{"Key": key} for key in keys]}]
        return Paginator()


def storage(client=None):
    return S3ObjectStorage(ObjectStorageSettings(
        endpoint_url="http://minio:9000", bucket="tiger-cloud-data",
        access_key_id="test-access", secret_access_key="test-secret",
    ), client=client or FakeS3())


def test_workspace_object_round_trip_and_isolation():
    client = FakeS3()
    store = storage(client)
    alice, bob = uuid.uuid4(), uuid.uuid4()
    result = store.put(alice, "models/qwen/model.gguf", b"model-bytes", "application/octet-stream")
    assert result["bytes"] == 11
    assert len(result["sha256"]) == 64
    assert store.get(alice, "models/qwen/model.gguf") == b"model-bytes"
    with pytest.raises(KeyError):
        store.get(bob, "models/qwen/model.gguf")


def test_object_keys_reject_traversal_and_invalid_workspace():
    store = storage()
    with pytest.raises(ValueError):
        store.put(uuid.uuid4(), "../secret.txt", b"x")
    with pytest.raises(ValueError):
        store.put("not-a-uuid", "file.txt", b"x")


def test_object_store_rejects_empty_and_oversized_uploads():
    store = storage()
    with pytest.raises(ValueError, match="non-empty"):
        store.put(uuid.uuid4(), "empty.txt", b"")
    with pytest.raises(ValueError, match="100 MiB"):
        store.put(uuid.uuid4(), "large.bin", b"x" * (100 * 1024 * 1024 + 1))


def test_object_integrity_is_verified_on_download():
    client = FakeS3()
    store = storage(client)
    workspace = uuid.uuid4()
    store.put(workspace, "document.txt", b"original")
    key = store._key(workspace, "document.txt")
    client.objects[("tiger-cloud-data", key)]["Body"] = b"tampered"
    with pytest.raises(IOError, match="integrity"):
        store.get(workspace, "document.txt")


def test_object_storage_configuration_is_optional(monkeypatch):
    for name in (
        "TIGER_CLOUD_OBJECT_BUCKET", "TIGER_CLOUD_S3_BUCKET",
        "TIGER_CLOUD_OBJECT_ACCESS_KEY_ID", "TIGER_CLOUD_S3_ACCESS_KEY",
        "TIGER_CLOUD_OBJECT_SECRET_ACCESS_KEY", "TIGER_CLOUD_S3_SECRET_KEY",
        "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(ObjectStorageNotConfigured):
        S3ObjectStorage.from_env()


def test_storage_health_check_reports_reachable_without_exposing_details():
    assert storage().check() == "reachable"


def test_storage_health_check_fails_closed():
    class OfflineS3(FakeS3):
        def head_bucket(self, **kwargs):
            raise RuntimeError("sensitive provider error with credentials")

    assert storage(OfflineS3()).check() == "unreachable"


def test_workspace_object_listing_is_scoped_and_prefix_filtered():
    client = FakeS3()
    store = storage(client)
    alice, bob = uuid.uuid4(), uuid.uuid4()
    store.put(alice, "artifacts/a.json", b"{}")
    store.put(alice, "models/qwen.gguf", b"model")
    store.put(bob, "artifacts/b.json", b"{}")
    assert store.list(alice, "artifacts") == ["artifacts/a.json"]
    assert store.list(alice) == ["artifacts/a.json", "models/qwen.gguf"]
    assert store.list(bob) == ["artifacts/b.json"]
