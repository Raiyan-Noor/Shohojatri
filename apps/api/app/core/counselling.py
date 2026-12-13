"""Counselling bookings, the ৳10 scheduling charge and its credit (COUNSELLING_SPEC §2-§5).

Shaped like `core/reviews.py`: a counsellor has no `AccessGrant`, so `resolve_access` keeps
returning None for them and every `/children/{child_id}` route goes on 404-ing. What a
counsellor may reach is decided here, per booking, never through `authorize()`.

Money rules, in one place:
- a booking is paid by an available credit first, then the ৳10 charge, otherwise waived (§4.2);
- a `charged` charge becomes exactly one credit, and the credit — not the charge — follows the
  booking to its end (§5);
- nothing here ever starts a second charge to "retry": a failed or lapsed payment frees the
  slot, and a charge that settles late becomes an available credit.
"""

import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Annotated

from fastapi import Depends
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.calls import client as calls
from app.core import caas
from app.core.caas_products import COUNSELLING_BOOKING
from app.core.deps import CurrentUser, DbSession
from app.core.errors import ApiError
from app.core.notifications import notify
from app.core.slots import Block, Interval, free_slots
from app.models import (
    ACTIVE_STATES,
    BookingCredit,
    BookingPayment,
    BookingState,
    CaasCharge,
    CaasChargeState,
    CallSide,
    Child,
    CounsellingBooking,
    CounsellorAvailability,
    CounsellorProfile,
    CounsellorTimeOff,
    CreditState,
    NotificationKind,
    Role,
    User,
    WaivedReason,
)
from app.models.base import utcnow

CHARGE: Decimal = COUNSELLING_BOOKING.amount
CHARGE_TAKA = int(CHARGE)

# The slot is kept this long while the charge completes, extended while AppLink's answer is
# awaited, but never past HOLD_MAX (§4.4).
HOLD = timedelta(minutes=15)
HOLD_MAX = timedelta(minutes=30)
# A parent who cancels at least this long before keeps the ৳10 as a credit (§5).
CANCEL_FREE_BEFORE = timedelta(hours=6)
# How many sessions a parent may have booked ahead (§3.1).
MAX_UPCOMING = 3
MAX_UPCOMING_WAIVED = 1
REASON_MAX = 1000

# A charge in one of these can never settle, so its booking's hold ends now.
_DEAD_CHARGES = frozenset(
    {CaasChargeState.failed, CaasChargeState.expired, CaasChargeState.partial}
)
_AWAITING_APPLINK = frozenset({CaasChargeState.submitted, CaasChargeState.unknown})


# --- who may reach what -----------------------------------------------------------------------


def enabled() -> bool:
    """Without LiveKit the whole feature is hidden: a session that can't be joined would only
    waste the parent's money (§7.1)."""
    return calls.configured()


def _require_counselling(user: CurrentUser) -> User:
    if not enabled():
        raise ApiError(404, "not_found")
    return user


CounsellingUser = Annotated[User, Depends(_require_counselling)]


def _require_counsellor(user: CounsellingUser) -> User:
    """404, not 403, like the review panel: someone off the panel learns nothing."""
    if not user.is_counsellor:
        raise ApiError(404, "not_found")
    return user


Counsellor = Annotated[User, Depends(_require_counsellor)]


def _require_parent(user: CounsellingUser) -> User:
    if user.role is not Role.parent:
        raise ApiError(403, "forbidden")
    return user


CounsellingParent = Annotated[User, Depends(_require_parent)]


@dataclass(frozen=True)
class BookingView:
    booking: CounsellingBooking
    side: CallSide
    user: User


def side_of(booking: CounsellingBooking, user: User) -> CallSide | None:
    if user.role is Role.parent and booking.parent_id == user.id:
        return CallSide.parent
    if user.is_counsellor and booking.counsellor_id == user.id:
        return CallSide.counsellor
    return None


def _own_booking(booking_id: int, user: CounsellingUser, db: DbSession) -> BookingView:
    """The booking's parent or counsellor; everyone else gets 404, never confirming it exists."""
    booking = db.get(CounsellingBooking, booking_id)
    side = side_of(booking, user) if booking is not None else None
    if booking is None or side is None:
        raise ApiError(404, "not_found")
    return BookingView(booking, side, user)


