"""Allowlisted HTTPS model acquisition into the verified artifact cache."""
from __future__ import annotations

from urllib.parse import urljoin, urlsplit

import httpx

from tiger_cloud.model_artifacts import ModelArtifactCache
from tiger_cloud.model_runtime import ModelManifest


class ModelDownloadError(ValueError):
    """Sanitized acquisition failure."""


class AllowlistedModelDownloader:
    def __init__(
        self,
        cache: ModelArtifactCache,
        *,
        allowed_hosts: set[str],
        max_redirects: int = 4,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.cache = cache
        self.allowed_hosts = {host.lower().rstrip(".") for host in allowed_hosts if host.strip()}
        if not self.allowed_hosts:
            raise ValueError("at least one trusted model source host is required")
        if not 0 <= max_redirects <= 5:
            raise ValueError("max_redirects must be between 0 and 5")
        self.max_redirects = max_redirects
        self.transport = transport

    def _validate_url(self, url: str) -> None:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower().rstrip(".")
        if (
            parsed.scheme != "https"
            or host not in self.allowed_hosts
            or parsed.port not in (None, 443)
            or parsed.username is not None
            or parsed.password is not None
            or parsed.fragment
        ):
            raise ModelDownloadError("model source URL is not permitted")

    async def acquire(self, manifest: ModelManifest, source_url: str, *, tenant_id: str) -> int:
        current_url = source_url
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(120.0, connect=10.0),
                follow_redirects=False,
                transport=self.transport,
                limits=httpx.Limits(max_connections=2, max_keepalive_connections=1),
            ) as client:
                for redirect_count in range(self.max_redirects + 1):
                    self._validate_url(current_url)
                    async with client.stream("GET", current_url) as response:
                        if response.status_code in {301, 302, 303, 307, 308}:
                            location = response.headers.get("location")
                            if not location or redirect_count >= self.max_redirects:
                                raise ModelDownloadError("model source redirect limit exceeded")
                            current_url = urljoin(current_url, location)
                            continue
                        if response.status_code != 200:
                            raise ModelDownloadError("model source returned an unsuccessful response")
                        content_length = response.headers.get("content-length")
                        if content_length:
                            try:
                                declared_size = int(content_length)
                            except ValueError as exc:
                                raise ModelDownloadError("model source returned invalid size metadata") from exc
                            if declared_size > self.cache.max_bytes:
                                raise ModelDownloadError("model artifact exceeds configured cache quota")
                        path = await self.cache.install(
                            manifest, response.aiter_bytes(), tenant_id=tenant_id
                        )
                        return path.stat().st_size
            raise ModelDownloadError("model source redirect limit exceeded")
        except ModelDownloadError:
            raise
        except (httpx.HTTPError, OSError, ValueError) as exc:
            raise ModelDownloadError("model acquisition failed") from exc
