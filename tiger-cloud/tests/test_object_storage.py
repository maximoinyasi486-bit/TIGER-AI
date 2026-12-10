import hashlib
import io

import pytest
from botocore.exceptions import ClientError

from tiger_cloud.object_storage import (
    ObjectAlreadyExistsError, ObjectIntegrityError, ObjectNotFoundError, S3ObjectStore,
)


class FakeS3:
    def __init__(self):
        self.objects = {}
        self.fail_next_conditional_put = False

    def head_object(self, *, Bucket, Key):
        if (Bucket, Key) not in self.objects:
            raise ClientError({"Error": {"Code": "404", "Message": "Not Found"}}, "HeadObject")

    def put_object(self, **kwargs):
        if self.fail_next_conditional_put:
            self.fail_next_conditional_put = False
            raise ClientError({"Error": {"Code": "PreconditionFailed", "Message": "Already exists"}, "ResponseMetadata": {"HTTPStatusCode": 412}}, "PutObject")
        self.objects[(kwargs["Bucket"], kwargs["Key"])] = {
            "body": kwargs["Body"], "metadata": kwargs["Metadata"],
        }

    def get_object(self, *, Bucket, Key):
        item = self.objects.get((Bucket, Key))
        if item is None:
            raise ClientError({"Error": {"Code": "404", "Message": "Not Found"}}, "GetObject")
        return {"Body": io.BytesIO(item["body"]), "Metadata": item["metadata"]}

    def delete_object(self, *, Bucket, Key):
        self.objects.pop((Bucket, Key), None)


def store():
    return S3ObjectStore(bucket="tiger-artifacts", client=FakeS3())


def test_s3_adapter_writes_tenant_scoped_immutable_revision_and_verifies_hash():
    adapter = store()
    record = adapter.put_immutable(
        tenant_id="tenant-a", object_name="models/qwen", revision="sha256-abc",
        data=b"model bytes", content_type="application/octet-stream",
    )
    assert record.sha256 == hashlib.sha256(b"model bytes").hexdigest()
    assert adapter.get(tenant_id="tenant-a", object_name="models/qwen", revision="sha256-abc") == b"model bytes"


def test_s3_adapter_refuses_overwrite_of_immutable_revision():
    adapter = store()
    kwargs = dict(tenant_id="tenant-a", object_name="models/qwen", revision="v1", data=b"one")
    adapter.put_immutable(**kwargs)
    with pytest.raises(ObjectAlreadyExistsError):
        adapter.put_immutable(**{**kwargs, "data": b"two"})


def test_s3_adapter_rejects_path_traversal_and_does_not_cross_tenant_prefixes():
    adapter = store()
    with pytest.raises(ValueError):
        adapter.put_immutable(tenant_id="../other", object_name="secret", revision="v1", data=b"x")
    adapter.put_immutable(tenant_id="tenant-a", object_name="private/model", revision="v1", data=b"secret")
    with pytest.raises(ObjectNotFoundError):
        adapter.get(tenant_id="tenant-b", object_name="private/model", revision="v1")


def test_s3_adapter_detects_corrupted_object():
    adapter = store()
    adapter.put_immutable(tenant_id="tenant-a", object_name="blob", revision="v1", data=b"good")
    key = ("tiger-artifacts", "tenants/tenant-a/blob/revisions/v1")
    adapter.client.objects[key]["body"] = b"tampered"
    with pytest.raises(ObjectIntegrityError):
        adapter.get(tenant_id="tenant-a", object_name="blob", revision="v1")


def test_s3_adapter_handles_atomic_create_race_without_overwriting():
    adapter = store()
    adapter.client.fail_next_conditional_put = True
    with pytest.raises(ObjectAlreadyExistsError):
        adapter.put_immutable(
            tenant_id="tenant-a", object_name="models/race", revision="v1", data=b"one"
        )
    assert not adapter.client.objects


def test_s3_adapter_rejects_mismatched_tenant_metadata():
    adapter = store()
    adapter.put_immutable(tenant_id="tenant-a", object_name="model", revision="v1", data=b"payload")
    key = ("tiger-artifacts", "tenants/tenant-a/model/revisions/v1")
    adapter.client.objects[key]["metadata"]["tenant-id"] = "tenant-b"
    with pytest.raises(ObjectIntegrityError, match="tenant/revision"):
        adapter.get(tenant_id="tenant-a", object_name="model", revision="v1")