OwnBooking = Annotated[BookingView, Depends(_own_booking)]


# --- the panel, profiles and slots ------------------------------------------------------------


def profile_of(db: Session, user: User) -> CounsellorProfile:
    """The counsellor's profile, created with defaults the first time it is needed."""
    profile = db.get(CounsellorProfile, user.id)
    if profile is None:
        profile = CounsellorProfile(
            user_id=user.id, fee_bdt=0, session_minutes=20, languages=["bn"]
        )
        db.add(profile)
        db.flush()
    return profile


def bookable_counsellors(db: Session) -> list[tuple[User, CounsellorProfile]]:
    rows = db.execute(
        select(User, CounsellorProfile)
        .join(CounsellorProfile, CounsellorProfile.user_id == User.id)
        .where(
            User.role == Role.specialist,
            User.counsellor_since.is_not(None),
            User.is_active,
            CounsellorProfile.active,
        )
        .order_by(User.name)
    ).all()
    return [(user, profile) for user, profile in rows]


def blocks_of(db: Session, counsellor_id: int) -> list[Block]:
    rows = db.scalars(
        select(CounsellorAvailability)
        .where(CounsellorAvailability.counsellor_id == counsellor_id)
        .order_by(CounsellorAvailability.weekday, CounsellorAvailability.start_local)
    )
    return [Block(r.weekday, r.start_local, r.end_local) for r in rows]


def time_off_of(db: Session, counsellor_id: int) -> list[Interval]:
    rows = db.scalars(
        select(CounsellorTimeOff)
        .where(CounsellorTimeOff.counsellor_id == counsellor_id)
        .order_by(CounsellorTimeOff.starts_at)
    )
    return [(r.starts_at, r.ends_at) for r in rows]


def _busy(db: Session, counsellor_id: int, now: datetime) -> list[Interval]:
    rows = db.execute(
        select(CounsellingBooking.starts_at, CounsellingBooking.ends_at).where(
            CounsellingBooking.counsellor_id == counsellor_id,
            CounsellingBooking.state.in_(ACTIVE_STATES),
            CounsellingBooking.ends_at > now,
        )
    ).all()
    return [(start, end) for start, end in rows]


def slots_for(
    db: Session, counsellor: User, profile: CounsellorProfile, now: datetime
) -> list[datetime]:
    """Free start times (UTC). Lapsed holds are released first, so their slots come back."""
    expire_lapsed_holds(db, now)
    return free_slots(
        blocks_of(db, counsellor.id),
        session_minutes=profile.session_minutes,
        now=now,
        time_off=time_off_of(db, counsellor.id),
        busy=_busy(db, counsellor.id, now),
    )


# --- what the parent pays ---------------------------------------------------------------------


@dataclass(frozen=True)
class Terms:
    """How a booking with this counsellor would be paid, shown before any OTP (§3.2 step 5)."""

    fee_bdt: int
    payment: BookingPayment
    waived_reason: WaivedReason | None
    credit: BookingCredit | None

    @property
    def amount(self) -> Decimal:
        """Charged now: ৳10 by mobile balance, or nothing."""
        return CHARGE if self.payment is BookingPayment.charge else Decimal("0.00")

    @property
    def amount_text(self) -> str:
        return f"{self.amount:.2f}"

    @property
    def paid_at_booking(self) -> int:
        return CHARGE_TAKA if self.payment is not BookingPayment.waived else 0

    @property
    def left_to_pay(self) -> int:
        return max(self.fee_bdt - self.paid_at_booking, 0)


def available_credit(db: Session, parent_id: int) -> BookingCredit | None:
    return db.scalar(
        select(BookingCredit)
        .where(BookingCredit.parent_id == parent_id, BookingCredit.state == CreditState.available)
        .order_by(BookingCredit.created_at, BookingCredit.id)
        .limit(1)
    )


