"""Joining a counselling call and deciding what happened (COUNSELLING_SPEC §7.2, §7.4).

Nothing about a call is stored except who joined and when, from LiveKit's signed webhooks. After
the join window closes, the §7.4 table turns those times into the booking's outcome, and the
outcome moves the ৳10 credit (§5). `decide` is pure and unit-tested row by row.
"""

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.calls import client as calls
from app.core.counselling import BookingView, end_booking, expire_lapsed_holds
from app.core.errors import ApiError
from app.core.notifications import notify
from app.models import (
    BookingCredit,
    BookingState,
    CallEvent,
    CallEventKind,
    CallSide,
    Child,
    CounsellingBooking,
    CreditState,
    NotificationKind,
    User,
)
from app.models.base import utcnow

logger = logging.getLogger(__name__)

JOIN_OPENS_BEFORE = timedelta(minutes=10)
JOIN_CLOSES_AFTER = timedelta(minutes=15)
# Less time than this together is a call that failed, not a session (§7.4).
MIN_OVERLAP = timedelta(minutes=5)
# Either side may report a problem, and the counsellor correct the outcome, for this long.
CORRECTION_WINDOW = timedelta(hours=24)
REMINDERS = (60, 15)  # minutes before the start (§3.2 step 7)

# The counsellor's two corrections (§7.4): the call did happen; it was technical trouble.
CORRECTIONS = frozenset(
    {
        (BookingState.interrupted, BookingState.completed),
        (BookingState.no_show_parent, BookingState.interrupted),
    }
)

_WEBHOOK_KINDS = {
    "participant_joined": CallEventKind.joined,
    "participant_left": CallEventKind.left,
    # Newer servers send this when a participant drops without leaving cleanly.
    "participant_connection_aborted": CallEventKind.left,
}


def join_window(booking: CounsellingBooking) -> tuple[datetime, datetime]:
    return booking.starts_at - JOIN_OPENS_BEFORE, booking.ends_at + JOIN_CLOSES_AFTER


def join(db: Session, view: BookingView, now: datetime) -> calls.JoinGrant:
    """A token for this side of this booking's room, valid until the window closes."""
    booking = view.booking
    opens, closes = join_window(booking)
    if booking.state is not BookingState.confirmed or not opens <= now < closes:
        raise ApiError(
            409,
            "call_not_open",
            detail={"opens_at": opens.isoformat(), "closes_at": closes.isoformat()},
        )
    if view.side is CallSide.counsellor:
        name = view.user.name
    else:
        child = db.get(Child, booking.child_id)
        name = f"Parent of {child.name}" if child else "Parent"
    return calls.join_token(booking.room_name, view.side, name, not_before=opens, expires_at=closes)


# --- webhooks ---------------------------------------------------------------------------------


def _event_time(raw: Any, fallback: datetime) -> datetime:
    try:
        return datetime.fromtimestamp(int(raw), UTC)
    except (TypeError, ValueError, OverflowError):
        return fallback


def record_webhook(db: Session, event: dict[str, Any]) -> bool:
    """Stores a join or leave. Idempotent on LiveKit's event id. Commits; returns whether a
    new row was written. Anything not about one of our two participants is ignored."""
    kind = _WEBHOOK_KINDS.get(str(event.get("event")))
    room = (event.get("room") or {}).get("name")
    identity = (event.get("participant") or {}).get("identity")
    event_id = event.get("id")
    if kind is None or not room or not isinstance(event_id, str) or not event_id:
        return False
    if identity not in {side.value for side in CallSide}:
        return False
    booking = db.scalar(select(CounsellingBooking).where(CounsellingBooking.room_name == room))
    if booking is None:
        return False
    if db.scalar(select(CallEvent.id).where(CallEvent.event_id == event_id[:64])):
        return False
    db.add(
        CallEvent(
            booking_id=booking.id,
            event_id=event_id[:64],
            kind=kind,
            participant=CallSide(identity),
            at=_event_time(event.get("createdAt"), utcnow()),
        )
    )
    try:
        db.commit()
    except IntegrityError:
        # The same event delivered twice at once: the other request recorded it.
        db.rollback()
        return False
    return True


# --- the outcome table (§7.4), pure ----------------------------------------------------------


@dataclass(frozen=True)
class Presence:
    kind: CallEventKind
    side: CallSide
    at: datetime


def intervals(
    events: Iterable[Presence], side: CallSide, closes_at: datetime
) -> list[tuple[datetime, datetime]]:
    """When one side was in the room. A join with no leave lasts until the window closed."""
    spans: list[tuple[datetime, datetime]] = []
    opened: datetime | None = None
    for event in sorted((e for e in events if e.side is side), key=lambda e: e.at):
        if event.kind is CallEventKind.joined and opened is None:
            opened = event.at
        elif event.kind is CallEventKind.left and opened is not None:
            spans.append((opened, min(event.at, closes_at)))
            opened = None
    if opened is not None:
        spans.append((opened, closes_at))
    return spans


def together(a: list[tuple[datetime, datetime]], b: list[tuple[datetime, datetime]]) -> timedelta:
    total = timedelta()
    for a_start, a_end in a:
        for b_start, b_end in b:
            overlap = min(a_end, b_end) - max(a_start, b_start)
            if overlap > timedelta():
                total += overlap
    return total