class FakeMultipartS3(FakeS3):
    def __init__(self):
        super().__init__()
        self.uploads = {}
        self.aborted = []

    def create_multipart_upload(self, **kwargs):
        upload_id = f"upload-{len(self.uploads) + 1}"
        self.uploads[upload_id] = {"kwargs": kwargs, "parts": {}}
        return {"UploadId": upload_id}

    def upload_part(self, *, Bucket, Key, UploadId, PartNumber, Body):
        self.uploads[UploadId]["parts"][PartNumber] = Body
        return {"ETag": f'"part-{PartNumber}"'}

    def complete_multipart_upload(self, *, Bucket, Key, UploadId, MultipartUpload, IfNoneMatch):
        upload = self.uploads.pop(UploadId)
        body = b"".join(upload["parts"][part["PartNumber"]] for part in MultipartUpload["Parts"])
        self.objects[(Bucket, Key)] = {
            "body": body,
            "metadata": upload["kwargs"]["Metadata"],
        }

    def abort_multipart_upload(self, *, Bucket, Key, UploadId):
        self.aborted.append(UploadId)
        self.uploads.pop(UploadId, None)


def test_large_file_uses_streaming_multipart_and_verifies_checksum(tmp_path):
    data = b"a" * (5 * 1024 * 1024) + b"tail"
    source = tmp_path / "model.bin"
    source.write_bytes(data)
    client = FakeMultipartS3()
    adapter = S3ObjectStore(bucket="tiger-artifacts", client=client)
    record = adapter.put_file_immutable(
        tenant_id="tenant-a", object_name="models/qwen", revision="sha256-v2",
        file_path=source, part_size_bytes=5 * 1024 * 1024,
    )
    assert record.size_bytes == len(data)
    assert record.sha256 == hashlib.sha256(data).hexdigest()
    assert adapter.get(tenant_id="tenant-a", object_name="models/qwen", revision="sha256-v2") == data


def test_multipart_upload_aborts_incomplete_upload_on_failure(tmp_path):
    class FailingMultipartS3(FakeMultipartS3):
        def upload_part(self, **kwargs):
            raise RuntimeError("simulated network interruption")

    source = tmp_path / "model.bin"
    source.write_bytes(b"x" * (5 * 1024 * 1024 + 1))
    client = FailingMultipartS3()
    adapter = S3ObjectStore(bucket="tiger-artifacts", client=client)
    with pytest.raises(RuntimeError, match="network interruption"):
        adapter.put_file_immutable(
            tenant_id="tenant-a", object_name="models/qwen", revision="interrupted",
            file_path=source, part_size_bytes=5 * 1024 * 1024,
        )
    assert client.aborted == ["upload-1"]
    assert not client.uploads


def test_streamed_download_verifies_before_returning_file(tmp_path):
    adapter = store()
    adapter.put_immutable(
        tenant_id="tenant-a", object_name="models/file", revision="v1", data=b"model bytes"
    )
    destination = tmp_path / "download" / "model.bin"
    record = adapter.get_to_file(
        tenant_id="tenant-a", object_name="models/file", revision="v1",
        destination_path=destination,
    )
    assert destination.read_bytes() == b"model bytes"
    assert record.sha256 == hashlib.sha256(b"model bytes").hexdigest()
    assert record.size_bytes == len(b"model bytes")


def test_streamed_download_removes_corrupted_file(tmp_path):
    adapter = store()
    adapter.put_immutable(tenant_id="tenant-a", object_name="blob", revision="v1", data=b"good")
    key = ("tiger-artifacts", "tenants/tenant-a/blob/revisions/v1")
    adapter.client.objects[key]["body"] = b"tampered"
    destination = tmp_path / "corrupt.bin"
    with pytest.raises(ObjectIntegrityError):
        adapter.get_to_file(
            tenant_id="tenant-a", object_name="blob", revision="v1",
            destination_path=destination,
        )
    assert not destination.exists()
