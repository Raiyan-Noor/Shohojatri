"""Remote counselling sessions (COUNSELLING_SPEC §10).

A parent books a short call with a doctor on the counselling panel. The app keeps who booked
whom and when, the ৳10 scheduling charge's credit, and who joined the call and when — never
anything said or shown in it.
"""

from datetime import datetime, time
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Time,
    text,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UtcDateTime, utcnow


class BookingState(StrEnum):
    # The slot is kept while the ৳10 charge completes (§4.4).
    held = "held"
    confirmed = "confirmed"
    completed = "completed"
    cancelled_by_parent = "cancelled_by_parent"
    cancelled_by_counsellor = "cancelled_by_counsellor"
    no_show_parent = "no_show_parent"
    no_show_counsellor = "no_show_counsellor"
    # Both joined, but for less than five minutes together.
    interrupted = "interrupted"
    # The hold lapsed before the charge settled, or the parent abandoned the payment.
    expired = "expired"


# A slot is taken while a booking on it is in one of these (§3.3).
ACTIVE_STATES = (BookingState.held, BookingState.confirmed)


class BookingPayment(StrEnum):
    credit = "credit"  # an available credit was used: no charge, no OTP
    charge = "charge"  # the ৳10 CaaS charge
    waived = "waived"  # §4.3


class WaivedReason(StrEnum):
    free_session = "free_session"  # the counsellor's fee is ৳0
    caas_off = "caas_off"  # APPLINK_CAAS_ENABLED is off (every demo and local deploy)
    operator = "operator"  # the parent's number is not Banglalink
    no_phone = "no_phone"  # no number on the account


class CreditState(StrEnum):
    held = "held"  # tied to a booking that hasn't ended
    applied = "applied"  # the session happened: the parent pays the doctor ৳10 less
    available = "available"  # the next booking uses it instead of charging again
    forfeited = "forfeited"  # late cancellation or not joining (§5)


class CallSide(StrEnum):
    parent = "parent"
    counsellor = "counsellor"


class CallEventKind(StrEnum):
    joined = "joined"
    left = "left"


class CounsellorProfile(Base):
    """What a parent sees before booking, and how the counsellor's slots are cut (§2)."""

    __tablename__ = "counsellor_profiles"

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    # Whole taka. Snapshotted on each booking, so a change never alters a booked session.
    fee_bdt: Mapped[int] = mapped_column(Integer, default=0)
    session_minutes: Mapped[int] = mapped_column(Integer, default=20)
    # Locale values: ["bn"], ["en"] or both.
    languages: Mapped[list[str]] = mapped_column(JSON, default=lambda: ["bn"])
    # The counsellor's own pause switch: off hides them from parents without leaving the panel.
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, onupdate=utcnow)


class CounsellorAvailability(Base):
    """One weekly block in Bangladesh time, cut into slots of the session length."""

    __tablename__ = "counsellor_availability"

    id: Mapped[int] = mapped_column(primary_key=True)
    counsellor_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # Monday 0 … Sunday 6, as Python's date.weekday().
    weekday: Mapped[int] = mapped_column(Integer)
    start_local: Mapped[time] = mapped_column(Time)
    end_local: Mapped[time] = mapped_column(Time)


class CounsellorTimeOff(Base):
    __tablename__ = "counsellor_time_off"

    id: Mapped[int] = mapped_column(primary_key=True)
    counsellor_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    starts_at: Mapped[datetime] = mapped_column(UtcDateTime)
    ends_at: Mapped[datetime] = mapped_column(UtcDateTime)


