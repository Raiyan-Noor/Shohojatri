"""Self-serve password reset by SMS code (COMPANION_SPEC §3.1).

Three steps, because the middle one costs money: request a code, verify it, then set the
password. Splitting verify from complete means a rejected password ("too short") cannot burn
the code and force a second charged SMS.

Only Banglalink numbers (019/014) can reach this flow — the AppLink app is registered for that
operator alone. Every other number is refused locally, before any API call, and keeps the
admin-issued temporary password route.

Two kinds of code, because ShohoBD is a masked-number AppLink application (`subscribers.py`):

* **A user we can reach** (their AppLink id is stored) gets *our* code, texted to that id with
  `/sms/send` and checked here. AppLink's own OTP would refuse them: it is a subscription OTP,
  and an already-subscribed number gets E1351.
* **A user we cannot reach yet** gets *AppLink's* code, sent to their plain number. Verifying it
  subscribes them to ShohoBD and answers with their id, which is kept, so the next reset (and
  any campaign SMS or ৳10 charge) can reach them.

Two properties worth preserving if you change this file:

* **The endpoint never reveals who has an account.** A number with no user still gets a stored
  challenge, a token and an identical response; it simply has no code and no SMS was sent. A
  later verify on it fails exactly as a wrong code does.
* **The per-number cap counts those decoys too.** Otherwise watching which numbers hit the cap
  would reveal which ones are registered.
"""

import hashlib
import hmac
import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.applink import client as applink
from app.applink import phone as applink_phone
from app.applink import status as applink_status
from app.core import rate_limit, subscribers
from app.core.accounts import check_new_password
from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.otp_limits import (
    OTP_LIFETIME,
    RESEND_COOLDOWN,
    digest,
    ip_limit,
    phone_limit,
    verify_ip_limit,
)
from app.core.security import hash_password, normalize_phone
from app.core.sessions import revoke_all_sessions
from app.models import Locale, OtpChallenge, OtpPurpose, User
from app.models.base import utcnow

logger = logging.getLogger(__name__)

CODE_DIGITS = 6
# How long the verified handoff lasts, so a slow typist on the password screen isn't sent back
# to the start to pay for another code.
RESET_TOKEN_LIFETIME = timedelta(minutes=10)

# Marks a demo-mode challenge (settings.otp_demo_mode), whose code is shown on screen instead of
# sent. Kept in `reference_no` so a repeat request can show the same code again; the prefix
# makes it impossible for a real requestId to be mistaken for one.
DEMO_PREFIX = "demo:"

# One SMS each: the Bangla one is UCS-2, so it must stay within 70 characters
# (tests/test_otp_reset.py checks both). The code is in Latin digits even in Bangla, because
# that is what phones recognise to offer "copy code" or autofill it.
_SMS = {
    Locale.bn: "সহযাত্রী পাসওয়ার্ড কোড {code}। ৫ মিনিট কাজ করবে। কাউকে বলবেন না।",
    Locale.en: "Shohojatri password reset code: {code}. It expires in 5 minutes. "
    "Do not share it with anyone.",
}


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


def _code_hash(token: str, code: str) -> str:
    """Keyed, and bound to the challenge, so a leaked table row alone does not give the code."""
    key = get_settings().jwt_secret.encode()
    return hmac.new(key, f"{token}:{code}".encode(), hashlib.sha256).hexdigest()


def _new_code() -> str:
    return f"{secrets.randbelow(10**CODE_DIGITS):0{CODE_DIGITS}d}"


def sms_text(code: str, locale: Locale) -> str:
    return _SMS[locale].format(code=code)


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


def _text_code(db: Session, user: User, address: str, code: str) -> str | None:
    """Texts our code to the user's AppLink id; returns the requestId.

    None when AppLink says the id is no longer a subscriber (E1951): it is forgotten, and the
    caller falls back to AppLink's own code, which subscribes the number again.
    """
    try:
        return applink.send_sms(address, sms_text(code, user.preferred_locale)).request_id
    except applink.AppLinkStatusError as exc:
        if exc.status_code == "E1951":
            subscribers.lost(db, user, exc)
            return None
        raise applink_status.api_error(exc.status_code) from exc
    except (applink.AppLinkNotConfiguredError, applink.AppLinkError) as exc:
        raise ApiError(503, "sms_unavailable") from exc


