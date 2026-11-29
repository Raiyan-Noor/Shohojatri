"""Self-serve password reset by SMS code (COMPANION_SPEC §3.1).

Three steps, because the middle one costs money: request a code, verify it, then set the
password. Splitting verify from complete means a rejected password ("too short") cannot burn
the code and force a second charged SMS.

Only Banglalink numbers (019/014) can reach this flow — the AppLink app is registered for that
operator alone. Every other number is refused locally, before any API call, and keeps the
admin-issued temporary password route.

Two properties worth preserving if you change this file:

* **The endpoint never reveals who has an account.** A number with no user still gets a stored
  challenge, a token and an identical response; it simply has no referenceNo and no SMS was
  sent. A later verify on it fails exactly as a wrong code does.
* **The per-number cap counts those decoys too.** Otherwise watching which numbers hit the cap
  would reveal which ones are registered.
"""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.applink import client as applink
from app.applink import phone as applink_phone
from app.applink import status as applink_status
from app.core import rate_limit
from app.core.accounts import check_new_password
from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.security import hash_password, normalize_phone
from app.core.sessions import revoke_all_sessions
from app.models import OtpChallenge, OtpPurpose, User
from app.models.base import utcnow

# AppLink's codes live five minutes.
OTP_LIFETIME = timedelta(minutes=5)
# How long the verified handoff lasts, so a slow typist on the password screen isn't sent back
# to the start to pay for another code.
RESET_TOKEN_LIFETIME = timedelta(minutes=10)
# A repeat request inside this window returns the same challenge and sends nothing, so a retry
# loop or a double-tapped button costs neither quota nor the subscriber's money. After it, a
# genuine "I never got the code" resend is allowed and counts against the daily cap.
RESEND_COOLDOWN = timedelta(seconds=60)

# Marks a challenge whose code was generated here instead of by AppLink (settings.otp_demo_mode).
# Stored in `reference_no` because a demo challenge has no AppLink reference to keep, and the
# prefix makes it impossible for a real referenceNo to be mistaken for one.
DEMO_PREFIX = "demo:"


def _demo_code(reference_no: str | None) -> str | None:
    """The locally generated code, or None for a real or decoy challenge."""
    if reference_no is None or not reference_no.startswith(DEMO_PREFIX):
        return None
    return reference_no[len(DEMO_PREFIX) :]


@dataclass(frozen=True)
class Challenge:
    token: str
    expires_at: datetime
    # Set only in demo mode, where the screen shows the code instead of an SMS carrying it.
    demo_code: str | None = None


@dataclass(frozen=True)
class VerifiedChallenge:
    reset_token: str
    expires_at: datetime


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _ip_limit() -> rate_limit.Limit:
    return rate_limit.Limit(
        "otp_request_ip", get_settings().otp_requests_per_ip, timedelta(hours=1)
    )


def _phone_limit() -> rate_limit.Limit:
    return rate_limit.Limit(
        "otp_request_phone",
        get_settings().otp_daily_cap_per_phone,
        timedelta(hours=24),
        code="otp_daily_limit",
    )


def _verify_ip_limit() -> rate_limit.Limit:
    settings = get_settings()
    # A legitimate user gets at most `otp_verify_attempts` guesses per code and at most
    # `otp_requests_per_ip` codes an hour, so their product is the honest ceiling.
    return rate_limit.Limit(
        "otp_verify_ip",
        settings.otp_requests_per_ip * settings.otp_verify_attempts,
        timedelta(hours=1),
    )


def _live_challenge(db: Session, phone_hash: str) -> OtpChallenge | None:
    """The newest usable challenge for this number, if any."""
    return db.scalar(
        select(OtpChallenge)
        .where(
            OtpChallenge.phone_hash == phone_hash,
            OtpChallenge.purpose == OtpPurpose.password_reset,
            OtpChallenge.verified_at.is_(None),
            OtpChallenge.consumed_at.is_(None),
            OtpChallenge.expires_at > utcnow(),
        )
        .order_by(OtpChallenge.created_at.desc())
        .limit(1)
    )


def _send_code(phone: str) -> str:
    """Asks AppLink for a code and returns its referenceNo, translating failures to ApiError."""
    try:
        return applink.request_otp(applink_phone.to_subscriber_id(phone)).reference_no
    except applink.AppLinkStatusError as exc:
        raise applink_status.api_error(exc.status_code) from exc
    except (applink.AppLinkNotConfiguredError, applink.AppLinkError) as exc:
        raise ApiError(503, "sms_unavailable") from exc