class CounsellingBooking(Base):
    __tablename__ = "counselling_bookings"
    __table_args__ = (
        # One active booking per counsellor per start time, enforced by the database rather
        # than a read-then-write check: two parents racing for a slot get one winner.
        Index(
            "uq_counselling_bookings_active_slot",
            "counsellor_id",
            "starts_at",
            unique=True,
            sqlite_where=text("state IN ('held', 'confirmed')"),
            postgresql_where=text("state IN ('held', 'confirmed')"),
        ),
        Index("ix_counselling_bookings_parent_starts", "parent_id", "starts_at"),
        Index("ix_counselling_bookings_state_starts", "state", "starts_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    parent_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    child_id: Mapped[int] = mapped_column(ForeignKey("children.id", ondelete="CASCADE"))
    counsellor_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    starts_at: Mapped[datetime] = mapped_column(UtcDateTime)
    ends_at: Mapped[datetime] = mapped_column(UtcDateTime)
    state: Mapped[BookingState] = mapped_column(
        SAEnum(BookingState, native_enum=False, length=24), default=BookingState.held
    )
    # In the parent's words, shown only to this counsellor and the parent.
    reason_text: Mapped[str | None] = mapped_column(Text)
    share_brief: Mapped[bool] = mapped_column(Boolean, default=False)
    # The session brief (§6), snapshotted at confirmation when the parent ticked "share".
    brief_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    # The counsellor's fee when booked, whole taka.
    fee_snapshot: Mapped[int] = mapped_column(Integer)
    payment: Mapped[BookingPayment] = mapped_column(
        SAEnum(BookingPayment, native_enum=False, length=16)
    )
    waived_reason: Mapped[WaivedReason | None] = mapped_column(
        SAEnum(WaivedReason, native_enum=False, length=16)
    )
    charge_id: Mapped[int | None] = mapped_column(
        ForeignKey("caas_charges.id", ondelete="RESTRICT"), unique=True
    )
    # Random per booking; carries no child or user id (§7.2).
    room_name: Mapped[str] = mapped_column(String(40), unique=True)
    hold_expires_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    # The parent saw the consent screen (§8) and the price before any OTP.
    consent_at: Mapped[datetime] = mapped_column(UtcDateTime)
    confirmed_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    cancelled_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    # When the booking reached its final state (expired, cancelled or the call's outcome).
    outcome_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    # In-app reminders sent to the parent (§3.2), so the job sends each once.
    reminded_60_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    reminded_15_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    # "Report a problem" (§7.4): [{"by": "parent"|"counsellor", "text": ..., "at": iso}].
    problems_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, onupdate=utcnow)


class BookingCredit(Base):
    """The ৳10 a charged booking charge became (§5). The credit, not the charge, follows the
    booking, which is what makes "adjusted against the doctor's fee" workable without a refund
    API."""

    __tablename__ = "booking_credits"

    id: Mapped[int] = mapped_column(primary_key=True)
    parent_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    # A charge produces at most one credit.
    charge_id: Mapped[int | None] = mapped_column(
        ForeignKey("caas_charges.id", ondelete="RESTRICT"), unique=True
    )
    state: Mapped[CreditState] = mapped_column(SAEnum(CreditState, native_enum=False, length=16))
    # The booking it is (or last was) tied to. Moves to the next booking that uses it.
    booking_id: Mapped[int | None] = mapped_column(
        ForeignKey("counselling_bookings.id", ondelete="SET NULL"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, onupdate=utcnow)


class CallEvent(Base):
    """Who joined or left a call, from LiveKit's signed webhooks (§7.4). Nothing else about a
    call is stored."""

    __tablename__ = "call_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    booking_id: Mapped[int] = mapped_column(
        ForeignKey("counselling_bookings.id", ondelete="CASCADE"), index=True
    )
    # LiveKit's event id: a webhook delivered twice is recorded once.
    event_id: Mapped[str] = mapped_column(String(64), unique=True)
    kind: Mapped[CallEventKind] = mapped_column(SAEnum(CallEventKind, native_enum=False, length=8))
    participant: Mapped[CallSide] = mapped_column(SAEnum(CallSide, native_enum=False, length=12))
    at: Mapped[datetime] = mapped_column(UtcDateTime)


class CounsellingNote(Base):
    """The counsellor's own words after a session (§9). No AI writes or edits it, and it is not
    in the child's record until the parent adds it to the timeline."""

    __tablename__ = "counselling_notes"

    booking_id: Mapped[int] = mapped_column(
        ForeignKey("counselling_bookings.id", ondelete="CASCADE"), primary_key=True
    )
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    text: Mapped[str] = mapped_column(Text)
    # Snapshotted like a signed review, so the note names the right doctor forever.
    author_name: Mapped[str] = mapped_column(String(120))
    author_registration_no: Mapped[str | None] = mapped_column(String(60))
    author_specialty: Mapped[str | None] = mapped_column(String(120))
    author_organisation: Mapped[str | None] = mapped_column(String(200))
    timeline_log_id: Mapped[int | None] = mapped_column(ForeignKey("logs.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, onupdate=utcnow)