def request_reset(db: Session, client_ip: str, raw_phone: str) -> Challenge:
    """Starts a reset. Commits.

    Raises 422 `invalid_phone`, 400 `otp_operator_unsupported`, 429 `otp_daily_limit`,
    409 `sms_already_subscribed` or 503 `sms_unavailable`.
    """
    rate_limit.hit(db, ip_limit(), client_ip)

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

    phone_hash = digest(phone)
    now = utcnow()
    live = _live_challenge(db, phone_hash)
    if live is not None and now - live.created_at < RESEND_COOLDOWN:
        return Challenge(live.token, live.expires_at, _demo_code(live.reference_no))

    # Counted before the call, so a provider failure can't be used to bypass the cap.
    limit = phone_limit()
    rate_limit.check(db, limit, phone)
    rate_limit.record(db, limit, phone)

    user = db.scalar(select(User).where(User.phone == phone))
    # A deactivated account behaves exactly like an unknown number: no SMS, decoy challenge.
    if user is not None and not user.is_active:
        user = None

    token = secrets.token_urlsafe(16)
    code_hash = reference_no = None
    if user is not None:
        code = _new_code()
        address = subscribers.address(user)
        if demo:
            code_hash, reference_no = _code_hash(token, code), f"{DEMO_PREFIX}{code}"
        elif address is not None:
            reference_no = _text_code(db, user, address, code)
            if reference_no is not None:
                code_hash = _code_hash(token, code)
        if reference_no is None and not demo:
            # Not reachable by our SMS: AppLink's code, which subscribes the number and tells
            # us its id at verify.
            reference_no = subscribers.request_code(phone)
    if live is not None:
        # One code at a time: the superseded one stops working immediately.
        live.expires_at = now

    challenge = OtpChallenge(
        token=token,
        purpose=OtpPurpose.password_reset,
        user_id=user.id if user is not None else None,
        phone_hash=phone_hash,
        reference_no=reference_no,
        code_hash=code_hash,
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
    rate_limit.hit(db, verify_ip_limit(), client_ip)

    challenge = _usable_challenge(db, token)
    if challenge.verified_at is not None:
        raise ApiError(410, "otp_expired")
    if challenge.attempts >= get_settings().otp_verify_attempts:
        raise ApiError(429, "otp_too_many_attempts")

    # Counted first, and committed on every exit below, so a wrong guess is never free.
    challenge.attempts += 1
    now = utcnow()

    user = db.get(User, challenge.user_id) if challenge.user_id is not None else None
    learnt = ""
    if challenge.code_hash is not None:
        if not hmac.compare_digest(challenge.code_hash, _code_hash(challenge.token, otp)):
            db.commit()
            raise ApiError(400, "otp_invalid")
    elif user is not None and challenge.reference_no is not None:
        # AppLink's code: the attempt is committed before the call, so a failure still counts.
        db.commit()
        learnt = subscribers.check_code(challenge.reference_no, otp)
        if not learnt:
            logger.warning("AppLink verified a reset code without a subscriberId")
    else:
        # A decoy has no code to be right, which makes it indistinguishable from a wrong one.
        db.commit()
        raise ApiError(400, "otp_invalid")

    reset_token = secrets.token_urlsafe(24)
    challenge.verified_at = now
    challenge.reset_token_hash = digest(reset_token)
    challenge.reset_expires_at = now + RESET_TOKEN_LIFETIME
    if user is not None:
        user.phone_verified_at = now
        if learnt:
            subscribers.remember(db, user, learnt)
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
    if not secrets.compare_digest(challenge.reset_token_hash, digest(reset_token)):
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
