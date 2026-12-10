"""Tenant-scoped, immutable S3-compatible object storage.

Objects are addressed by tenant, logical name and immutable revision. The adapter
verifies SHA-256 on both write and read and never silently overwrites a revision.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
from dataclasses import dataclass
from typing import Protocol

_SAFE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,511}$")


class ObjectAlreadyExistsError(RuntimeError):
    pass


class ObjectIntegrityError(RuntimeError):
    pass


class ObjectNotFoundError(RuntimeError):
    pass


@dataclass(frozen=True)
class StoredObject:
    tenant_id: str
    object_name: str
    revision: str
    sha256: str
    size_bytes: int
    content_type: str


class ObjectStore(Protocol):
    def put_immutable(self, *, tenant_id: str, object_name: str, revision: str,
                      data: bytes, content_type: str = "application/octet-stream") -> StoredObject: ...
    def get(self, *, tenant_id: str, object_name: str, revision: str) -> bytes: ...
    def delete(self, *, tenant_id: str, object_name: str, revision: str) -> None: ...


def _validate_segment(value: str, label: str) -> str:
    if not value or not _SAFE.fullmatch(value) or ".." in value.split("/"):
        raise ValueError(f"invalid {label}")
    return value.strip("/")


class S3ObjectStore:
    """S3-compatible adapter; supports AWS S3 and MinIO-compatible endpoints."""

    def __init__(self, *, bucket: str, endpoint_url: str | None = None,
                 region_name: str | None = None, access_key_id: str | None = None,
                 secret_access_key: str | None = None, client=None) -> None:
        if not bucket:
            raise ValueError("bucket is required")
        if client is None:
            import boto3
            client = boto3.client(
                "s3", endpoint_url=endpoint_url, region_name=region_name,
                aws_access_key_id=access_key_id,
                aws_secret_access_key=secret_access_key,
            )
        self.client = client
        self.bucket = bucket

    @staticmethod
    def _key(tenant_id: str, object_name: str, revision: str) -> str:
        tenant = _validate_segment(tenant_id, "tenant_id")
        name = _validate_segment(object_name, "object_name")
        rev = _validate_segment(revision, "revision")
        return f"tenants/{tenant}/{name}/revisions/{rev}"

    def put_immutable(self, *, tenant_id: str, object_name: str, revision: str,
                      data: bytes, content_type: str = "application/octet-stream") -> StoredObject:
        if not isinstance(data, bytes):
            raise TypeError("data must be bytes")
        key = self._key(tenant_id, object_name, revision)
        digest = hashlib.sha256(data).hexdigest()
        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
        except Exception as exc:
            response = getattr(exc, "response", {})
            code = str(response.get("Error", {}).get("Code", ""))
            if code not in {"404", "NoSuchKey", "NotFound"}:
                # A missing-object response is expected; all other errors fail closed.
                if code:
                    raise
                # Stub/client implementations may use a plain lookup exception.
                if exc.__class__.__name__ not in {"NoSuchKey", "NotFound"}:
                    raise
        else:
            raise ObjectAlreadyExistsError("immutable object revision already exists")
        try:
            self.client.put_object(
                Bucket=self.bucket, Key=key, Body=data, ContentLength=len(data), IfNoneMatch="*",
                ContentType=content_type,
                ChecksumSHA256=base64.b64encode(bytes.fromhex(digest)).decode("ascii"),
                Metadata={"sha256": digest, "tenant-id": tenant_id, "revision": revision},
            )
        except Exception as exc:
            response = getattr(exc, "response", {})
            code = str(response.get("Error", {}).get("Code", ""))
            status_code = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if code in {"PreconditionFailed", "ConditionalRequestConflict"} or status_code == 412:
                raise ObjectAlreadyExistsError("immutable object revision already exists") from exc
            raise
        return StoredObject(tenant_id, object_name, revision, digest, len(data), content_type)

    def get(self, *, tenant_id: str, object_name: str, revision: str) -> bytes:
        key = self._key(tenant_id, object_name, revision)
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=key)
        except Exception as exc:
            response = getattr(exc, "response", {})
            code = str(response.get("Error", {}).get("Code", ""))
            if code in {"404", "NoSuchKey", "NotFound"} or exc.__class__.__name__ in {"NoSuchKey", "NotFound"}:
                raise ObjectNotFoundError(key) from exc
            raise
        body = response["Body"].read()
        metadata = response.get("Metadata", {})
        expected = metadata.get("sha256")
        actual = hashlib.sha256(body).hexdigest()
        if metadata.get("tenant-id") != tenant_id or metadata.get("revision") != revision:
            raise ObjectIntegrityError("stored object tenant/revision metadata does not match requested identity")
        if not expected or not hmac.compare_digest(expected, actual):
            raise ObjectIntegrityError("stored object SHA-256 verification failed")
        return body

    def delete(self, *, tenant_id: str, object_name: str, revision: str) -> None:
        self.client.delete_object(
            Bucket=self.bucket,
            Key=self._key(tenant_id, object_name, revision),
        )