def decide(events: Iterable[Presence], closes_at: datetime) -> BookingState:
    events = list(events)
    parent = intervals(events, CallSide.parent, closes_at)
    counsellor = intervals(events, CallSide.counsellor, closes_at)
    if not counsellor:
        # Parent only, or neither: the doctor didn't come, so the parent keeps the ৳10.
        return BookingState.no_show_counsellor
    if not parent:
        return BookingState.no_show_parent
    if together(parent, counsellor) >= MIN_OVERLAP:
        return BookingState.completed
    return BookingState.interrupted


def settle_due(db: Session, now: datetime) -> int:
    """Decides every confirmed booking whose join window has closed. Caller commits."""
    due = db.scalars(
        select(CounsellingBooking).where(
            CounsellingBooking.state == BookingState.confirmed,
            CounsellingBooking.ends_at <= now - JOIN_CLOSES_AFTER,
        )
    ).all()
    for booking in due:
        rows = db.scalars(select(CallEvent).where(CallEvent.booking_id == booking.id))
        presence = [Presence(r.kind, r.participant, r.at) for r in rows]
        outcome = decide(presence, join_window(booking)[1])
        end_booking(db, booking, outcome, now)
        logger.info("Counselling booking %s settled: %s", booking.id, outcome.value)
    return len(due)


def send_reminders(db: Session, now: datetime) -> int:
    """In-app reminders to the parent 1 hour and 15 minutes before (§3.2). Caller commits.

    A reminder the job was too late for is skipped rather than sent stale, so a job that missed
    the hour mark sends only the 15-minute one.
    """
    sent = 0
    upcoming = db.scalars(
        select(CounsellingBooking).where(
            CounsellingBooking.state == BookingState.confirmed,
            CounsellingBooking.starts_at > now,
            CounsellingBooking.starts_at <= now + timedelta(minutes=max(REMINDERS)),
        )
    ).all()
    for booking in upcoming:
        left = booking.starts_at - now
        due = [m for m in REMINDERS if left <= timedelta(minutes=m)]
        latest = min(due)
        marks = {60: "reminded_60_at", 15: "reminded_15_at"}
        if getattr(booking, marks[latest]) is not None:
            continue
        for minutes in due:
            setattr(booking, marks[minutes], now)
        counsellor = db.get(User, booking.counsellor_id)
        notify(
            db,
            booking.parent_id,
            NotificationKind.counselling_reminder,
            booking_id=booking.id,
            starts_at=booking.starts_at.isoformat(),
            minutes=latest,
            counsellor_name=counsellor.name if counsellor else "",
        )
        sent += 1
    return sent


def housekeeping(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Everything time-driven: lapsed holds, reminders, outcomes. Commits.

    Run by `python -m app.jobs.settle_sessions` every few minutes, and lazily whenever someone
    opens their bookings, so a deploy without cron still settles.
    """
    now = now or utcnow()
    counts = {
        "expired": expire_lapsed_holds(db, now),
        "reminded": send_reminders(db, now),
        "settled": settle_due(db, now),
    }
    db.commit()
    return counts


# --- after the call (§7.4) --------------------------------------------------------------------


def correctable_until(booking: CounsellingBooking) -> datetime | None:
    return booking.outcome_at + CORRECTION_WINDOW if booking.outcome_at else None


_OUTCOMES = frozenset(
    {
        BookingState.completed,
        BookingState.interrupted,
        BookingState.no_show_parent,
        BookingState.no_show_counsellor,
    }
)


def _within_window(booking: CounsellingBooking, now: datetime) -> bool:
    """A call happened (or should have) and its outcome is under a day old."""
    until = correctable_until(booking)
    return booking.state in _OUTCOMES and until is not None and now <= until


def correct(db: Session, view: BookingView, to: BookingState, now: datetime) -> None:
    """The counsellor's two corrections, within 24 hours. Commits."""
    booking = view.booking
    if view.side is not CallSide.counsellor:
        raise ApiError(403, "forbidden")
    if (booking.state, to) not in CORRECTIONS:
        raise ApiError(409, "outcome_not_correctable")
    if not _within_window(booking, now):
        raise ApiError(409, "correction_window_closed")
    credit = db.scalar(select(BookingCredit).where(BookingCredit.booking_id == booking.id))
    if credit is not None:
        # Only a credit still where the first outcome left it moves; one the parent has since
        # used for another booking stays with that booking.
        if to is BookingState.completed and credit.state is CreditState.available:
            credit.state = CreditState.applied
        elif to is BookingState.interrupted and credit.state is CreditState.forfeited:
            credit.state = CreditState.available
    booking.state = to
    db.commit()


def report_problem(db: Session, view: BookingView, text: str, now: datetime) -> None:
    """Kept for the admin (§7.4). Nothing a parent reports changes the outcome on its own."""
    booking = view.booking
    if not _within_window(booking, now):
        raise ApiError(409, "correction_window_closed")
    booking.problems_json = [
        *booking.problems_json,
        {"by": view.side.value, "text": text.strip(), "at": now.isoformat()},
    ]
    db.commit()
