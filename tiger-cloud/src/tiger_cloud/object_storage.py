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
from pathlib import Path
import math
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
    def put_file_immutable(self, *, tenant_id: str, object_name: str, revision: str, file_path: str | Path, content_type: str = "application/octet-stream", part_size_bytes: int = 16 * 1024 * 1024) -> StoredObject: ...
    def get(self, *, tenant_id: str, object_name: str, revision: str) -> bytes: ...
    def get_to_file(self, *, tenant_id: str, object_name: str, revision: str, destination_path: str | Path) -> StoredObject: ...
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
            from botocore.config import Config
            client = boto3.client(
                "s3", endpoint_url=endpoint_url, region_name=region_name,
                aws_access_key_id=access_key_id,
                aws_secret_access_key=secret_access_key,
                config=Config(s3={"addressing_style": "path"}),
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


    def put_file_immutable(
        self, *, tenant_id: str, object_name: str, revision: str,
        file_path: str | Path, content_type: str = "application/octet-stream",
        part_size_bytes: int = 16 * 1024 * 1024,
    ) -> StoredObject:
        """Stream a large local file through S3 multipart upload without loading it all into RAM."""
        path = Path(file_path)
        if not path.is_file():
            raise FileNotFoundError(path)
        if part_size_bytes < 5 * 1024 * 1024 or part_size_bytes > 5 * 1024 * 1024 * 1024:
            raise ValueError("multipart part size must be between 5 MiB and 5 GiB")
        size = path.stat().st_size
        if size <= part_size_bytes:
            return self.put_immutable(
                tenant_id=tenant_id, object_name=object_name, revision=revision,
                data=path.read_bytes(), content_type=content_type,
            )
        part_count = math.ceil(size / part_size_bytes)
        if part_count > 10_000:
            raise ValueError("multipart upload would exceed the S3 10,000-part limit")
        key = self._key(tenant_id, object_name, revision)
        digest = hashlib.sha256()
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
        sha256 = digest.hexdigest()
        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
        except Exception as exc:
            response = getattr(exc, "response", {})
            code = str(response.get("Error", {}).get("Code", ""))
            if code not in {"404", "NoSuchKey", "NotFound"}:
                if code or exc.__class__.__name__ not in {"NoSuchKey", "NotFound"}:
                    raise
        else:
            raise ObjectAlreadyExistsError("immutable object revision already exists")
        created = self.client.create_multipart_upload(
            Bucket=self.bucket, Key=key, ContentType=content_type,
            Metadata={"sha256": sha256, "tenant-id": tenant_id, "revision": revision},
        )
        upload_id = created["UploadId"]
        parts = []
        try:
            with path.open("rb") as source:
                part_number = 1
                while chunk := source.read(part_size_bytes):
                    result = self.client.upload_part(
                        Bucket=self.bucket, Key=key, UploadId=upload_id,
                        PartNumber=part_number, Body=chunk,
                    )
                    parts.append({"PartNumber": part_number, "ETag": result["ETag"]})
                    part_number += 1
            try:
                self.client.complete_multipart_upload(
                    Bucket=self.bucket, Key=key, UploadId=upload_id,
                    MultipartUpload={"Parts": parts}, IfNoneMatch="*",
                )
            except Exception as exc:
                response = getattr(exc, "response", {})
                code = str(response.get("Error", {}).get("Code", ""))
                status_code = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
                if code in {"PreconditionFailed", "ConditionalRequestConflict"} or status_code == 412:
                    raise ObjectAlreadyExistsError("immutable object revision already exists") from exc
                raise
        except Exception:
            try:
                self.client.abort_multipart_upload(Bucket=self.bucket, Key=key, UploadId=upload_id)
            except Exception:
                pass
            raise
        return StoredObject(tenant_id, object_name, revision, sha256, size, content_type)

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


    def get_to_file(
        self, *, tenant_id: str, object_name: str, revision: str,
        destination_path: str | Path,
    ) -> StoredObject:
        """Stream an object to disk and verify identity and SHA-256 before use."""
        key = self._key(tenant_id, object_name, revision)
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=key)
        except Exception as exc:
            response_error = getattr(exc, "response", {})
            code = str(response_error.get("Error", {}).get("Code", ""))
            if code in {"404", "NoSuchKey", "NotFound"} or exc.__class__.__name__ in {"NoSuchKey", "NotFound"}:
                raise ObjectNotFoundError(key) from exc
            raise
        metadata = response.get("Metadata", {})
        if metadata.get("tenant-id") != tenant_id or metadata.get("revision") != revision:
            response["Body"].close()
            raise ObjectIntegrityError("stored object tenant/revision metadata does not match requested identity")
        destination = Path(destination_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        size = 0
        try:
            with destination.open("wb") as target:
                body = response["Body"]
                while chunk := body.read(1024 * 1024):
                    target.write(chunk)
                    digest.update(chunk)
                    size += len(chunk)
                body.close()
        except Exception:
            destination.unlink(missing_ok=True)
            raise
        actual = digest.hexdigest()
        expected = metadata.get("sha256")
        if not expected or not hmac.compare_digest(expected, actual):
            destination.unlink(missing_ok=True)
            raise ObjectIntegrityError("stored object SHA-256 verification failed")
        return StoredObject(
            tenant_id, object_name, revision, actual, size,
            response.get("ContentType", "application/octet-stream"),
        )

    def delete(self, *, tenant_id: str, object_name: str, revision: str) -> None:
        self.client.delete_object(
            Bucket=self.bucket,
            Key=self._key(tenant_id, object_name, revision),
        )
