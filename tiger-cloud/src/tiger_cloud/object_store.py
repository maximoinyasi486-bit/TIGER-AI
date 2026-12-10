"""Tenant-neutral object storage interface with local and S3-compatible adapters."""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Protocol, runtime_checkable
from urllib.parse import urlsplit


@dataclass(frozen=True)
class StoredObject:
    key: str
    body: bytes
    content_type: str
    metadata: dict[str, str]
    etag: str | None = None


@dataclass(frozen=True)
class ObjectInfo:
    key: str
    size_bytes: int
    last_modified: str


@runtime_checkable
class ObjectStore(Protocol):
    def list_objects(self, prefix: str = "", *, limit: int = 100, continuation_token: str | None = None) -> tuple[list[ObjectInfo], str | None]: ...
    def put(self, key: str, body: bytes, *, content_type: str = "application/octet-stream",
            metadata: dict[str, str] | None = None) -> StoredObject: ...
    def get(self, key: str) -> StoredObject: ...
    def delete(self, key: str) -> None: ...
    def exists(self, key: str) -> bool: ...


def _validate_key(key: str) -> PurePosixPath:
    if not isinstance(key, str) or not key or len(key) > 1024 or "\x00" in key:
        raise ValueError("object key must be a non-empty string of at most 1024 characters")
    path = PurePosixPath(key)
    if path.is_absolute() or not path.parts or str(path) == "." or any(part in ("", ".", "..") for part in path.parts):
        raise ValueError("object key must be a safe relative path")
    return path


def _validate_metadata(metadata: dict[str, str] | None) -> dict[str, str]:
    if metadata is None:
        return {}
    if not isinstance(metadata, dict) or any(
        not isinstance(key, str) or not isinstance(value, str) for key, value in metadata.items()
    ):
        raise ValueError("object metadata must be a string-to-string mapping")
    if len(metadata) > 32 or any(len(key) > 128 or len(value) > 2048 for key, value in metadata.items()):
        raise ValueError("object metadata exceeds supported limits")
    return metadata


