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
