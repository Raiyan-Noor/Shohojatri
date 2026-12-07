"""The bucket client (app/storage/): SigV4 presigning checked against AWS's own worked example,
and the URLs the app hands out."""

from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

import pytest

from app.core.config import Settings
from app.storage.client import ObjectStore
from app.storage.sigv4 import presign

# "Authenticating Requests: Using Query Parameters (AWS Signature Version 4)", Amazon S3 API
# reference. The example credentials are AWS's published, non-working ones.
AWS_ACCESS = "AKIAIOSFODNN7EXAMPLE"
AWS_SECRET = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"


def test_presign_matches_the_aws_documentation_example() -> None:
    url = presign(
        method="GET",
        scheme="https",
        host="examplebucket.s3.amazonaws.com",
        path="/test.txt",
        region="us-east-1",
        access_key=AWS_ACCESS,
        secret_key=AWS_SECRET,
        now=datetime(2013, 5, 24, tzinfo=UTC),
        expires=86400,
    )
    assert url == (
        "https://examplebucket.s3.amazonaws.com/test.txt"
        "?X-Amz-Algorithm=AWS4-HMAC-SHA256"
        "&X-Amz-Credential=AKIAIOSFODNN7EXAMPLE%2F20130524%2Fus-east-1%2Fs3%2Faws4_request"
        "&X-Amz-Date=20130524T000000Z&X-Amz-Expires=86400&X-Amz-SignedHeaders=host"
        "&X-Amz-Signature=aeeed9bbccd4d02ee5c0109b86d86835f995330da4c265957d157751f604d404"
    )


def test_presign_refuses_a_lifetime_sigv4_would_reject() -> None:
    with pytest.raises(ValueError):
        presign(
            method="GET",
            scheme="https",
            host="h",
            path="/k",
            region="auto",
            access_key="a",
            secret_key="s",
            now=datetime(2026, 1, 1, tzinfo=UTC),
            expires=8 * 24 * 3600,
        )


def store() -> ObjectStore:
    return ObjectStore(
        endpoint_url="https://acct.r2.cloudflarestorage.com",
        bucket="shohojatri-clips",
        region="auto",
        access_key="key",
        secret_key="secret",
        timeout=5,
    )


def test_an_upload_url_pins_the_size_and_the_type() -> None:
    """The bucket refuses a PUT whose Content-Length or Content-Type differs from what was
    signed — which is what stops a presigned URL being used to park a large file."""
    url, headers = store().upload_url(
        "screenings/1/rtn-ab.webm", content_type="video/webm", size=1234, expires=900
    )
    parts = urlsplit(url)
    assert parts.netloc == "acct.r2.cloudflarestorage.com"
    assert parts.path == "/shohojatri-clips/screenings/1/rtn-ab.webm"
    query = parse_qs(parts.query)
    assert query["X-Amz-SignedHeaders"] == ["content-length;content-type;host"]
    assert query["X-Amz-Expires"] == ["900"]
    # The browser sets Content-Length itself from the Blob; only the type is sent explicitly.
    assert headers == {"Content-Type": "video/webm"}


def test_a_download_url_signs_only_the_host() -> None:
    url = store().download_url("screenings/1/rtn-ab.webm", expires=1800)
    query = parse_qs(urlsplit(url).query)
    assert query["X-Amz-SignedHeaders"] == ["host"]
    assert "X-Amz-Signature" in query


def test_storage_is_all_or_nothing_in_production() -> None:
    base = {
        "env": "production",
        "database_url": "postgresql://u:p@h/db",
        "jwt_secret": "x" * 40,
        "openai_api_key": "k",
        "public_web_url": "https://web.example",
    }
    assert Settings(**base).production_problems() == []
    half = Settings(**base, s3_bucket="clips").production_problems()
    assert any("S3_ENDPOINT_URL" in p for p in half)
    plain_http = Settings(
        **base,
        s3_endpoint_url="http://minio.local",
        s3_bucket="clips",
        s3_access_key_id="a",
        s3_secret_access_key="s",
    ).production_problems()
    assert plain_http == ["S3_ENDPOINT_URL must be https://"]
