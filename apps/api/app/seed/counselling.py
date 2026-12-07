"""Counselling demo (CLAUDE.md §10, COUNSELLING_SPEC; PROMPTS.md C5). Fictional.

- `doctor@demo.bd` on the counselling panel: ৳500, 20 minutes, Sunday-Thursday evenings.
- A **completed** session for Rafi three weeks ago, with the doctor's note added to his timeline.
- An **upcoming** booked session, with the brief shared, so the doctor has something to open.
- An **available ৳10 credit** (from a session the parent cancelled in good time), so a booking at
  a pitch is paid by the credit — no OTP, which a demo with CaaS off couldn't send anyway.

Like the seeded reviews, this goes through the real code: the ৳10 charge's settle hook creates
and ties each credit, the outcome job decides the past call from its join and leave times, and
the note is written and added to the timeline by the same functions the API uses.
"""

# Bangla demo text reads better unwrapped.

import hashlib
import secrets
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core import call_outcomes, counselling_record
from app.core.caas import new_external_trx_id
from app.core.caas_products import COUNSELLING_BOOKING
from app.core.counselling import BookingView, end_booking, settle_booking_charge
from app.core.dates import BD_TZ, today_bd
from app.models import (
    AuditLog,
    BookingPayment,
    BookingState,
    CaasCharge,
    CaasChargeState,
    CallEvent,
    CallEventKind,
    CallSide,
    Child,
    CounsellingBooking,
    CounsellorAvailability,
    CounsellorProfile,
    LogVisibility,
    Notification,
    User,
)
from app.models.base import utcnow
from app.seed.children import RAFI_CODE

FEE = 500
MINUTES = 20
# Sunday to Thursday (Python weekday numbers), 18:00-21:00 Dhaka time.
EVENINGS = (6, 0, 1, 2, 3)

REASON_PAST = "রাতে ঘুমাতে অনেক দেরি হয়, আর মাঝরাতে উঠে কান্না করে। কী করতে পারি?"
REASON_NEXT = "স্কুলে নতুন রুটিনে মানিয়ে নিতে কষ্ট হচ্ছে। বাসায় কীভাবে সাহায্য করব?"
NOTE = (
    "রাফির ঘুম নিয়ে কথা হলো। ঘুমের এক ঘণ্টা আগে থেকে মোবাইল ও টিভি বন্ধ রাখুন, প্রতিদিন একই সময়ে "
    "একই কয়েকটি কাজ (গোসল, গল্প, বাতি কমানো) করুন। রাতে জেগে উঠলে কম কথা বলে, শান্তভাবে আবার শুইয়ে দিন। "
    "দুই সপ্তাহ টাইমলাইনে ঘুমের নোট রাখুন; উন্নতি না হলে শিশু-বিশেষজ্ঞকে দেখানো দরকার।"
)


def seed_counselling(db: Session) -> int:
    """Returns how many bookings were created (0 when already seeded)."""
    doctor = db.scalar(select(User).where(User.email == "doctor@demo.bd"))
    parent = db.scalar(select(User).where(User.email == "parent@demo.bd"))
    rafi = db.scalar(select(Child).where(Child.code == RAFI_CODE))
    if doctor is None or parent is None or rafi is None:
        return 0
    if db.get(CounsellorProfile, doctor.id) is not None:
        return 0

    now = utcnow()
    doctor.counsellor_since = now - timedelta(days=60)
    db.add(
        CounsellorProfile(
            user_id=doctor.id, fee_bdt=FEE, session_minutes=MINUTES, languages=["bn", "en"]
        )
    )
    for weekday in EVENINGS:
        db.add(
            CounsellorAvailability(
                counsellor_id=doctor.id,
                weekday=weekday,
                start_local=time(18, 0),
                end_local=time(21, 0),
            )
        )
    db.commit()

    past = _paid_booking(
        db, parent, rafi, doctor, _evening(today_bd() - timedelta(days=21)), REASON_PAST
    )
    _attend(db, past)
    _settle(db, past)
    view = BookingView(past, CallSide.counsellor, doctor)
    counselling_record.save_note(db, view, NOTE, past.ends_at + timedelta(minutes=30))
    counselling_record.add_to_timeline(
        db,
        BookingView(past, CallSide.parent, parent),
        LogVisibility.care_team,
        past.ends_at + timedelta(hours=3),
    )

    cancelled = _paid_booking(
        db, parent, rafi, doctor, _evening(today_bd() - timedelta(days=8)), None
    )
    end_booking(
        db, cancelled, BookingState.cancelled_by_parent, cancelled.starts_at - timedelta(days=2)
    )
    cancelled.cancelled_at = cancelled.outcome_at
    db.commit()

    upcoming = _paid_booking(
        db, parent, rafi, doctor, _evening(_next_evening_day()), REASON_NEXT, share_brief=True
    )

    _backdate_notifications(db, [past.id, cancelled.id])
    return len([past, cancelled, upcoming])


