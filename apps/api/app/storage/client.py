"""The only place that talks to the video bucket (SCREENING_SPEC §4.10).

The bucket is private. Nothing is ever public: the browser uploads with a short-lived presigned
PUT pinned to one size and type, a panel doctor plays with a short-lived presigned GET, and the
API checks and deletes with presigned HEAD / DELETE. Path-style URLs
(`https://<endpoint>/<bucket>/<key>`) work on R2, Spaces, S3 and MinIO alike.

Unconfigured (`S3_*` empty) → `get_store()` is None and the app offers no video at all.
"""

import logging
from datetime import UTC, datetime
from functools import lru_cache
from urllib.parse import urlsplit

import httpx

from app.core.config import get_settings
from app.storage.sigv4 import presign

logger = logging.getLogger(__name__)


class StorageError(RuntimeError):
    """The bucket could not be reached or refused a request."""


class ObjectStore:
    def __init__(
        self,
        *,
        endpoint_url: str,
        bucket: str,
        region: str,
        access_key: str,
        secret_key: str,
        timeout: float,
    ) -> None:
        parts = urlsplit(endpoint_url)
        self._scheme = parts.scheme
        self._host = parts.netloc
        self._prefix = parts.path.rstrip("/")
        self._bucket = bucket
        self._region = region
        self._access_key = access_key
        self._secret_key = secret_key
        # IPv4 only. R2 answers on both, but on a network whose IPv6 is a black hole (common on
        # home ISPs) each IPv6 address hangs for the full timeout before the next is tried, and
        # unlike a browser httpx does not race them, so every call took ~30 s. Binding the
        # source to 0.0.0.0 makes the IPv6 attempts fail at once.
        self._http = httpx.Client(
            timeout=timeout, transport=httpx.HTTPTransport(local_address="0.0.0.0")
        )

    def _url(
        self, method: str, key: str, expires: int, headers: dict[str, str] | None = None
    ) -> str:
        return presign(
            method=method,
            scheme=self._scheme,
            host=self._host,
            path=f"{self._prefix}/{self._bucket}/{key}",
            region=self._region,
            access_key=self._access_key,
            secret_key=self._secret_key,
            now=datetime.now(UTC),
            expires=expires,
            headers=headers,
        )

    def upload_url(
        self, key: str, *, content_type: str, size: int, expires: int
    ) -> tuple[str, dict[str, str]]:
        """A PUT URL and the headers the browser must send with it. Content-Length is signed, so
        the bucket refuses any other size — a client cannot use the URL to park a large file.
        (Browsers set Content-Length themselves from the Blob, which is why it is not returned.)"""
        headers = {"Content-Type": content_type}
        url = self._url("PUT", key, expires, {**headers, "Content-Length": str(size)})
        return url, headers

    def download_url(self, key: str, *, expires: int) -> str:
        return self._url("GET", key, expires)

    def size(self, key: str) -> int | None:
        """The object's size in bytes, or None if it isn't there."""
        try:
            response = self._http.head(self._url("HEAD", key, 60))
        except httpx.HTTPError as error:
            raise StorageError(f"HEAD failed: {type(error).__name__}") from error
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise StorageError(f"HEAD returned {response.status_code}")
        return int(response.headers.get("content-length", "0"))

    def delete(self, key: str) -> None:
        """Idempotent: deleting a missing object is not an error (S3 answers 204 either way)."""
        try:
            response = self._http.delete(self._url("DELETE", key, 60))
        except httpx.HTTPError as error:
            raise StorageError(f"DELETE failed: {type(error).__name__}") from error
        if response.status_code not in (200, 204, 404):
            raise StorageError(f"DELETE returned {response.status_code}")


@lru_cache
def _store() -> ObjectStore | None:
    settings = get_settings()
    if not settings.storage_configured:
        return None
    return ObjectStore(
        endpoint_url=settings.s3_endpoint_url,
        bucket=settings.s3_bucket,
        region=settings.s3_region,
        access_key=settings.s3_access_key_id,
        secret_key=settings.s3_secret_access_key,
        timeout=settings.s3_timeout_seconds,
    )


def get_store() -> ObjectStore | None:
    """The bucket, or None when video storage is not configured. Callers go through the module
    (`storage.get_store()`), so tests can swap in an in-memory fake."""
    return _store()
