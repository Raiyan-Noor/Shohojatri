"""Admin: the counselling panel, the monthly statement, CaaS charges and forfeited credits
(COUNSELLING_SPEC §9, COMPANION_SPEC §18.4).

Not hidden without LiveKit: an admin may set the panel up before calls are switched on.
"""

import re
from collections import Counter
from datetime import date, datetime, time

from fastapi import APIRouter
from sqlalchemy import func, select

from app.core import audit
from app.core import counselling as core
from app.core.dates import BD_TZ, today_bd
from app.core.deps import AdminUser, DbSession
from app.core.errors import ApiError
from app.models import (
    ACTIVE_STATES,
    BookingCredit,
    BookingState,
    CaasCharge,
    CounsellingBooking,
    CounsellorProfile,
    CreditState,
    Role,
    User,
)
from app.models.base import utcnow
from app.routers.counselling import check_fee
from app.schemas.counselling import (
    AdminChargeOut,
    CounsellorAdminOut,
    CreditRef,
    ProblemOut,
    SetCounsellorRequest,
    Statement,
    StatementBooking,
    StatementRow,
)

router = APIRouter(prefix="/admin", tags=["admin"])

_MONTH = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")
CHARGES_MAX = 200


def _admin_out(db: DbSession, user: User) -> CounsellorAdminOut:
    profile = db.get(CounsellorProfile, user.id)
    upcoming = db.scalar(
        select(func.count())
        .select_from(CounsellingBooking)
        .where(
            CounsellingBooking.counsellor_id == user.id,
            CounsellingBooking.state.in_(ACTIVE_STATES),
            CounsellingBooking.starts_at > utcnow(),
        )
    )
    return CounsellorAdminOut(
        user_id=user.id,
        name=user.name,
        specialty=user.specialty,
        registration_no=user.registration_no,
        counsellor_since=user.counsellor_since,
        fee_bdt=profile.fee_bdt if profile else None,
        session_minutes=profile.session_minutes if profile else None,
        active=profile.active if profile else None,
        upcoming=upcoming or 0,
    )


@router.get("/counselling/counsellors", operation_id="listCounsellorsAdmin")
def list_counsellors(_: AdminUser, db: DbSession) -> list[CounsellorAdminOut]:
    """Every active specialist, on the panel or not, so the admin can add them."""
    users = db.scalars(
        select(User)
        .where(User.role == Role.specialist, User.is_active)
        .order_by(User.counsellor_since.is_(None), User.name)
    )
    return [_admin_out(db, u) for u in users]


@router.put("/users/{user_id}/counsellor", operation_id="setCounsellor")
def set_counsellor(
    user_id: int, body: SetCounsellorRequest, _: AdminUser, db: DbSession
) -> CounsellorAdminOut:
    """On: needs a registration number (shown to parents and on the note) and, the first time,
    a fee. Off: their upcoming sessions are cancelled and every ৳10 goes back as a credit."""
    user = db.get(User, user_id)
    if user is None or user.role is not Role.specialist:
        raise ApiError(404, "not_found")
    profile = db.get(CounsellorProfile, user.id)
    if body.on:
        if not user.registration_no:
            raise ApiError(422, "registration_no_required", detail={"field": "registration_no"})
        if body.fee_bdt is None and profile is None:
            raise ApiError(422, "fee_required", detail={"field": "fee_bdt"})
        if body.fee_bdt is not None:
            check_fee(body.fee_bdt)
            profile = core.profile_of(db, user)
            profile.fee_bdt = body.fee_bdt
        user.counsellor_since = user.counsellor_since or utcnow()
    else:
        core.cancel_all_upcoming(db, user, utcnow())
        user.counsellor_since = None
    db.commit()
    return _admin_out(db, user)


