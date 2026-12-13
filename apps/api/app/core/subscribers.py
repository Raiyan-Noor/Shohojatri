"""Who a user is to AppLink, and connecting a number to it (COMPANION_SPEC §3.1, §17).

ShohoBD is a **masked-number** AppLink application. AppLink names each subscriber by an opaque
`tel:<id>`, and SMS, CaaS and subscription lookups accept nothing else: a plain number gets
E1951 ("Format of the address is invalid Or User Already UnRegistered"). AppLink hands the id
over in three places, and only one of them also says whose it is: the answer to `/otp/verify`,
for the number we asked a code for. So that is where `users.applink_subscriber_id` is learnt,
by either of two flows:

* a password reset for a user we cannot reach yet (`password_reset.py`), or
* `connect`: a signed-in user asks for AppLink's code on their own number.

Both subscribe the number to ShohoBD (৳1.39 a day, said on screen first). On a plain-number
application the same answer carries `tel:8801…`, so nothing here depends on the kind.

The id is opaque: never parsed, never logged, never sent to the browser.
"""

import secrets
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.applink import client as applink
from app.applink import phone as applink_phone
from app.applink import status as applink_status
from app.core import otp_limits, rate_limit
from app.core.config import get_settings
from app.core.errors import ApiError
from app.models import OtpChallenge, OtpPurpose, User
from app.models.base import utcnow


def address(user: User) -> str | None:
    """Where AppLink reaches this user, or None if they are not connected."""
    return user.applink_subscriber_id


def remember(db: Session, user: User, subscriber_id: str) -> None:
    """Stores the id AppLink gave for this user's number. Caller commits."""
    if user.applink_subscriber_id == subscriber_id:
        return
    # An id belongs to one number; if it was another account's, that number changed hands.
    for other in db.scalars(
        select(User).where(User.applink_subscriber_id == subscriber_id, User.id != user.id)
    ):
        other.applink_subscriber_id = None
    db.flush()
    user.applink_subscriber_id = subscriber_id


def forget(db: Session, subscriber_id: str) -> None:
    """The subscriber left (a STOP, or AppLink's UNREGISTERED). Caller commits."""
    for user in db.scalars(select(User).where(User.applink_subscriber_id == subscriber_id)):
        user.applink_subscriber_id = None


def lost(db: Session, user: User, exc: applink.AppLinkStatusError) -> None:
    """After a refused send: E1951 on a stored id means they unsubscribed since. Commits."""
    if exc.status_code == "E1951" and user.applink_subscriber_id is not None:
        user.applink_subscriber_id = None
        db.commit()


def user_for(db: Session, subscriber_id: str) -> User | None:
    """The account behind an address AppLink sent us (an incoming SMS, a notice)."""
    user = db.scalar(select(User).where(User.applink_subscriber_id == subscriber_id))
    if user is not None:
        return user
    # A plain-number application sends the number itself.
    phone = applink_phone.from_subscriber_id(subscriber_id)
    return db.scalar(select(User).where(User.phone == phone)) if phone else None


def request_code(phone: str) -> str:
    """Asks AppLink to text its subscription code; returns the referenceNo.

    Raises 409 `sms_already_subscribed` (E1351: subscribed, but we never learnt the id) or
    503 `sms_unavailable`.
    """
    try:
        return applink.request_otp(applink_phone.to_subscriber_id(phone)).reference_no
    except applink.AppLinkStatusError as exc:
        raise applink_status.api_error(exc.status_code) from exc
    except (applink.AppLinkNotConfiguredError, applink.AppLinkError) as exc:
        raise ApiError(503, "sms_unavailable") from exc


def check_code(reference_no: str, otp: str) -> str:
    """Checks AppLink's code; returns the subscriber id it answered with ("" if none).

    Raises 400 `otp_invalid`, 410 `otp_expired` or 503 `sms_unavailable`.
    """
    try:
        return applink.verify_otp(reference_no, otp).subscriber_id
    except applink.AppLinkStatusError as exc:
        raise applink_status.api_error(exc.status_code) from exc
    except (applink.AppLinkNotConfiguredError, applink.AppLinkError) as exc:
        raise ApiError(503, "sms_unavailable") from exc


