from __future__ import annotations

import hashlib
import hmac
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Self

from app.core.config import Settings, get_settings


def _sign_hmac(key: bytes, message: str) -> bytes:
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()


def _signing_key(secret_key: str, date_stamp: str, region: str, service: str) -> bytes:
    k_date = _sign_hmac(f"AWS4{secret_key}".encode(), date_stamp)
    k_region = _sign_hmac(k_date, region)
    k_service = _sign_hmac(k_region, service)
    return _sign_hmac(k_service, "aws4_request")


class S3ClientError(RuntimeError):
    """Raised when an S3/MinIO request fails with an HTTP or transport error."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class S3Client:
    """Minimal S3-compatible client with AWS SigV4 signing, timeouts, and context management."""

    def __init__(
        self,
        *,
        endpoint: str,
        access_key: str,
        secret_key: str,
        bucket: str,
        secure: bool = False,
        region: str = "us-east-1",
        timeout: float = 2.0,
    ) -> None:
        self.endpoint = endpoint.rstrip("/")
        self.access_key = access_key
        self.secret_key = secret_key
        self.bucket = bucket
        self.secure = secure
        self.region = region
        self.timeout = timeout
        self._closed = False

    @property
    def base_url(self) -> str:
        scheme = "https" if self.secure else "http"
        return f"{scheme}://{self.endpoint}"

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()

    def close(self) -> None:
        """Mark the client session as closed."""
        self._closed = True

    def _ensure_open(self) -> None:
        if self._closed:
            raise S3ClientError("S3Client session is closed")

    def _request(
        self,
        method: str,
        path: str,
        *,
        body: bytes = b"",
        content_type: str | None = None,
    ) -> tuple[int, bytes]:
        self._ensure_open()
        now = datetime.now(tz=UTC)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now.strftime("%Y%m%d")

        parsed = urllib.parse.urlsplit(f"{self.base_url}{path}")
        canonical_uri = urllib.parse.quote(parsed.path or "/", safe="/~")
        canonical_querystring = parsed.query
        payload_hash = hashlib.sha256(body).hexdigest()

        headers: dict[str, str] = {
            "host": parsed.netloc,
            "x-amz-content-sha256": payload_hash,
            "x-amz-date": amz_date,
        }
        if content_type:
            headers["content-type"] = content_type

        sorted_keys = sorted(headers.keys())
        canonical_headers = "".join(f"{k}:{headers[k]}\n" for k in sorted_keys)
        signed_headers = ";".join(sorted_keys)

        canonical_request = "\n".join(
            [
                method,
                canonical_uri,
                canonical_querystring,
                canonical_headers,
                signed_headers,
                payload_hash,
            ]
        )
        credential_scope = f"{date_stamp}/{self.region}/s3/aws4_request"
        string_to_sign = "\n".join(
            [
                "AWS4-HMAC-SHA256",
                amz_date,
                credential_scope,
                hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
            ]
        )
        signing_key = _signing_key(self.secret_key, date_stamp, self.region, "s3")
        signature = hmac.new(
            signing_key, string_to_sign.encode("utf-8"), hashlib.sha256
        ).hexdigest()

        authorization = (
            f"AWS4-HMAC-SHA256 Credential={self.access_key}/{credential_scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        )
        request_headers = {
            "x-amz-content-sha256": payload_hash,
            "x-amz-date": amz_date,
            "Authorization": authorization,
        }
        if content_type:
            request_headers["Content-Type"] = content_type

        req = urllib.request.Request(
            f"{self.base_url}{path}",
            data=body if method in {"PUT", "POST"} else None,
            headers=request_headers,
            method=method,
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # noqa: S310
                return resp.status, resp.read()
        except urllib.error.HTTPError as exc:
            raise S3ClientError(
                f"S3 request {method} {path} failed with HTTP {exc.code}",
                status_code=exc.code,
            ) from exc
        except Exception as exc:
            raise S3ClientError(f"S3 request {method} {path} failed: {exc}") from exc

    def head_bucket(self, bucket: str | None = None) -> bool:
        """Return True if the bucket exists and is accessible."""
        target = bucket or self.bucket
        try:
            status_code, _ = self._request("HEAD", f"/{target}")
            return 200 <= status_code < 300
        except S3ClientError as exc:
            if exc.status_code == 404:
                return False
            raise

    def ensure_bucket(self, bucket: str | None = None) -> None:
        """Create the bucket if it does not already exist."""
        target = bucket or self.bucket
        if not self.head_bucket(target):
            self._request("PUT", f"/{target}")

    def put_object(
        self,
        key: str,
        data: bytes,
        *,
        bucket: str | None = None,
        content_type: str = "application/octet-stream",
    ) -> None:
        """Upload an object to the configured bucket."""
        target = bucket or self.bucket
        clean_key = key.lstrip("/")
        self._request("PUT", f"/{target}/{clean_key}", body=data, content_type=content_type)

    def get_object(self, key: str, *, bucket: str | None = None) -> bytes:
        """Download an object's bytes from the configured bucket."""
        target = bucket or self.bucket
        clean_key = key.lstrip("/")
        _, payload = self._request("GET", f"/{target}/{clean_key}")
        return payload

    def delete_object(self, key: str, *, bucket: str | None = None) -> None:
        """Delete an object from the configured bucket."""
        target = bucket or self.bucket
        clean_key = key.lstrip("/")
        self._request("DELETE", f"/{target}/{clean_key}")

    def is_healthy(self) -> bool:
        """Check MinIO/S3 liveness endpoint with the configured timeout."""
        self._ensure_open()
        url = f"{self.base_url}/minio/health/live"
        try:
            with urllib.request.urlopen(url, timeout=self.timeout) as resp:  # noqa: S310
                return 200 <= resp.status < 300
        except Exception:
            return False


def create_s3_client(settings: Settings | None = None) -> S3Client:
    """Create an S3Client instance from application settings."""
    cfg = settings or get_settings()
    return S3Client(
        endpoint=cfg.minio_endpoint,
        access_key=cfg.minio_access_key,
        secret_key=cfg.minio_secret_key,
        bucket=cfg.minio_bucket,
        secure=cfg.minio_secure,
        region=cfg.s3_region,
        timeout=cfg.s3_timeout_seconds,
    )


@contextmanager
def s3_session(settings: Settings | None = None) -> Iterator[S3Client]:
    """Yield an S3Client with explicit timeout and close it on exit."""
    with create_s3_client(settings) as client:
        yield client


def ping_s3(settings: Settings | None = None) -> bool:
    """Verify object storage liveness using a bounded context-managed session."""
    try:
        with s3_session(settings) as client:
            return client.is_healthy()
    except Exception:
        return False