class LocalObjectStore:
    """Filesystem adapter for development and tests; writes atomically with private permissions."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).expanduser().resolve()
        self.objects_root = self.root / "objects"
        self.metadata_root = self.root / "metadata"
        self.objects_root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.metadata_root.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.root, 0o700)
        os.chmod(self.objects_root, 0o700)
        os.chmod(self.metadata_root, 0o700)

    def _paths(self, key: str) -> tuple[Path, Path]:
        relative = _validate_key(key)
        object_path = (self.objects_root / Path(*relative.parts)).resolve()
        metadata_path = Path(str(self.metadata_root / Path(*relative.parts)) + ".json").resolve()
        if not object_path.is_relative_to(self.objects_root) or not metadata_path.is_relative_to(self.metadata_root):
            raise ValueError("object key escapes storage root")
        return object_path, metadata_path

    @staticmethod
    def _fsync_directory(path: Path) -> None:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)

    @staticmethod
    def _atomic_write(path: Path, body: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(path.parent, 0o700)
        descriptor, temporary_name = tempfile.mkstemp(prefix=".tiger-object-", dir=path.parent)
        temporary_path = Path(temporary_name)
        try:
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(body)
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(temporary_path, 0o600)
            os.replace(temporary_path, path)
            LocalObjectStore._fsync_directory(path.parent)
        finally:
            temporary_path.unlink(missing_ok=True)

    def list_objects(self, prefix: str = "", *, limit: int = 100,
                     continuation_token: str | None = None) -> tuple[list[ObjectInfo], str | None]:
        if not 1 <= limit <= 500:
            raise ValueError("list limit must be between 1 and 500")
        clean_prefix = str(_validate_key(prefix.rstrip("/"))) if prefix else ""
        if prefix.endswith("/"):
            clean_prefix += "/"
        if continuation_token is not None and (not isinstance(continuation_token, str) or len(continuation_token) > 1024):
            raise ValueError("invalid continuation token")
        entries: list[ObjectInfo] = []
        for path in self.objects_root.rglob("*"):
            if not path.is_file() or path.is_symlink():
                continue
            try:
                relative = path.relative_to(self.objects_root).as_posix()
                _validate_key(relative)
            except ValueError:
                continue
            if not relative.startswith(clean_prefix) or (continuation_token and relative <= continuation_token):
                continue
            stat = path.stat()
            entries.append(ObjectInfo(relative, stat.st_size, datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat()))
        entries.sort(key=lambda item: item.key)
        page = entries[:limit]
        next_token = page[-1].key if len(entries) > limit and page else None
        return page, next_token

    def put(self, key: str, body: bytes, *, content_type: str = "application/octet-stream",
            metadata: dict[str, str] | None = None) -> StoredObject:
        if not isinstance(body, bytes):
            raise TypeError("object body must be bytes")
        if not isinstance(content_type, str) or not content_type or len(content_type) > 256:
            raise ValueError("content_type must be a non-empty string of at most 256 characters")
        clean_metadata = _validate_metadata(metadata)
        object_path, metadata_path = self._paths(key)
        self._atomic_write(object_path, body)
        try:
            self._atomic_write(metadata_path, json.dumps({
                "content_type": content_type, "metadata": clean_metadata,
            }, sort_keys=True).encode("utf-8"))
        except Exception:
            object_path.unlink(missing_ok=True)
            raise
        return StoredObject(key=key, body=body, content_type=content_type, metadata=clean_metadata)

    def get(self, key: str) -> StoredObject:
        object_path, metadata_path = self._paths(key)
        body = object_path.read_bytes()
        stored = json.loads(metadata_path.read_text(encoding="utf-8"))
        return StoredObject(
            key=key,
            body=body,
            content_type=stored.get("content_type", "application/octet-stream"),
            metadata=stored.get("metadata", {}),
        )

    def delete(self, key: str) -> None:
        object_path, metadata_path = self._paths(key)
        object_path.unlink(missing_ok=True)
        metadata_path.unlink(missing_ok=True)
        for parent in {object_path.parent, metadata_path.parent}:
            if parent.is_dir():
                self._fsync_directory(parent)

    def exists(self, key: str) -> bool:
        object_path, _ = self._paths(key)
        return object_path.is_file()


class S3ObjectStore:
    """S3-compatible adapter; credentials are obtained from the boto3 provider chain."""

    def __init__(self, bucket: str, *, endpoint_url: str | None = None, region_name: str | None = None,
                 client=None) -> None:
        if not bucket or len(bucket) > 255:
            raise ValueError("bucket must be a non-empty name")
        if endpoint_url:
            parsed = urlsplit(endpoint_url)
            if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
                raise ValueError("S3 endpoint URL must use HTTPS and contain no embedded credentials or fragment")
        if client is None:
            try:
                import boto3
            except ImportError as exc:
                raise RuntimeError("Install tiger-cloud[s3] to use S3-compatible storage") from exc
            client = boto3.client("s3", endpoint_url=endpoint_url, region_name=region_name)
        self.bucket = bucket
        self.client = client

    def list_objects(self, prefix: str = "", *, limit: int = 100,
                     continuation_token: str | None = None) -> tuple[list[ObjectInfo], str | None]:
        if not 1 <= limit <= 500:
            raise ValueError("list limit must be between 1 and 500")
        clean_prefix = str(_validate_key(prefix.rstrip("/"))) if prefix else ""
        if prefix.endswith("/"):
            clean_prefix += "/"
        kwargs = {"Bucket": self.bucket, "Prefix": clean_prefix, "MaxKeys": limit}
        if continuation_token:
            if len(continuation_token) > 2048:
                raise ValueError("invalid continuation token")
            kwargs["ContinuationToken"] = continuation_token
        response = self.client.list_objects_v2(**kwargs)
        objects = [
            ObjectInfo(item["Key"], int(item.get("Size", 0)),
                       item.get("LastModified", datetime.now(timezone.utc)).isoformat())
            for item in response.get("Contents", [])
        ]
        return objects, response.get("NextContinuationToken") if response.get("IsTruncated") else None

    def put(self, key: str, body: bytes, *, content_type: str = "application/octet-stream",
            metadata: dict[str, str] | None = None) -> StoredObject:
        _validate_key(key)
        if not isinstance(body, bytes):
            raise TypeError("object body must be bytes")
        if not content_type or len(content_type) > 256:
            raise ValueError("content_type must be a non-empty string of at most 256 characters")
        clean_metadata = _validate_metadata(metadata)
        encryption = os.getenv("TIGER_CLOUD_S3_SSE", "AES256").strip().lower()
        if encryption not in {"aes256", "aws:kms", "aws_kms"}:
            raise ValueError("TIGER_CLOUD_S3_SSE must be AES256 or aws:kms")
        request = {
            "Bucket": self.bucket, "Key": key, "Body": body,
            "ContentType": content_type, "Metadata": clean_metadata,
            "ServerSideEncryption": "AES256" if encryption == "aes256" else "aws:kms",
        }
        if encryption != "aes256":
            kms_key = os.getenv("TIGER_CLOUD_S3_KMS_KEY_ID")
            if not kms_key:
                raise ValueError("TIGER_CLOUD_S3_KMS_KEY_ID is required for SSE-KMS")
            request["SSEKMSKeyId"] = kms_key
        response = self.client.put_object(**request)
        return StoredObject(key=key, body=body, content_type=content_type,
                            metadata=clean_metadata, etag=response.get("ETag"))

    def get(self, key: str) -> StoredObject:
        _validate_key(key)
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=key)
        except Exception as exc:
            response_error = getattr(exc, "response", {})
            code = response_error.get("Error", {}).get("Code")
            status = response_error.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if code in {"404", "NoSuchKey", "NotFound"} or status == 404:
                raise FileNotFoundError(key) from exc
            raise
        try:
            body = response["Body"].read()
        finally:
            response["Body"].close()
        return StoredObject(
            key=key,
            body=body,
            content_type=response.get("ContentType", "application/octet-stream"),
            metadata=response.get("Metadata", {}),
            etag=response.get("ETag"),
        )

    def delete(self, key: str) -> None:
        _validate_key(key)
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def exists(self, key: str) -> bool:
        _validate_key(key)
        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
            return True
        except Exception as exc:
            response = getattr(exc, "response", {})
            code = response.get("Error", {}).get("Code")
            if code in {"404", "NoSuchKey", "NotFound"}:
                return False
            raise


def object_store_from_env() -> ObjectStore:
    """Build the configured adapter; S3 credentials come from the standard SDK chain."""
    backend = os.getenv("TIGER_CLOUD_OBJECT_STORE", "local").strip().lower()
    if backend == "local":
        root = os.getenv("TIGER_CLOUD_OBJECT_ROOT", "./.tiger-cloud-objects")
        return LocalObjectStore(root)
    if backend == "s3":
        bucket = os.getenv("TIGER_CLOUD_S3_BUCKET")
        if not bucket:
            raise RuntimeError("TIGER_CLOUD_S3_BUCKET is required when object storage is s3")
        return S3ObjectStore(
            bucket,
            endpoint_url=os.getenv("TIGER_CLOUD_S3_ENDPOINT_URL"),
            region_name=os.getenv("TIGER_CLOUD_S3_REGION"),
        )
    raise ValueError(f"unsupported TIGER_CLOUD_OBJECT_STORE backend: {backend}")