def _month_bounds(month: str | None) -> tuple[str, datetime, datetime]:
    if month is None:
        today = today_bd()
        month = f"{today.year:04d}-{today.month:02d}"
    match = _MONTH.match(month)
    if match is None:
        raise ApiError(422, "validation_error", detail={"field": "month"})
    year, number = int(match.group(1)), int(match.group(2))
    start = datetime.combine(date(year, number, 1), time(), BD_TZ)
    following = date(year + number // 12, number % 12 + 1, 1)
    return month, start, datetime.combine(following, time(), BD_TZ)


@router.get("/counselling/statement", operation_id="getCounsellingStatement")
def statement(_: AdminUser, db: DbSession, month: str | None = None) -> Statement:
    """Per counsellor, per month (Bangladesh time): sessions by outcome and the ৳10 credits
    applied, which is what settling with doctors is worked out from (OPEN_QUESTIONS #31)."""
    month, start, end = _month_bounds(month)
    bookings = db.scalars(
        select(CounsellingBooking)
        .where(
            CounsellingBooking.starts_at >= start,
            CounsellingBooking.starts_at < end,
            CounsellingBooking.state.not_in([BookingState.held, BookingState.expired]),
        )
        .order_by(CounsellingBooking.starts_at)
    ).all()
    names = {
        u.id: u
        for u in db.scalars(
            select(User).where(
                User.id.in_({b.counsellor_id for b in bookings} | {b.parent_id for b in bookings})
            )
        )
    }
    credits = {
        c.booking_id: c
        for c in db.scalars(
            select(BookingCredit).where(BookingCredit.booking_id.in_([b.id for b in bookings]))
        )
    }

    by_counsellor: dict[int, Counter[str]] = {}
    applied_bdt: Counter[int] = Counter()
    for booking in bookings:
        counts = by_counsellor.setdefault(booking.counsellor_id, Counter())
        counts[booking.state.value] += 1
        credit = credits.get(booking.id)
        if credit is not None and credit.state is CreditState.applied:
            counts["credits_applied"] += 1
            applied_bdt[booking.counsellor_id] += int(credit.amount)

    rows = [
        StatementRow(
            counsellor_id=counsellor_id,
            name=names[counsellor_id].name,
            registration_no=names[counsellor_id].registration_no,
            sessions=sum(v for k, v in counts.items() if k != "credits_applied"),
            completed=counts[BookingState.completed.value],
            interrupted=counts[BookingState.interrupted.value],
            no_show_parent=counts[BookingState.no_show_parent.value],
            no_show_counsellor=counts[BookingState.no_show_counsellor.value],
            cancelled_by_parent=counts[BookingState.cancelled_by_parent.value],
            cancelled_by_counsellor=counts[BookingState.cancelled_by_counsellor.value],
            credits_applied=counts["credits_applied"],
            credits_applied_bdt=applied_bdt[counsellor_id],
        )
        for counsellor_id, counts in sorted(
            by_counsellor.items(), key=lambda item: names[item[0]].name
        )
    ]
    return Statement(
        month=month,
        rows=rows,
        bookings=[
            StatementBooking(
                id=b.id,
                counsellor_name=names[b.counsellor_id].name,
                parent_name=names[b.parent_id].name,
                starts_at=b.starts_at,
                state=b.state,
                payment=b.payment,
                waived_reason=b.waived_reason,
                fee_bdt=b.fee_snapshot,
                credit=CreditRef(id=c.id, state=c.state) if (c := credits.get(b.id)) else None,
                problems=[ProblemOut(**p) for p in b.problems_json],
            )
            for b in bookings
        ],
    )


@router.post("/counselling/credits/{credit_id}/restore", operation_id="restoreCredit")
def restore_credit(credit_id: int, admin: AdminUser, db: DbSession) -> CreditRef:
    """How a dispute is settled: a forfeited ৳10 goes back to the parent (§5). Audit-logged
    against the child, so the parent sees it in the activity feed."""
    credit = db.get(BookingCredit, credit_id)
    if credit is None:
        raise ApiError(404, "not_found")
    if credit.state is not CreditState.forfeited:
        raise ApiError(409, "credit_not_forfeited")
    booking = db.get(CounsellingBooking, credit.booking_id) if credit.booking_id else None
    credit.state = CreditState.available
    if booking is not None:
        audit.record(db, admin.id, booking.child_id, "restore", f"booking_credit:{credit.id}")
    db.commit()
    return CreditRef(id=credit.id, state=credit.state)


@router.get("/payments", operation_id="listCaasChargesAdmin")
def list_charges(_: AdminUser, db: DbSession) -> list[AdminChargeOut]:
    """Every CaaS charge and its state, newest first, for reconciling `unknown` rows with
    AppLink (COMPANION_SPEC §18.4)."""
    rows = db.execute(
        select(CaasCharge, User.name, CounsellingBooking.id)
        .join(User, User.id == CaasCharge.user_id)
        .outerjoin(CounsellingBooking, CounsellingBooking.charge_id == CaasCharge.id)
        .order_by(CaasCharge.created_at.desc(), CaasCharge.id.desc())
        .limit(CHARGES_MAX)
    ).all()
    return [
        AdminChargeOut(
            id=charge.id,
            product=charge.product,
            amount=f"{charge.amount:.2f}",
            state=charge.state,
            status_code=charge.status_code,
            user_name=name,
            booking_id=booking_id,
            created_at=charge.created_at,
            settled_at=charge.settled_at,
        )
        for charge, name, booking_id in rows
    ]