def terms_for(db: Session, parent: User, fee_bdt: int) -> Terms:
    """§4.2-§4.3, in order: a free session, an available credit, the charge, or waived."""
    if fee_bdt == 0:
        # Nothing to credit the ৳10 against.
        return Terms(fee_bdt, BookingPayment.waived, WaivedReason.free_session, None)
    credit = available_credit(db, parent.id)
    if credit is not None:
        return Terms(fee_bdt, BookingPayment.credit, None, credit)
    if caas.can_charge(parent):
        return Terms(fee_bdt, BookingPayment.charge, None, None)
    if not caas.applink.caas_configured():
        reason = WaivedReason.caas_off
    elif not parent.phone:
        reason = WaivedReason.no_phone
    else:
        reason = WaivedReason.operator
    return Terms(fee_bdt, BookingPayment.waived, reason, None)


def credit_of(db: Session, booking: CounsellingBooking) -> BookingCredit | None:
    """The credit this booking holds or last held."""
    return db.scalar(select(BookingCredit).where(BookingCredit.booking_id == booking.id))


def paid_at_booking(credit: BookingCredit | None, booking: CounsellingBooking) -> int:
    """What counts against the doctor's fee: a credit tied to this booking, held or applied."""
    if credit is None or credit.booking_id != booking.id:
        return 0
    if credit.state in (CreditState.held, CreditState.applied):
        return int(credit.amount)
    return 0


# --- holds ------------------------------------------------------------------------------------


def hold_deadline(booking: CounsellingBooking, charge: CaasCharge | None) -> datetime:
    base = booking.hold_expires_at or booking.created_at + HOLD
    if charge is not None and charge.state in _AWAITING_APPLINK:
        return booking.created_at + HOLD_MAX
    return base


def hold_lapsed(booking: CounsellingBooking, charge: CaasCharge | None, now: datetime) -> bool:
    if booking.state is not BookingState.held:
        return False
    if charge is not None and charge.state in _DEAD_CHARGES:
        return True
    return now >= hold_deadline(booking, charge)


def expire_lapsed_holds(db: Session, now: datetime) -> int:
    """Frees the slots of holds whose payment lapsed or failed. Flushes; the caller commits.

    Lazy as well as in the job, so a slot never stays blocked because cron didn't run.
    """
    expired = 0
    for booking in db.scalars(
        select(CounsellingBooking).where(CounsellingBooking.state == BookingState.held)
    ):
        charge = db.get(CaasCharge, booking.charge_id) if booking.charge_id else None
        if hold_lapsed(booking, charge, now):
            booking.state = BookingState.expired
            booking.outcome_at = now
            expired += 1
    if expired:
        db.flush()
    return expired


# --- booking ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class BookingRequest:
    counsellor_id: int
    child_id: int
    starts_at: datetime
    reason: str | None
    share_brief: bool
    fee_shown: int
    amount_shown: str


def _upcoming(db: Session, parent_id: int, now: datetime) -> Sequence[CounsellingBooking]:
    return db.scalars(
        select(CounsellingBooking).where(
            CounsellingBooking.parent_id == parent_id,
            CounsellingBooking.state == BookingState.confirmed,
            CounsellingBooking.ends_at > now,
        )
    ).all()


