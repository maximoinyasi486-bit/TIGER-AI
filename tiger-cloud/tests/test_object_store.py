from io import BytesIO

import pytest

from tiger_cloud.object_store import LocalObjectStore, S3ObjectStore, object_store_from_env


def test_local_object_store_round_trip_and_distinct_metadata_keys(tmp_path):
    store = LocalObjectStore(tmp_path / "objects")
    first = store.put("models/model.bin", b"model-data", content_type="application/octet-stream",
                      metadata={"sha256": "a" * 64, "tenant": "tenant-a"})
    second = store.put("models/model", b"other", content_type="text/plain")
    assert first.body == b"model-data"
    assert store.get("models/model.bin").metadata == {"sha256": "a" * 64, "tenant": "tenant-a"}
    assert store.get("models/model.bin").content_type == "application/octet-stream"
    assert store.get("models/model").body == b"other"
    assert store.exists("models/model.bin")
    assert store.exists("models/model")
    assert (tmp_path / "objects" / "objects" / "models" / "model.bin").stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("key", ["", ".", "../outside", "/absolute/path", "a/../../b"])
def test_local_object_store_rejects_unsafe_keys(tmp_path, key):
    store = LocalObjectStore(tmp_path / "objects")
    with pytest.raises(ValueError):
        store.put(key, b"blocked")


def test_local_object_store_delete_is_idempotent(tmp_path):
    store = LocalObjectStore(tmp_path / "objects")
    store.put("artifacts/result.json", b"{}")
    store.delete("artifacts/result.json")
    store.delete("artifacts/result.json")
    assert not store.exists("artifacts/result.json")


class FakeS3Client:
    def __init__(self):
        self.objects = {}

    def put_object(self, **kwargs):
        self.objects[kwargs["Key"]] = kwargs
        return {"ETag": '"etag-1"'}

    def get_object(self, **kwargs):
        if kwargs["Key"] not in self.objects:
            error = RuntimeError("not found")
            error.response = {"Error": {"Code": "NoSuchKey"}, "ResponseMetadata": {"HTTPStatusCode": 404}}
            raise error
        item = self.objects[kwargs["Key"]]
        return {
            "Body": BytesIO(item["Body"]),
            "ContentType": item["ContentType"],
            "Metadata": item["Metadata"],
            "ETag": '"etag-1"',
        }

    def delete_object(self, **kwargs):
        self.objects.pop(kwargs["Key"], None)

    def list_objects_v2(self, **kwargs):
        keys = sorted(k for k in self.objects if k.startswith(kwargs.get("Prefix", "")))
        token = kwargs.get("ContinuationToken")
        if token:
            keys = [k for k in keys if k > token]
        limit = kwargs["MaxKeys"]
        page = keys[:limit]
        from datetime import datetime, timezone
        result = {"Contents": [{"Key": key, "Size": len(self.objects[key]["Body"]),
                                "LastModified": datetime.now(timezone.utc)} for key in page]}
        if len(keys) > limit:
            result.update({"IsTruncated": True, "NextContinuationToken": page[-1]})
        return result

    def head_object(self, **kwargs):
        if kwargs["Key"] not in self.objects:
            error = RuntimeError("not found")
            error.response = {"Error": {"Code": "404"}}
            raise error
        return {}


def test_s3_adapter_uses_compatible_client_contract():
    client = FakeS3Client()
    store = S3ObjectStore("tiger-artifacts", endpoint_url="https://s3.example.invalid", client=client)
    created = store.put("tenant-a/models/model.gguf", b"weights", metadata={"revision": "r1"})
    fetched = store.get("tenant-a/models/model.gguf")
    assert created.etag == '"etag-1"'
    assert fetched.body == b"weights"
    assert fetched.metadata == {"revision": "r1"}
    assert store.exists("tenant-a/models/model.gguf")
    store.delete("tenant-a/models/model.gguf")
    assert not store.exists("tenant-a/models/model.gguf")


def test_object_store_factory_defaults_to_local_and_rejects_unknown_backend(monkeypatch, tmp_path):
    monkeypatch.delenv("TIGER_CLOUD_OBJECT_STORE", raising=False)
    monkeypatch.setenv("TIGER_CLOUD_OBJECT_ROOT", str(tmp_path / "configured"))
    store = object_store_from_env()
    assert isinstance(store, LocalObjectStore)
    monkeypatch.setenv("TIGER_CLOUD_OBJECT_STORE", "unknown")
    with pytest.raises(ValueError, match="unsupported"):
        object_store_from_env()


def test_object_store_factory_requires_bucket_for_s3(monkeypatch):
    monkeypatch.setenv("TIGER_CLOUD_OBJECT_STORE", "s3")
    monkeypatch.delenv("TIGER_CLOUD_S3_BUCKET", raising=False)
    with pytest.raises(RuntimeError, match="TIGER_CLOUD_S3_BUCKET"):
        object_store_from_env()