# --- connecting a signed-in user's number ----------------------------------------------------


@dataclass(frozen=True)
class Started:
    token: str
    expires_at: datetime


def _reachable_phone(user: User) -> str:
    if not user.phone:
        raise ApiError(400, "sms_no_phone")
    if not applink_phone.is_banglalink(user.phone):
        raise ApiError(400, "otp_operator_unsupported")
    return user.phone


def connect(db: Session, user: User, client_ip: str) -> Started:
    """Texts AppLink's code to the user's own number. Commits.

    Raises 409 `sms_already_connected` or `sms_already_subscribed`, 400 `sms_no_phone` or
    `otp_operator_unsupported`, 429 `otp_daily_limit`, 503 `sms_unavailable`.
    """
    if user.applink_subscriber_id is not None:
        raise ApiError(409, "sms_already_connected")
    phone = _reachable_phone(user)
    if not applink.is_configured():
        raise ApiError(503, "sms_unavailable")
    rate_limit.hit(db, otp_limits.ip_limit(), client_ip)

    now = utcnow()
    live = db.scalar(
        select(OtpChallenge)
        .where(
            OtpChallenge.user_id == user.id,
            OtpChallenge.purpose == OtpPurpose.sms_subscription,
            OtpChallenge.consumed_at.is_(None),
            OtpChallenge.expires_at > now,
        )
        .order_by(OtpChallenge.created_at.desc())
        .limit(1)
    )
    # A double tap must not send (and charge for) a second message.
    if live is not None and now - live.created_at < otp_limits.RESEND_COOLDOWN:
        return Started(live.token, live.expires_at)

    # Shares the reset's per-number cap: both send a paid message to the same phone.
    limit = otp_limits.phone_limit()
    rate_limit.check(db, limit, phone)
    rate_limit.record(db, limit, phone)
    reference_no = request_code(phone)
    if live is not None:
        live.expires_at = now

    challenge = OtpChallenge(
        token=secrets.token_urlsafe(16),
        purpose=OtpPurpose.sms_subscription,
        user_id=user.id,
        phone_hash=otp_limits.digest(phone),
        reference_no=reference_no,
        expires_at=now + otp_limits.OTP_LIFETIME,
    )
    db.add(challenge)
    db.commit()
    return Started(challenge.token, challenge.expires_at)


def confirm(db: Session, user: User, client_ip: str, token: str, otp: str) -> User:
    """Checks the code and keeps the id AppLink answers with. Commits.

    Raises 410 `otp_expired`, 400 `otp_invalid`, 429 `otp_too_many_attempts`,
    503 `sms_unavailable`.
    """
    rate_limit.hit(db, otp_limits.verify_ip_limit(), client_ip)
    challenge = db.scalar(
        select(OtpChallenge).where(
            OtpChallenge.token == token,
            OtpChallenge.purpose == OtpPurpose.sms_subscription,
            OtpChallenge.user_id == user.id,
        )
    )
    now = utcnow()
    if (
        challenge is None
        or challenge.consumed_at is not None
        or challenge.expires_at <= now
        or challenge.reference_no is None
    ):
        raise ApiError(410, "otp_expired")
    if challenge.attempts >= get_settings().otp_verify_attempts:
        raise ApiError(429, "otp_too_many_attempts")
    challenge.attempts += 1
    db.commit()

    subscriber_id = check_code(challenge.reference_no, otp)
    if not subscriber_id:
        # Subscribed, but with nothing to address them by; saying "connected" would be a lie.
        raise ApiError(503, "sms_unavailable")
    remember(db, user, subscriber_id)
    challenge.verified_at = challenge.consumed_at = now
    user.phone_verified_at = now
    db.commit()
    return user