def _check_limits(db: Session, parent: User, terms: Terms, now: datetime) -> None:
    held = db.scalar(
        select(func.count())
        .select_from(CounsellingBooking)
        .where(
            CounsellingBooking.parent_id == parent.id,
            CounsellingBooking.state == BookingState.held,
        )
    )
    if held:
        raise ApiError(409, "booking_hold_exists")
    upcoming = _upcoming(db, parent.id, now)
    if len(upcoming) >= MAX_UPCOMING:
        raise ApiError(409, "booking_limit_reached", detail={"limit": MAX_UPCOMING})
    # A free booking costs nothing to miss, so fewer of them may be held at once (§4.3).
    waived = [b for b in upcoming if b.payment is BookingPayment.waived]
    if terms.payment is BookingPayment.waived and len(waived) >= MAX_UPCOMING_WAIVED:
        raise ApiError(409, "booking_limit_reached", detail={"limit": MAX_UPCOMING_WAIVED})


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def create_booking(
    db: Session, parent: User, request: BookingRequest, now: datetime
) -> tuple[CounsellingBooking, CaasCharge | None]:
    """Holds the slot and pays for it (§3.2 steps 5-6). Commits.

    A credit or a waiver confirms at once. A charge leaves the booking `held` with an OTP on
    the way; it confirms when AppLink's notification says the ৳10 was taken.
    """
    child = db.get(Child, request.child_id)
    if child is None or child.parent_id != parent.id or child.deleted_at is not None:
        raise ApiError(404, "not_found")
    counsellor = db.get(User, request.counsellor_id)
    profile = db.get(CounsellorProfile, request.counsellor_id) if counsellor else None
    if counsellor is None or profile is None or not counsellor.is_counsellor or not profile.active:
        raise ApiError(404, "not_found")
    starts_at = _as_utc(request.starts_at)
    if starts_at not in slots_for(db, counsellor, profile, now):
        raise ApiError(409, "slot_unavailable")

    terms = terms_for(db, parent, profile.fee_bdt)
    # What the parent agreed to on screen must be what happens (§8, COMPANION_SPEC §18.2).
    if request.fee_shown != terms.fee_bdt:
        raise ApiError(409, "counselling_fee_changed", detail={"fee_bdt": terms.fee_bdt})
    if request.amount_shown.strip() != terms.amount_text:
        raise ApiError(409, "caas_amount_changed", detail={"amount": terms.amount_text})
    _check_limits(db, parent, terms, now)

    is_charge = terms.payment is BookingPayment.charge
    if is_charge:
        # Before the slot is held: a parent not yet connected to AppLink cannot be charged.
        caas.subscriber_id(parent)
    booking = CounsellingBooking(
        parent_id=parent.id,
        child_id=child.id,
        counsellor_id=counsellor.id,
        starts_at=starts_at,
        ends_at=starts_at + timedelta(minutes=profile.session_minutes),
        state=BookingState.held,
        reason_text=(request.reason or "").strip()[:REASON_MAX] or None,
        share_brief=request.share_brief,
        fee_snapshot=profile.fee_bdt,
        payment=terms.payment,
        waived_reason=terms.waived_reason,
        room_name=secrets.token_urlsafe(18),
        hold_expires_at=now + HOLD if is_charge else None,
        consent_at=now,
        problems_json=[],
    )
    db.add(booking)
    try:
        db.flush()
    except IntegrityError as exc:
        # Someone else's booking won the slot between our check and this insert.
        db.rollback()
        raise ApiError(409, "slot_unavailable") from exc

    if terms.payment is BookingPayment.credit:
        assert terms.credit is not None
        terms.credit.state = CreditState.held
        terms.credit.booking_id = booking.id
    if not is_charge:
        confirm(db, booking, now)
        db.commit()
        return booking, None

    # Saved before the charge starts: the slot is the parent's while they find the OTP.
    db.commit()
    try:
        charge = caas.start(db, parent, COUNSELLING_BOOKING.key, terms.amount_text)
    except ApiError:
        booking.state = BookingState.expired
        booking.outcome_at = utcnow()
        db.commit()
        raise
    booking.charge_id = charge.id
    db.commit()
    return booking, charge


def confirm(db: Session, booking: CounsellingBooking, now: datetime) -> None:
    """Held → confirmed: snapshot the brief if shared, tell both sides. Caller commits."""
    from app.core.counselling_record import build_brief  # brief reads the whole record

    booking.state = BookingState.confirmed
    booking.confirmed_at = now
    booking.hold_expires_at = None
    if booking.share_brief:
        booking.brief_json = build_brief(db, booking)
    child = db.get(Child, booking.child_id)
    counsellor = db.get(User, booking.counsellor_id)
    starts = booking.starts_at.isoformat()
    notify(
        db,
        booking.parent_id,
        NotificationKind.counselling_confirmed,
        booking_id=booking.id,
        starts_at=starts,
        counsellor_name=counsellor.name if counsellor else "",
        child_name=child.name if child else "",
    )
    notify(
        db,
        booking.counsellor_id,
        NotificationKind.counselling_confirmed,
        booking_id=booking.id,
        starts_at=starts,
        child_name=child.name if child else "",
    )


