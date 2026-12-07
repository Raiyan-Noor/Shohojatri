"""AWS Signature Version 4 query-string presigning, for any S3-compatible store (Cloudflare R2,
DigitalOcean Spaces, AWS S3, MinIO).

Pure and stdlib-only, so it is unit-tested against the worked example in the AWS documentation
(tests/test_storage.py) instead of pulling in boto3 (~80 MB installed) for four calls. Every
request the app makes to the bucket is a presigned URL: the browser PUTs and plays with one, and
`client.py` sends HEAD and DELETE with one through httpx.

Reference: "Authenticating Requests: Using Query Parameters (AWS Signature Version 4)".
"""

import hashlib
import hmac
from datetime import datetime
from urllib.parse import quote

ALGORITHM = "AWS4-HMAC-SHA256"
SERVICE = "s3"
UNSIGNED_PAYLOAD = "UNSIGNED-PAYLOAD"
# SigV4 caps a presigned URL's lifetime at seven days.
MAX_EXPIRES = 7 * 24 * 3600


def _encode(value: str, *, keep_slash: bool = False) -> str:
    """RFC 3986 encoding as SigV4 wants it: only A-Z a-z 0-9 - _ . ~ stay as they are."""
    return quote(value, safe="/~" if keep_slash else "~")


def _hmac(key: bytes, message: str) -> bytes:
    return hmac.new(key, message.encode(), hashlib.sha256).digest()


def signing_key(secret_key: str, date: str, region: str) -> bytes:
    k_date = _hmac(("AWS4" + secret_key).encode(), date)
    k_region = _hmac(k_date, region)
    k_service = _hmac(k_region, SERVICE)
    return _hmac(k_service, "aws4_request")


def presign(
    *,
    method: str,
    scheme: str,
    host: str,
    path: str,
    region: str,
    access_key: str,
    secret_key: str,
    now: datetime,
    expires: int,
    headers: dict[str, str] | None = None,
) -> str:
    """A URL that performs `method` on `path` until `expires` seconds after `now`.

    `headers` become signed headers: the caller must send exactly these values (this is how a
    PUT is pinned to one Content-Type and one Content-Length). `host` is always signed. `now`
    must be UTC.
    """
    if not 1 <= expires <= MAX_EXPIRES:
        raise ValueError(f"expires must be 1..{MAX_EXPIRES} seconds")
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date = amz_date[:8]
    scope = f"{date}/{region}/{SERVICE}/aws4_request"

    signed = {"host": host, **{k.lower(): v.strip() for k, v in (headers or {}).items()}}
    names = sorted(signed)
    signed_headers = ";".join(names)
    canonical_headers = "".join(f"{name}:{signed[name]}\n" for name in names)

    query = {
        "X-Amz-Algorithm": ALGORITHM,
        "X-Amz-Credential": f"{access_key}/{scope}",
        "X-Amz-Date": amz_date,
        "X-Amz-Expires": str(expires),
        "X-Amz-SignedHeaders": signed_headers,
    }
    canonical_query = "&".join(f"{_encode(k)}={_encode(v)}" for k, v in sorted(query.items()))
    canonical_uri = _encode(path, keep_slash=True)
    canonical_request = "\n".join(
        [
            method.upper(),
            canonical_uri,
            canonical_query,
            canonical_headers,
            signed_headers,
            UNSIGNED_PAYLOAD,
        ]
    )
    string_to_sign = "\n".join(
        [ALGORITHM, amz_date, scope, hashlib.sha256(canonical_request.encode()).hexdigest()]
    )
    signature = hmac.new(
        signing_key(secret_key, date, region), string_to_sign.encode(), hashlib.sha256
    ).hexdigest()
    return f"{scheme}://{host}{canonical_uri}?{canonical_query}&X-Amz-Signature={signature}"