def test_s3_missing_object_uses_store_not_found_contract():
    store = S3ObjectStore("tiger-artifacts", client=FakeS3Client())
    with pytest.raises(FileNotFoundError, match="missing/object"):
        store.get("missing/object")

 
def test_local_object_listing_is_sorted_prefixed_and_paginated(tmp_path):
    store = LocalObjectStore(tmp_path / "objects")
    store.put("tenant-a/docs/b.txt", b"bb")
    store.put("tenant-a/docs/a.txt", b"a")
    store.put("tenant-b/docs/secret.txt", b"secret")
    first, cursor = store.list_objects("tenant-a/docs/", limit=1)
    assert [item.key for item in first] == ["tenant-a/docs/a.txt"]
    assert cursor == "tenant-a/docs/a.txt"
    second, next_cursor = store.list_objects("tenant-a/docs/", limit=1, continuation_token=cursor)
    assert [item.key for item in second] == ["tenant-a/docs/b.txt"]
    assert next_cursor is None
    assert first[0].size_bytes == 1
    assert first[0].last_modified


def test_s3_object_listing_uses_prefix_and_continuation_token():
    client = FakeS3Client()
    store = S3ObjectStore("tiger-artifacts", client=client)
    store.put("tenant-a/docs/a.txt", b"a")
    store.put("tenant-a/docs/b.txt", b"bb")
    store.put("tenant-b/docs/private.txt", b"private")
    first, cursor = store.list_objects("tenant-a/docs/", limit=1)
    assert [item.key for item in first] == ["tenant-a/docs/a.txt"]
    assert cursor == "tenant-a/docs/a.txt"
    second, cursor2 = store.list_objects("tenant-a/docs/", limit=1, continuation_token=cursor)
    assert [item.key for item in second] == ["tenant-a/docs/b.txt"]
    assert cursor2 is None


def test_object_listing_rejects_unsafe_prefix(tmp_path):
    store = LocalObjectStore(tmp_path / "objects")
    with pytest.raises(ValueError):
        store.list_objects("../other/")


def test_local_object_store_fsyncs_directory_entries_after_atomic_write_and_delete(tmp_path, monkeypatch):
    store = LocalObjectStore(tmp_path / "durable")
    calls = []
    original = LocalObjectStore._fsync_directory
    def tracked(path):
        calls.append(path)
        return original(path)
    monkeypatch.setattr(LocalObjectStore, "_fsync_directory", staticmethod(tracked))
    store.put("tenant-a/file.bin", b"durable")
    assert len(calls) >= 2
    before = len(calls)
    store.delete("tenant-a/file.bin")
    assert len(calls) >= before + 2


def test_s3_object_upload_enforces_server_side_encryption(monkeypatch):
    client = FakeS3Client()
    store = S3ObjectStore("tiger-artifacts", client=client)
    monkeypatch.setenv("TIGER_CLOUD_S3_SSE", "AES256")
    store.put("tenant-a/private.bin", b"secret")
    assert client.objects["tenant-a/private.bin"]["ServerSideEncryption"] == "AES256"


def test_s3_object_upload_supports_kms_and_requires_key(monkeypatch):
    client = FakeS3Client()
    store = S3ObjectStore("tiger-artifacts", client=client)
    monkeypatch.setenv("TIGER_CLOUD_S3_SSE", "aws:kms")
    monkeypatch.delenv("TIGER_CLOUD_S3_KMS_KEY_ID", raising=False)
    with pytest.raises(ValueError, match="KMS_KEY_ID"):
        store.put("tenant-a/private.bin", b"secret")
    monkeypatch.setenv("TIGER_CLOUD_S3_KMS_KEY_ID", "alias/tiger-object-key")
    store.put("tenant-a/private.bin", b"secret")
    assert client.objects["tenant-a/private.bin"]["ServerSideEncryption"] == "aws:kms"
    assert client.objects["tenant-a/private.bin"]["SSEKMSKeyId"] == "alias/tiger-object-key"


def test_s3_object_upload_rejects_unknown_encryption_mode(monkeypatch):
    store = S3ObjectStore("tiger-artifacts", client=FakeS3Client())
    monkeypatch.setenv("TIGER_CLOUD_S3_SSE", "none")
    with pytest.raises(ValueError, match="TIGER_CLOUD_S3_SSE"):
        store.put("tenant-a/private.bin", b"secret")


@pytest.mark.parametrize("endpoint", ["http://storage.example.com", "https://user:pass@storage.example.com", "https://storage.example.com/path#fragment", "file:///tmp/storage"])
def test_s3_adapter_rejects_insecure_or_credential_bearing_endpoint(endpoint):
    with pytest.raises(ValueError, match="HTTPS"):
        S3ObjectStore("bucket", endpoint_url=endpoint, client=FakeS3Client())


def test_s3_adapter_accepts_https_endpoint():
    S3ObjectStore("bucket", endpoint_url="https://objects.example.com", client=FakeS3Client())