def settle_booking_charge(db: Session, charge: CaasCharge) -> None:
    """A booking charge was taken. It becomes exactly one credit: tied to its booking if that is
    still held, otherwise available — never a reason to charge the parent again (§4.4)."""
    if db.scalar(select(BookingCredit.id).where(BookingCredit.charge_id == charge.id)):
        return
    booking = db.scalar(select(CounsellingBooking).where(CounsellingBooking.charge_id == charge.id))
    credit = BookingCredit(
        parent_id=charge.user_id,
        amount=charge.amount,
        charge_id=charge.id,
        state=CreditState.available,
        booking_id=booking.id if booking else None,
    )
    db.add(credit)
    if booking is not None and booking.state is BookingState.held:
        # Still holding its slot (the index guarantees nobody else has it), so it confirms
        # even if the hold's deadline passed a moment ago.
        credit.state = CreditState.held
        confirm(db, booking, utcnow())
    else:
        notify(
            db,
            charge.user_id,
            NotificationKind.counselling_credit_returned,
            booking_id=booking.id if booking else None,
        )
    db.flush()


caas.on_charged(COUNSELLING_BOOKING.key, settle_booking_charge)


# --- ending a booking and what happens to the credit -----------------------------------------

# §5, row by row. A parent's cancellation depends on how early it is, so it is not here.
_CREDIT_AFTER: dict[BookingState, CreditState] = {
    BookingState.completed: CreditState.applied,
    BookingState.no_show_parent: CreditState.forfeited,
    BookingState.cancelled_by_counsellor: CreditState.available,
    BookingState.no_show_counsellor: CreditState.available,
    BookingState.interrupted: CreditState.available,
}


def credit_after(booking: CounsellingBooking, state: BookingState, now: datetime) -> CreditState:
    if state is BookingState.cancelled_by_parent:
        early = booking.starts_at - now >= CANCEL_FREE_BEFORE
        return CreditState.available if early else CreditState.forfeited
    return _CREDIT_AFTER[state]


def end_booking(
    db: Session, booking: CounsellingBooking, state: BookingState, now: datetime
) -> None:
    """Confirmed → a final state, moving its held credit by §5. Caller commits."""
    credit = db.scalar(
        select(BookingCredit).where(
            BookingCredit.booking_id == booking.id, BookingCredit.state == CreditState.held
        )
    )
    if credit is not None:
        credit.state = credit_after(booking, state, now)
    booking.state = state
    booking.outcome_at = now


def cancel(db: Session, view: BookingView, now: datetime) -> CounsellingBooking:
    """Either side, before the start. Commits."""
    booking = view.booking
    if booking.state is BookingState.held and view.side is CallSide.parent:
        # Abandoning the payment. A charge that still settles becomes an available credit.
        booking.state = BookingState.expired
        booking.cancelled_at = booking.outcome_at = now
        db.commit()
        return booking
    if booking.state is not BookingState.confirmed or now >= booking.starts_at:
        raise ApiError(409, "booking_not_cancellable")
    by_parent = view.side is CallSide.parent
    end_booking(
        db,
        booking,
        BookingState.cancelled_by_parent if by_parent else BookingState.cancelled_by_counsellor,
        now,
    )
    booking.cancelled_at = now
    other = booking.counsellor_id if by_parent else booking.parent_id
    child = db.get(Child, booking.child_id)
    counsellor = db.get(User, booking.counsellor_id)
    notify(
        db,
        other,
        NotificationKind.counselling_cancelled,
        booking_id=booking.id,
        starts_at=booking.starts_at.isoformat(),
        by=view.side.value,
        # The parent reads who cancelled; the counsellor reads whose session it was.
        counsellor_name=counsellor.name if counsellor else "",
        child_name=child.name if child else "",
    )
    db.commit()
    return booking


def cancel_all_upcoming(db: Session, counsellor: User, now: datetime) -> int:
    """Taking a counsellor off the panel cancels their sessions, credits back (§5). The caller
    commits."""
    rows = db.scalars(
        select(CounsellingBooking).where(
            CounsellingBooking.counsellor_id == counsellor.id,
            CounsellingBooking.state.in_(ACTIVE_STATES),
            CounsellingBooking.starts_at > now,
        )
    ).all()
    for booking in rows:
        if booking.state is BookingState.held:
            booking.state = BookingState.expired
            booking.outcome_at = now
            continue
        end_booking(db, booking, BookingState.cancelled_by_counsellor, now)
        booking.cancelled_at = now
        notify(
            db,
            booking.parent_id,
            NotificationKind.counselling_cancelled,
            booking_id=booking.id,
            starts_at=booking.starts_at.isoformat(),
            by=CallSide.counsellor.value,
            counsellor_name=counsellor.name,
        )
    return len(rows)
