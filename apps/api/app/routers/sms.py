"""The three callbacks AppLink makes to us (COMPANION_SPEC §17).

These are unauthenticated endpoints on the public internet and AppLink signs nothing, so the
rule is narrow and absolute: **a payload here may only append an event row, move a delivery
state, or withdraw SMS consent.** It never verifies a phone, grants access, changes a password
or creates a session. A forged callback can therefore cost someone their marketing messages,
and nothing else.

The only authenticity check available is a secret in the URL registered in AppLink's dashboard
(`?k=...`). Without `APPLINK_WEBHOOK_SECRET` set, all three answer 404: an endpoint that cannot
tell a real callback from a forged one is better switched off.

Every reply is `200 {"statusCode": "S1000"}`, whatever the body contained, because AppLink
retries anything else and a retry loop on a malformed payload is noise with no upside.
"""

import hashlib
import logging
import secrets
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Request
from sqlalchemy import select

from app.applink import phone as applink_phone
from app.core import rate_limit, sms_consent
from app.core.config import get_settings
from app.core.deps import DbSession
from app.core.errors import ApiError
from app.models import (
    AppLinkEvent,
    AppLinkEventKind,
    CampaignRecipient,
    ConsentSource,
    SmsState,
    User,
)
from app.models.base import utcnow
from app.schemas.meta import AppLinkAck

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/sms", tags=["sms"])

# Generous: enough that a real burst of delivery reports is never dropped, low enough that a
# flood can't fill the table.
WEBHOOK_HITS_PER_HOUR = 600

# A parent texts one of these to the shortcode to stop everything. Matched on the first word,
# case-insensitively, so "STOP please" works too.
STOP_KEYWORDS = frozenset(
    {
        "stop",
        "off",
        "cancel",
        "unsub",
        "unsubscribe",
        # "closed/shut" and "no" — the two a Bangla speaker reaches for.
        "বন্ধ",
        "না",
    }
)

# Where each payload shape might carry the subscriber's number. The exact field names are
# confirmed when the app is approved, so every candidate is tried.
_NUMBER_KEYS = ("subscriberId", "sourceAddress", "destinationAddress", "msisdn")
_REFERENCE_KEYS = ("referenceNo", "requestId", "messageId")
_STATUS_KEYS = ("deliveryStatus", "status", "subscriptionStatus", "statusCode")


def _first(payload: dict[str, Any], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _authentic(request: Request) -> None:
    """404 unless the URL carries the secret we registered with AppLink."""
    expected = get_settings().applink_webhook_secret
    provided = request.query_params.get("k", "")
    if not expected or not secrets.compare_digest(expected, provided):
        raise ApiError(404, "not_found")


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _record(
    db: DbSession,
    request: Request,
    kind: AppLinkEventKind,
    payload: dict[str, Any],
) -> AppLinkEvent:
    """Stores the callback with the subscriber's number redacted. Caller commits."""
    raw_number = _first(payload, _NUMBER_KEYS)
    safe = dict(payload)
    for key in _NUMBER_KEYS:
        if isinstance(safe.get(key), str):
            safe[key] = applink_phone.redact(safe[key])
    event = AppLinkEvent(
        kind=kind,
        status_code=_first(payload, _STATUS_KEYS),
        subscriber_hash=_digest(raw_number) if raw_number else None,
        # AppLink publishes no egress addresses; keeping the hash lets us learn them and ask
        # for an allowlist later (docs/DEPLOY.md).
        forwarded_ip_hash=_digest(rate_limit.client_ip(request)),
        payload_json=safe,
    )
    db.add(event)
    return event


def _guard(db: DbSession, request: Request) -> None:
    _authentic(request)
    rate_limit.hit(
        db,
        rate_limit.Limit("sms_webhook_ip", WEBHOOK_HITS_PER_HOUR, timedelta(hours=1)),
        rate_limit.client_ip(request),
    )


def _user_for(db: DbSession, payload: dict[str, Any]) -> User | None:
    raw = _first(payload, _NUMBER_KEYS)
    phone = applink_phone.from_subscriber_id(raw) if raw else None
    return db.scalar(select(User).where(User.phone == phone)) if phone else None


@router.post("/inbound", operation_id="smsInbound")
def sms_inbound(payload: dict[str, Any], request: Request, db: DbSession) -> AppLinkAck:
    """A text sent to our shortcode. The one thing it can do is switch messages off.

    Acting on STOP is the courteous and expected behaviour, and it is safe here precisely
    because it only ever *removes* consent — a forged payload cannot opt anybody in.
    """
    _guard(db, request)
    _record(db, request, AppLinkEventKind.sms_inbound, payload)

    message = payload.get("message")
    first_word = str(message).strip().split()[0].lower() if str(message or "").strip() else ""
    if first_word in STOP_KEYWORDS:
        user = _user_for(db, payload)
        if user is not None and sms_consent.stop_all(
            db, user, ConsentSource.sms_stop, keyword=first_word
        ):
            logger.info("SMS consent withdrawn by text for user %s", user.id)
    db.commit()
    return AppLinkAck()


@router.post("/subscription-notifications", operation_id="smsSubscriptionNotification")
def subscription_notification(
    payload: dict[str, Any], request: Request, db: DbSession
) -> AppLinkAck:
    """AppLink's DCB subscription status changing. Recorded only.

    Deliberately inert: this is the signal that would tell us a verification enrolled someone
    in a charged subscription (OPEN_QUESTIONS #22), and reading it is how we find out, but it
    must never change anything on its own.
    """
    _guard(db, request)
    _record(db, request, AppLinkEventKind.subscription_notification, payload)
    db.commit()
    return AppLinkAck()


@router.post("/delivery-reports", operation_id="smsDeliveryReport")
def delivery_report(payload: dict[str, Any], request: Request, db: DbSession) -> AppLinkAck:
    """Whether one campaign SMS arrived. Moves that one recipient row and nothing else."""
    _guard(db, request)
    _record(db, request, AppLinkEventKind.delivery_report, payload)

    reference = _first(payload, _REFERENCE_KEYS)
    recipient = (
        db.scalar(select(CampaignRecipient).where(CampaignRecipient.sms_reference_no == reference))
        if reference
        else None
    )
    if recipient is None:
        # A report for something we did not send, or sent before a reseed. Kept, not acted on.
        db.commit()
        return AppLinkAck()

    status = (_first(payload, _STATUS_KEYS) or "").upper()
    # Only a report on a message we actually sent can move it, so a late report cannot
    # resurrect a cancelled or failed row.
    if recipient.sms_state in (SmsState.sent, SmsState.delivered, SmsState.undelivered):
        recipient.sms_state = SmsState.delivered if status == "DELIVERED" else SmsState.undelivered
        recipient.sms_status_code = status[:16] or None
        recipient.sms_report_at = utcnow()
    db.commit()
    return AppLinkAck()
