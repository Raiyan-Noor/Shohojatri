"""The three SMS-side callbacks AppLink makes to us (COMPANION_SPEC §17).

These are unauthenticated endpoints on the public internet and AppLink signs nothing, so the
rule is narrow and absolute: **a payload here may only append an event row, move a delivery
state, or withdraw SMS consent.** It never verifies a phone, grants access, changes a password
or creates a session. A forged callback can therefore cost someone their marketing messages,
and nothing else. The URL secret and the redacted record live in `core/applink_webhooks.py`.

Every reply is `200 {"statusCode": "S1000"}`, whatever the body contained, because AppLink
retries anything else and a retry loop on a malformed payload is noise with no upside.
"""

import logging
from typing import Any

from fastapi import APIRouter, Request
from sqlalchemy import select

from app.core import applink_webhooks as webhooks
from app.core import sms_consent, subscribers
from app.core.deps import DbSession
from app.models import (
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

# The keyword registered for this app on AppLink ("sjbd STOP" → 21213).
APP_KEYWORD = "sjbd"

# A delivery report names the send by `requestId`; the rest are tolerated, not expected.
_REFERENCE_KEYS = ("requestId", "referenceNo", "messageId")

# Final delivery states, in both AppLink's spelling and the SMPP abbreviation it sometimes
# passes through. ACCEPTED and UNKNOWN are interim — the network took it, nothing more — so
# they leave the row as sent.
_DELIVERED = frozenset({"DELIVERED", "DELIVRD"})
_INTERIM = frozenset({"ACCEPTED", "ACCEPTD", "UNKNOWN", "ENROUTE"})


def _user_for(db: DbSession, payload: dict[str, Any]) -> User | None:
    # On a masked-number application the address is the stored AppLink id, not a number.
    raw = webhooks.first(payload, webhooks.NUMBER_KEYS)
    return subscribers.user_for(db, raw) if raw else None


@router.post("/inbound", operation_id="smsInbound")
def sms_inbound(payload: dict[str, Any], request: Request, db: DbSession) -> AppLinkAck:
    """A text sent to our shortcode. The one thing it can do is switch messages off.

    Acting on STOP is the courteous and expected behaviour, and it is safe here precisely
    because it only ever *removes* consent — a forged payload cannot opt anybody in.
    """
    webhooks.guard(db, request)
    webhooks.record(db, request, AppLinkEventKind.sms_inbound, payload)

    message = payload.get("message")
    words = str(message or "").lower().split()
    # AppLink routes MO texts by keyword, so the parent types "sjbd STOP"; the app keyword may
    # or may not be stripped before it reaches us.
    if words and words[0] == APP_KEYWORD:
        words = words[1:]
    first_word = words[0] if words else ""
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
    """AppLink's subscription status changing. Recorded; an unsubscribe also forgets the id.

    Forgetting is the one effect, and it only ever *stops* us addressing someone (they connect
    again from Settings), so a forged payload can do no more than a STOP could. A REGISTERED
    notice changes nothing: it does not say whose number it is, `/otp/verify` does.
    """
    webhooks.guard(db, request)
    webhooks.record(db, request, AppLinkEventKind.subscription_notification, payload)
    raw = webhooks.first(payload, webhooks.NUMBER_KEYS)
    status = str(payload.get("status") or "").strip().upper()
    if raw and status.startswith("UNREGISTERED"):
        subscribers.forget(db, raw)
    db.commit()
    return AppLinkAck()


@router.post("/delivery-reports", operation_id="smsDeliveryReport")
def delivery_report(payload: dict[str, Any], request: Request, db: DbSession) -> AppLinkAck:
    """Whether one campaign SMS arrived. Moves that one recipient row and nothing else."""
    webhooks.guard(db, request)
    webhooks.record(db, request, AppLinkEventKind.delivery_report, payload)

    reference = webhooks.first(payload, _REFERENCE_KEYS)
    recipient = (
        db.scalar(select(CampaignRecipient).where(CampaignRecipient.sms_reference_no == reference))
        if reference
        else None
    )
    if recipient is None:
        # A report for something we did not send, or sent before a reseed. Kept, not acted on.
        db.commit()
        return AppLinkAck()

    status = (webhooks.first(payload, webhooks.STATUS_KEYS) or "").upper()
    # Only a report on a message we actually sent can move it, so a late report cannot
    # resurrect a cancelled or failed row. An interim state moves nothing.
    if status in _INTERIM:
        db.commit()
        return AppLinkAck()
    if recipient.sms_state in (SmsState.sent, SmsState.delivered, SmsState.undelivered):
        recipient.sms_state = SmsState.delivered if status in _DELIVERED else SmsState.undelivered
        recipient.sms_status_code = status[:16] or None
        recipient.sms_report_at = utcnow()
    db.commit()
    return AppLinkAck()
