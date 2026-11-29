"""What every AppLink callback shares: the URL secret, the rate limit and the redacted record.

The callbacks are unauthenticated and AppLink signs nothing, so the only check available is a
secret in the URL registered in AppLink's portal (`?k=...`). Without `APPLINK_WEBHOOK_SECRET`
every callback answers 404: an endpoint that cannot tell a real callback from a forged one is
better switched off.
"""

import hashlib
import secrets
from datetime import timedelta
from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from app.applink import phone as applink_phone
from app.core import rate_limit
from app.core.config import get_settings
from app.core.errors import ApiError
from app.models import AppLinkEvent, AppLinkEventKind

# Generous: enough that a real burst of delivery reports is never dropped, low enough that a
# flood can't fill the table.
WEBHOOK_HITS_PER_HOUR = 600

# Where each payload carries the subscriber's number: `sourceAddress` on an inbound SMS,
# `destinationAddress` on a delivery report, `subscriberId` on a subscription notification.
# The others are kept so an undocumented variant is still redacted.
NUMBER_KEYS = ("subscriberId", "sourceAddress", "destinationAddress", "msisdn")
STATUS_KEYS = ("deliveryStatus", "status", "subscriptionStatus", "statusCode")
# The subscription notification carries our own API key in its body. It must never be stored.
_SECRET_KEYS = frozenset({"password"})


def first(payload: dict[str, Any], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def guard(db: Session, request: Request) -> None:
    """404 unless the URL carries the secret we registered with AppLink; then rate-limited."""
    expected = get_settings().applink_webhook_secret
    provided = request.query_params.get("k", "")
    if not expected or not secrets.compare_digest(expected, provided):
        raise ApiError(404, "not_found")
    rate_limit.hit(
        db,
        rate_limit.Limit("sms_webhook_ip", WEBHOOK_HITS_PER_HOUR, timedelta(hours=1)),
        rate_limit.client_ip(request),
    )


def record(
    db: Session,
    request: Request,
    kind: AppLinkEventKind,
    payload: dict[str, Any],
) -> AppLinkEvent:
    """Stores the callback with the number redacted and our API key dropped. Caller commits."""
    raw_number = first(payload, NUMBER_KEYS)
    safe = {key: value for key, value in payload.items() if key not in _SECRET_KEYS}
    for key in NUMBER_KEYS:
        if isinstance(safe.get(key), str):
            safe[key] = applink_phone.redact(safe[key])
    event = AppLinkEvent(
        kind=kind,
        status_code=first(payload, STATUS_KEYS),
        subscriber_hash=digest(raw_number) if raw_number else None,
        # AppLink publishes no egress addresses; keeping the hash lets us learn them and ask
        # for an allowlist later (docs/DEPLOY.md).
        forwarded_ip_hash=digest(rate_limit.client_ip(request)),
        payload_json=safe,
    )
    db.add(event)
    return event
