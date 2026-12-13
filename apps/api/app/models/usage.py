"""Counters for abuse protection on the public demo (app/core/rate_limit.py, app/ai/llm.py).

Kept in the database rather than in memory so limits hold across the API's worker processes.
"""

from datetime import date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, Date, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UtcDateTime, utcnow


class RateLimitHit(Base):
    """One counted attempt. `key` is a SHA-256 of the IP or login identifier, never the raw
    value, so this table holds no personal data."""

    __tablename__ = "rate_limit_hits"
    __table_args__ = (Index("ix_rate_limit_hits_bucket_key_at", "bucket", "key", "at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    bucket: Mapped[str] = mapped_column(String(32))
    key: Mapped[str] = mapped_column(String(64))
    at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class LlmUsage(Base):
    """LLM calls one user made on one Bangladesh calendar day."""

    __tablename__ = "llm_usage"
    __table_args__ = (UniqueConstraint("user_id", "day"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    day: Mapped[date] = mapped_column(Date)
    calls: Mapped[int] = mapped_column(default=0)


class OtpPurpose(StrEnum):
    password_reset = "password_reset"
    # Connecting a signed-in user's number to AppLink (core/subscribers.py).
    sms_subscription = "sms_subscription"


class OtpChallenge(Base):
    """One password-reset attempt by SMS code (COMPANION_SPEC §3.1).

    The phone number is never stored: a SHA-256 is enough for the per-number limit and for
    finding the user, so this table keeps the same "no personal data" property as
    `rate_limit_hits`. Nor is the code: only its keyed hash, `code_hash`.

    `user_id` is NULL for a **decoy**: a request for a number with no account still gets a row
    and a token, and the response is identical, so the endpoint never reveals who is
    registered. A decoy has no code and no SMS was sent for it.
    """

    __tablename__ = "otp_challenges"
    __table_args__ = (Index("ix_otp_challenges_phone_hash_created_at", "phone_hash", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # What the client is given, instead of the row id: `verify` takes (token, code), and a short
    # numeric code must not be guessable against an enumerable handle.
    token: Mapped[str] = mapped_column(String(32), unique=True)
    purpose: Mapped[OtpPurpose] = mapped_column(SAEnum(OtpPurpose, native_enum=False, length=20))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    phone_hash: Mapped[str] = mapped_column(String(64))
    # AppLink's OTP referenceNo when the code is AppLink's; the SMS's requestId when it is ours
    # (`code_hash` set); `demo:<code>` in demo mode, where the screen shows the code instead.
    reference_no: Mapped[str | None] = mapped_column(String(64))
    # HMAC of (token, code) under the server's secret. NULL for a decoy, which no code opens.
    code_hash: Mapped[str | None] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(default=0)
    # Codes live 5 minutes.
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime)
    verified_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    # The one-time secret handed out after a correct code, so a failed password rule can't burn
    # the code (and a second charged SMS) just to try again.
    reset_token_hash: Mapped[str | None] = mapped_column(String(64))
    reset_expires_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    consumed_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class AppLinkEventKind(StrEnum):
    sms_inbound = "sms_inbound"
    subscription_notification = "subscription_notification"
    delivery_report = "delivery_report"
    charging_notification = "charging_notification"


class AppLinkEvent(Base):
    """A callback AppLink made to us (app/routers/sms.py, app/routers/payments.py).

    Recorded rather than trusted: these endpoints are unauthenticated and AppLink signs
    nothing, so a payload may only ever add a row here, update a delivery state, or withdraw
    SMS consent. The stored payload has the subscriber's number redacted (CLAUDE.md §11).
    """

    __tablename__ = "applink_events"
    __table_args__ = (Index("ix_applink_events_kind_received_at", "kind", "received_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[AppLinkEventKind] = mapped_column(
        SAEnum(AppLinkEventKind, native_enum=False, length=30)
    )
    status_code: Mapped[str | None] = mapped_column(String(16))
    subscriber_hash: Mapped[str | None] = mapped_column(String(64))
    # So AppLink's real egress addresses can be learned and allowlisted later; they publish none.
    forwarded_ip_hash: Mapped[str | None] = mapped_column(String(64))
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    received_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
