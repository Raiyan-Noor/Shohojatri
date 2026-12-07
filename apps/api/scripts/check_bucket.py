"""Check the video bucket end to end, the way the app uses it (docs/DEPLOY.md "Videos").

    uv run python -m scripts.check_bucket [origin ...]

Writes one tiny object through a presigned PUT signed exactly like a clip upload, reads its size
back, plays it through a presigned GET, deletes it, then asks the bucket whether each web origin
(default http://localhost:3000) may PUT from a browser. Prints what failed and what that usually
means. Leaves nothing behind in the bucket.
"""

import secrets
import sys

from app.core.config import get_settings
from app.storage import client

ORIGINS = ["http://localhost:3000"]


def main() -> int:
    store = client.get_store()
    if store is None:
        missing = [
            name
            for name, value in {
                "S3_ENDPOINT_URL": get_settings().s3_endpoint_url,
                "S3_BUCKET": get_settings().s3_bucket,
                "S3_ACCESS_KEY_ID": get_settings().s3_access_key_id,
                "S3_SECRET_ACCESS_KEY": get_settings().s3_secret_access_key,
            }.items()
            if not value
        ]
        print(f"Video storage is not configured. Missing: {', '.join(missing)}")
        return 1

    key = f"healthcheck/{secrets.token_hex(8)}.webm"
    body = b"shohojatri bucket check"
    ok = True

    url, headers = store.upload_url(key, content_type="video/webm", size=len(body), expires=300)
    # The store's own IPv4 client, so this measures the bucket and not this network's IPv6.
    http = store._http
    put = http.put(url, content=body, headers=headers)
    if put.status_code != 200:
        print(f"PUT    failed: {put.status_code} {put.text[:300]}")
        print("       403 = wrong key/secret, a token without Object Read & Write on this")
        print("       bucket, or this computer's clock is off by more than ~15 minutes.")
        return 1
    print("PUT    ok   (presigned, Content-Type and Content-Length signed)")

    size = store.size(key)
    print(f"HEAD   {'ok' if size == len(body) else 'FAILED'}   size {size}")
    ok &= size == len(body)

    get = http.get(store.download_url(key, expires=300), headers={"Range": "bytes=0-9"})
    print(f"GET    {'ok' if get.status_code == 206 else 'FAILED'}   {get.status_code} (range)")
    ok &= get.status_code == 206

    store.delete(key)
    gone = store.size(key) is None
    print(f"DELETE {'ok' if gone else 'FAILED'}")
    ok &= gone

    probe, _ = store.upload_url(key, content_type="video/webm", size=1, expires=60)
    for origin in sys.argv[1:] or ORIGINS:
        preflight = http.options(
            probe,
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "PUT",
                "Access-Control-Request-Headers": "content-type",
            },
        )
        allowed = preflight.headers.get("access-control-allow-origin") in (origin, "*")
        print(f"CORS   {'ok' if allowed else 'BLOCKED'}   {origin}")
        if not allowed:
            print("       Add this origin to the bucket's CORS policy (DEPLOY.md, Videos step 2).")
        ok &= allowed

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
