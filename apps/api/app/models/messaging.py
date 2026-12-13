"""Campaign messages: one admin-written notice, delivered in-app and (optionally) by SMS.

COMPANION_SPEC §17. The in-app channel reaches everyone targeted; SMS reaches only the subset
who opted in *and* are on Banglalink, which the app is registered for. Keeping both on one
record means the ~80% of users on other operators still get the message.
"""

from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UtcDateTime, utcnow


class CampaignKind(StrEnum):
    """Which consent a campaign needs. The two are independent, and both default to off."""

    informative = "informative"
    promotional = "promotional"


class CampaignAudience(StrEnum):
    everyone = "everyone"
    district = "district"


class CampaignStatus(StrEnum):
    draft = "draft"
    sending = "sending"
    sent = "sent"
    cancelled = "cancelled"


class Campaign(Base):
    __tablename__ = "campaigns"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[CampaignKind] = mapped_column(SAEnum(CampaignKind, native_enum=False, length=20))
    # Shown to the reader, so a vetted public-health notice is never mistaken for our own.
    source_name: Mapped[str] = mapped_column(String(120))

    # Both languages, per CLAUDE.md §6, for anything stored that users read.
    title_bn: Mapped[str] = mapped_column(String(200))
    title_en: Mapped[str] = mapped_column(String(200))
    body_bn: Mapped[str] = mapped_column(Text)
    body_en: Mapped[str] = mapped_column(Text)
    # Separate from the in-app body: a Bangla SMS segment holds 70 characters, not 160, so the
    # same words rarely work in both places (app/applink/text.py).
    sms_text_bn: Mapped[str] = mapped_column(String(640), default="")
    sms_text_en: Mapped[str] = mapped_column(String(640), default="")

    audience: Mapped[CampaignAudience] = mapped_column(
        SAEnum(CampaignAudience, native_enum=False, length=20)
    )
    # Set only when audience is `district`; matched against users.district exactly.
    district: Mapped[str | None] = mapped_column(String(40))
    # Which roles to notify, e.g. ["parent"]. A teacher needs no notice meant for parents.
    roles: Mapped[list[str]] = mapped_column(JSON)
    send_sms: Mapped[bool] = mapped_column(Boolean, default=False)

    status: Mapped[CampaignStatus] = mapped_column(
        SAEnum(CampaignStatus, native_enum=False, length=20), default=CampaignStatus.draft
    )
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UtcDateTime)


class SmsState(StrEnum):
    """Why a recipient did or didn't get an SMS.

    The skip reasons are kept rather than discarded so the admin sees the real reach
    ("1,240 in-app, 62 by SMS") instead of a number that flatters the channel.
    """

    skipped_no_phone = "skipped_no_phone"
    skipped_not_banglalink = "skipped_not_banglalink"
    skipped_not_connected = "skipped_not_connected"  # no AppLink id yet (core/subscribers.py)
    skipped_no_consent = "skipped_no_consent"
    skipped_stopped = "skipped_stopped"
    skipped_not_requested = "skipped_not_requested"  # the campaign is in-app only
    queued = "queued"
    sent = "sent"
    failed = "failed"
    delivered = "delivered"
    undelivered = "undelivered"
    cancelled = "cancelled"


class CampaignRecipient(Base):
    """One row per targeted user: the send cursor, and the delivery record.

    The unique (campaign_id, user_id) is the whole idempotency guarantee. Sending only ever
    moves a row out of `queued`, so a repeated send creates no duplicates and re-sends nothing
    — which matters because every SMS costs money and a resumed batch is normal here.
    """

    __tablename__ = "campaign_recipients"
    __table_args__ = (
        UniqueConstraint("campaign_id", "user_id"),
        Index("ix_campaign_recipients_campaign_id_sms_state", "campaign_id", "sms_state"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    notified_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    sms_state: Mapped[SmsState] = mapped_column(SAEnum(SmsState, native_enum=False, length=30))
    sms_reference_no: Mapped[str | None] = mapped_column(String(64), index=True)
    sms_status_code: Mapped[str | None] = mapped_column(String(16))
    sms_sent_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    sms_report_at: Mapped[datetime | None] = mapped_column(UtcDateTime)


class SmsChannel(StrEnum):
    informative = "informative"
    promotional = "promotional"
    # A STOP text withdraws both at once.
    both = "both"


class ConsentAction(StrEnum):
    opt_in = "opt_in"
    opt_out = "opt_out"


class ConsentSource(StrEnum):
    settings = "settings"
    signup = "signup"
    sms_stop = "sms_stop"
    admin = "admin"


class SmsConsentEvent(Base):
    """Append-only record of every SMS consent change.

    The user's current state lives on `users`; this says when it changed and how, because
    "did this person agree to be messaged, and when" is a question we may have to answer.
    """

    __tablename__ = "sms_consent_events"
    __table_args__ = (Index("ix_sms_consent_events_user_id_at", "user_id", "at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    channel: Mapped[SmsChannel] = mapped_column(SAEnum(SmsChannel, native_enum=False, length=20))
    action: Mapped[ConsentAction] = mapped_column(
        SAEnum(ConsentAction, native_enum=False, length=10)
    )
    source: Mapped[ConsentSource] = mapped_column(
        SAEnum(ConsentSource, native_enum=False, length=10)
    )
    # Free-form context, e.g. the keyword a STOP text used. No phone numbers.
    detail_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
