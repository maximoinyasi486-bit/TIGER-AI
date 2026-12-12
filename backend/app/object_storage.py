"""S3-compatible object storage adapter for TIGER CLOUD.

The adapter is deliberately lazy: importing the API never creates a network
connection. Configure a MinIO/S3 endpoint and bucket before using it. Bucket
creation and infrastructure provisioning are intentionally operator-managed.
"""
from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass
from typing import Any
from uuid import UUID

_BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")
_SEGMENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


@dataclass(frozen=True)
class ObjectStorageSettings:
    endpoint_url: str | None
    bucket: str
    access_key_id: str
    secret_access_key: str
    region: str = "us-east-1"

    @classmethod
    def from_env(cls) -> "ObjectStorageSettings | None":
        bucket = (os.getenv("TIGER_CLOUD_OBJECT_BUCKET") or os.getenv("TIGER_CLOUD_S3_BUCKET") or "").strip()
        access = (os.getenv("TIGER_CLOUD_OBJECT_ACCESS_KEY_ID") or os.getenv("TIGER_CLOUD_S3_ACCESS_KEY") or os.getenv("AWS_ACCESS_KEY_ID") or "").strip()
        secret = (os.getenv("TIGER_CLOUD_OBJECT_SECRET_ACCESS_KEY") or os.getenv("TIGER_CLOUD_S3_SECRET_KEY") or os.getenv("AWS_SECRET_ACCESS_KEY") or "").strip()
        if not (bucket and access and secret):
            return None
        endpoint = (os.getenv("TIGER_CLOUD_OBJECT_ENDPOINT_URL") or os.getenv("TIGER_CLOUD_S3_ENDPOINT_URL") or os.getenv("TIGER_CLOUD_S3_ENDPOINT") or "").strip() or None
        region = (os.getenv("TIGER_CLOUD_OBJECT_REGION") or os.getenv("AWS_DEFAULT_REGION") or "us-east-1").strip()
        return cls(endpoint, bucket, access, secret, region)


class ObjectStorageNotConfigured(RuntimeError):
    pass


class S3ObjectStorage:
    """Workspace-prefixed object operations over MinIO or another S3 API."""

    def __init__(self, settings: ObjectStorageSettings, client: Any | None = None) -> None:
        if not _BUCKET_RE.fullmatch(settings.bucket):
            raise ValueError("Object storage bucket name is invalid")
        self.settings = settings
        self._client = client

    @classmethod
    def from_env(cls, client: Any | None = None) -> "S3ObjectStorage":
        settings = ObjectStorageSettings.from_env()
        if settings is None:
            raise ObjectStorageNotConfigured("S3-compatible object storage is not configured")
        return cls(settings, client=client)

    def _get_client(self):
        if self._client is None:
            try:
                import boto3
                from botocore.config import Config
            except ImportError as error:
                raise RuntimeError("Install the backend requirements to use S3 object storage") from error
            self._client = boto3.client(
                "s3",
                endpoint_url=self.settings.endpoint_url,
                aws_access_key_id=self.settings.access_key_id,
                aws_secret_access_key=self.settings.secret_access_key,
                region_name=self.settings.region,
                config=Config(s3={"addressing_style": "path"}, retries={"max_attempts": 1, "mode": "standard"}, connect_timeout=2, read_timeout=3),
            )
        return self._client

    @staticmethod
    def _key(workspace_id: str | UUID, object_name: str) -> str:
        workspace = str(UUID(str(workspace_id)))
        if not isinstance(object_name, str) or not object_name or len(object_name) > 512:
            raise ValueError("Object name is invalid")
        parts = object_name.split("/")
        if len(parts) > 8 or any(not _SEGMENT_RE.fullmatch(part) or part in {".", ".."} for part in parts):
            raise ValueError("Object name contains an unsafe path segment")
        return f"workspaces/{workspace}/" + "/".join(parts)

    def check(self) -> str:
        try:
            self._get_client().head_bucket(Bucket=self.settings.bucket)
            return "reachable"
        except Exception:
            # Do not return endpoint, bucket credentials, or provider exception details.
            return "unreachable"

    def put(self, workspace_id: str | UUID, object_name: str, content: bytes, content_type: str = "application/octet-stream") -> dict[str, Any]:
        if not isinstance(content, bytes) or not content:
            raise ValueError("Object content must be non-empty bytes")
        if len(content) > 100 * 1024 * 1024:
            raise ValueError("Object uploads are limited to 100 MiB")
        if not isinstance(content_type, str) or len(content_type) > 120 or "/" not in content_type:
            raise ValueError("Object content type is invalid")
        digest = hashlib.sha256(content).hexdigest()
        key = self._key(workspace_id, object_name)
        self._get_client().put_object(
            Bucket=self.settings.bucket,
            Key=key,
            Body=content,
            ContentLength=len(content),
            ContentType=content_type,
            Metadata={"sha256": digest},
        )
        return {"key": key, "bytes": len(content), "sha256": digest, "provider": "s3_compatible"}

    def get(self, workspace_id: str | UUID, object_name: str) -> bytes:
        key = self._key(workspace_id, object_name)
        response = self._get_client().get_object(Bucket=self.settings.bucket, Key=key)
        body = response["Body"]
        try:
            content = body.read(100 * 1024 * 1024 + 1)
        finally:
            body.close()
        if len(content) > 100 * 1024 * 1024:
            raise ValueError("Stored object exceeds the 100 MiB read limit")
        expected = response.get("Metadata", {}).get("sha256")
        if expected and hashlib.sha256(content).hexdigest() != expected:
            raise PermissionError("Stored object integrity verification failed")
        return content

    def list(self, workspace_id: str | UUID, prefix: str = "") -> list[str]:
        if prefix:
            # Reuse the same strict path validation as object operations.
            prefix_key = self._key(workspace_id, prefix)
        else:
            prefix_key = f"workspaces/{UUID(str(workspace_id))}/"
        client = self._get_client()
        paginator = client.get_paginator("list_objects_v2")
        names: list[str] = []
        for page in paginator.paginate(Bucket=self.settings.bucket, Prefix=prefix_key):
            for item in page.get("Contents", []):
                key = item.get("Key", "")
                if key.startswith(f"workspaces/{UUID(str(workspace_id))}/"):
                    names.append(key.removeprefix(f"workspaces/{UUID(str(workspace_id))}/"))
        return sorted(names)

    def delete(self, workspace_id: str | UUID, object_name: str) -> None:
        self._get_client().delete_object(Bucket=self.settings.bucket, Key=self._key(workspace_id, object_name))
