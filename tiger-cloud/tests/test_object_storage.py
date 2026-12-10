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