def request_reset(db: Session, client_ip: str, raw_phone: str) -> Challenge:
    """Starts a reset. Commits.

    Raises 422 `invalid_phone`, 400 `otp_operator_unsupported`, 429 `otp_daily_limit` or
    503 `sms_unavailable`.
    """
    rate_limit.hit(db, _ip_limit(), client_ip)

    phone = normalize_phone(raw_phone)
    if phone is None:
        raise ApiError(422, "invalid_phone", detail={"field": "phone"})
    if not applink_phone.is_banglalink(phone):
        # Refused here rather than by AppLink's E1301, so it costs nothing and the message can
        # name the operators that do work.
        raise ApiError(400, "otp_operator_unsupported", detail={"field": "phone"})
    demo = get_settings().otp_demo_mode
    if not demo and not applink.is_configured():
        raise ApiError(503, "sms_unavailable")

    phone_hash = _digest(phone)
    now = utcnow()
    live = _live_challenge(db, phone_hash)
    if live is not None and now - live.created_at < RESEND_COOLDOWN:
        return Challenge(live.token, live.expires_at, _demo_code(live.reference_no))

    # Counted before the call, so a provider failure can't be used to bypass the cap.
    phone_limit = _phone_limit()
    rate_limit.check(db, phone_limit, phone)
    rate_limit.record(db, phone_limit, phone)

    user = db.scalar(select(User).where(User.phone == phone))
    # A deactivated account behaves exactly like an unknown number: no SMS, decoy challenge.
    if user is not None and not user.is_active:
        user = None

    if user is None:
        reference_no = None
    elif demo:
        # Six digits, the length AppLink's own codes use in their examples.
        reference_no = f"{DEMO_PREFIX}{secrets.randbelow(1000000):06d}"
    else:
        reference_no = _send_code(phone)
    if live is not None:
        # One code at a time: the superseded one stops working immediately.
        live.expires_at = now

    challenge = OtpChallenge(
        token=secrets.token_urlsafe(16),
        purpose=OtpPurpose.password_reset,
        user_id=user.id if user is not None else None,
        phone_hash=phone_hash,
        reference_no=reference_no,
        expires_at=now + OTP_LIFETIME,
    )
    db.add(challenge)
    db.commit()
    return Challenge(challenge.token, challenge.expires_at, _demo_code(reference_no))


def _usable_challenge(db: Session, token: str) -> OtpChallenge:
    challenge = db.scalar(
        select(OtpChallenge).where(
            OtpChallenge.token == token, OtpChallenge.purpose == OtpPurpose.password_reset
        )
    )
    # An unknown, spent or stale token all mean the same thing on screen: start again.
    if challenge is None or challenge.consumed_at is not None or challenge.expires_at <= utcnow():
        raise ApiError(410, "otp_expired")
    return challenge


def verify_code(db: Session, client_ip: str, token: str, otp: str) -> VerifiedChallenge:
    """Checks one code and hands back a single-use token for the password step. Commits.

    Raises 410 `otp_expired`, 400 `otp_invalid`, 429 `otp_too_many_attempts` or
    503 `sms_unavailable`.
    """
    rate_limit.hit(db, _verify_ip_limit(), client_ip)

    challenge = _usable_challenge(db, token)
    if challenge.verified_at is not None:
        raise ApiError(410, "otp_expired")
    if challenge.attempts >= get_settings().otp_verify_attempts:
        raise ApiError(429, "otp_too_many_attempts")

    # Counted first, and committed on every exit below, so a wrong guess is never free.
    challenge.attempts += 1
    now = utcnow()

    if challenge.reference_no is None:
        # A decoy: there is no code to be right. Indistinguishable from a wrong one.
        db.commit()
        raise ApiError(400, "otp_invalid")

    expected = _demo_code(challenge.reference_no)
    if expected is not None:
        if not secrets.compare_digest(expected, otp):
            db.commit()
            raise ApiError(400, "otp_invalid")
    else:
        try:
            applink.verify_otp(challenge.reference_no, otp)
        except applink.AppLinkStatusError as exc:
            db.commit()
            raise applink_status.api_error(exc.status_code) from exc
        except (applink.AppLinkNotConfiguredError, applink.AppLinkError) as exc:
            db.commit()
            raise ApiError(503, "sms_unavailable") from exc

    reset_token = secrets.token_urlsafe(24)
    challenge.verified_at = now
    challenge.reset_token_hash = _digest(reset_token)
    challenge.reset_expires_at = now + RESET_TOKEN_LIFETIME
    user = db.get(User, challenge.user_id) if challenge.user_id is not None else None
    if user is not None:
        user.phone_verified_at = now
    db.commit()
    return VerifiedChallenge(reset_token, challenge.reset_expires_at)


def complete_reset(db: Session, token: str, reset_token: str, new_password: str) -> User:
    """Sets the new password and signs the user in everywhere else out. Commits.

    Raises 410 `otp_expired`, 422 `weak_password` or 403 `account_inactive`.
    """
    challenge = _usable_challenge(db, token)
    if (
        challenge.verified_at is None
        or challenge.reset_token_hash is None
        or challenge.reset_expires_at is None
        or challenge.reset_expires_at <= utcnow()
    ):
        raise ApiError(410, "otp_expired")
    if not secrets.compare_digest(challenge.reset_token_hash, _digest(reset_token)):
        raise ApiError(410, "otp_expired")

    # Before anything is consumed, so a rejected password leaves the code usable and the user
    # can simply try a better one.
    check_new_password(new_password, "new_password")

    user = db.get(User, challenge.user_id) if challenge.user_id is not None else None
    if user is None or not user.is_active:
        raise ApiError(403, "account_inactive")

    user.password_hash = hash_password(new_password)
    # A reset is also how someone escapes a temporary password they were given.
    user.must_change_password = False
    challenge.consumed_at = utcnow()
    # Whoever else was signed in, including anyone who knew the old password, is signed out.
    revoke_all_sessions(db, user.id)
    db.commit()
    return user