def _evening(day: date) -> datetime:
    return datetime.combine(day, time(19, 0), BD_TZ).astimezone(UTC)


def _next_evening_day() -> date:
    """The next Sunday-Thursday at least two days away, so the booking stays upcoming for a
    while after a deploy."""
    day = today_bd() + timedelta(days=2)
    while day.weekday() not in EVENINGS:
        day += timedelta(days=1)
    return day


def _paid_booking(
    db: Session,
    parent: User,
    child: Child,
    doctor: User,
    starts_at: datetime,
    reason: str | None,
    *,
    share_brief: bool = False,
) -> CounsellingBooking:
    """Booked and paid the way a real one is: held with its ৳10 charge, then the charge settles
    and the CaaS hook turns it into a credit and confirms the booking."""
    booked_at = min(starts_at - timedelta(days=3), utcnow())
    charge = CaasCharge(
        external_trx_id=new_external_trx_id(),
        user_id=parent.id,
        product=COUNSELLING_BOOKING.key,
        amount=COUNSELLING_BOOKING.amount,
        currency="BDT",
        state=CaasChargeState.charged,
        # A placeholder subscriber: the demo parent has no number on the account.
        subscriber_hash=hashlib.sha256(b"seed:demo-parent").hexdigest(),
        status_code="S1000",
        paid_amount=Decimal("10.00"),
        balance_due=Decimal("0"),
        consent_at=booked_at,
        created_at=booked_at,
        settled_at=booked_at,
    )
    db.add(charge)
    db.flush()
    booking = CounsellingBooking(
        parent_id=parent.id,
        child_id=child.id,
        counsellor_id=doctor.id,
        starts_at=starts_at,
        ends_at=starts_at + timedelta(minutes=MINUTES),
        state=BookingState.held,
        reason_text=reason,
        share_brief=share_brief,
        fee_snapshot=FEE,
        payment=BookingPayment.charge,
        charge_id=charge.id,
        room_name=secrets.token_urlsafe(18),
        hold_expires_at=booked_at + timedelta(minutes=15),
        consent_at=booked_at,
        created_at=booked_at,
        problems_json=[],
    )
    db.add(booking)
    db.flush()
    settle_booking_charge(db, charge)
    booking.confirmed_at = booked_at
    db.commit()
    return booking


def _attend(db: Session, booking: CounsellingBooking) -> None:
    """Both joined and talked for the whole session, as LiveKit's webhooks would record."""
    for side, joined in ((CallSide.parent, 0), (CallSide.counsellor, 1)):
        for kind, minutes in ((CallEventKind.joined, joined), (CallEventKind.left, MINUTES)):
            db.add(
                CallEvent(
                    booking_id=booking.id,
                    event_id=f"EV_seed_{booking.room_name[:12]}_{side.value}_{kind.value}",
                    kind=kind,
                    participant=side,
                    at=booking.starts_at + timedelta(minutes=minutes),
                )
            )
    db.commit()


def _settle(db: Session, booking: CounsellingBooking) -> None:
    """The outcome job, run as it would have run that evening."""
    call_outcomes.settle_due(db, booking.ends_at + call_outcomes.JOIN_CLOSES_AFTER)
    db.commit()
    assert booking.state is BookingState.completed


def _backdate_notifications(db: Session, booking_ids: list[int]) -> None:
    """The past sessions' notifications belong to the past, already read."""
    for notification in db.scalars(select(Notification)):
        booking_id = notification.payload_json.get("booking_id")
        if booking_id in booking_ids:
            booking = db.get(CounsellingBooking, booking_id)
            assert booking is not None
            notification.created_at = booking.confirmed_at or booking.created_at
            notification.read_at = notification.created_at
    # The doctor wrote the note that evening, not today: the parent's activity feed says when.
    for booking_id in booking_ids:
        booking = db.get(CounsellingBooking, booking_id)
        assert booking is not None
        db.execute(
            update(AuditLog)
            .where(AuditLog.resource == f"session_note:{booking_id}")
            .values(at=booking.ends_at + timedelta(minutes=30))
        )
    db.commit()
