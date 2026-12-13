"""Remote counselling sessions (COUNSELLING_SPEC §11).

Every route here 404s without `LIVEKIT_*`. A counsellor reaches a child only through a booking
of theirs; none of these routes uses `authorize()`, and the child-record routes keep 404-ing for
them (test_review_permissions.py's negative set).
"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.ai import counsellor_brief as brief_ai
from app.ai import llm
from app.calls import client as calls
from app.core import audit
from app.core import call_outcomes as outcomes
from app.core import counselling as core
from app.core import counselling_record as record
from app.core.config import get_settings
from app.core.counselling import BookingRequest, CounsellingParent, CounsellingUser, Counsellor
from app.core.counselling import OwnBooking as Own
from app.core.dates import age_in_months, today_bd
from app.core.deps import DbSession
from app.core.errors import ApiError
from app.core.slots import HORIZON, Block, block_problems
from app.models import (
    BookingCredit,
    BookingState,
    CaasCharge,
    CallSide,
    Child,
    CounsellingBooking,
    CounsellorAvailability,
    CounsellorProfile,
    CounsellorTimeOff,
    Role,
    User,
)
from app.models.base import utcnow
from app.routers.results_chat import SSE_HEADERS, sse_event
from app.schemas.counselling import (
    AddToTimelineRequest,
    AvailabilityBlock,
    BookingChild,
    BookingCreated,
    BookingOut,
    BookingPerson,
    BookingTerms,
    BriefChatRequest,
    ChargeRef,
    CorrectRequest,
    CounsellorCard,
    CounsellorProfileOut,
    CreateBookingRequest,
    CreditOut,
    FeeOut,
    JoinOut,
    NoteOut,
    NoteRequest,
    ProblemOut,
    ProblemRequest,
    SessionBriefOut,
    SlotList,
    TimelineAdded,
    TimeOffIn,
    TimeOffOut,
    UpdateCounsellorProfile,
)
from app.schemas.users import OkResponse

router = APIRouter(tags=["counselling"])

NEXT_SLOTS = 3
TIME_OFF_MAX = 50
BLOCKS_MAX = 28


# --- shaping a booking for whoever is looking -------------------------------------------------


def booking_out(db: Session, booking: CounsellingBooking, viewer: CallSide) -> BookingOut:
    counsellor = db.get(User, booking.counsellor_id)
    child = db.get(Child, booking.child_id)
    parent = db.get(User, booking.parent_id)
    assert counsellor is not None and child is not None and parent is not None
    credit = core.credit_of(db, booking)
    paid = core.paid_at_booking(credit, booking)
    charge = db.get(CaasCharge, booking.charge_id) if booking.charge_id else None
    note = record.note_of(db, booking)
    opens, closes = outcomes.join_window(booking)
    is_parent = viewer is CallSide.parent
    return BookingOut(
        id=booking.id,
        viewer=viewer,
        state=booking.state,
        starts_at=booking.starts_at,
        ends_at=booking.ends_at,
        counsellor=BookingPerson(
            name=counsellor.name,
            specialty=counsellor.specialty,
            organisation=counsellor.organisation,
            registration_no=counsellor.registration_no,
        ),
        parent_name=None if is_parent else parent.name,
        child=BookingChild(
            id=child.id if is_parent else None,
            name=child.name,
            age_months=age_in_months(child.dob, today_bd()),
        ),
        reason=booking.reason_text,
        share_brief=booking.share_brief,
        payment=booking.payment,
        waived_reason=booking.waived_reason,
        charge=ChargeRef(id=charge.id, state=charge.state) if charge and is_parent else None,
        fee=FeeOut(
            fee_bdt=booking.fee_snapshot,
            paid_at_booking=paid,
            left_to_pay=max(booking.fee_snapshot - paid, 0),
        ),
        credit_state=credit.state if credit and credit.booking_id == booking.id else None,
        hold_expires_at=(
            core.hold_deadline(booking, charge) if booking.state is BookingState.held else None
        ),
        join_opens_at=opens,
        join_closes_at=closes,
        cancel_free_until=booking.starts_at - core.CANCEL_FREE_BEFORE,
        correctable_until=outcomes.correctable_until(booking),
        # Each side sees its own reports; the admin sees both.
        problems=[ProblemOut(**p) for p in booking.problems_json if p.get("by") == viewer.value],
        note=(
            NoteOut(
                text=note.text,
                author_name=note.author_name,
                author_registration_no=note.author_registration_no,
                author_specialty=note.author_specialty,
                author_organisation=note.author_organisation,
                created_at=note.created_at,
                updated_at=note.updated_at,
                editable_until=record.note_editable_until(note),
                timeline_log_id=note.timeline_log_id,
            )
            if note
            else None
        ),
        created_at=booking.created_at,
    )


def _audit_counsellor(db: Session, view: core.BookingView, action: str) -> None:
    """A counsellor reading or acting on a booking touches child data (CLAUDE.md §9)."""
    if view.side is CallSide.counsellor:
        audit.record(
            db, view.user.id, view.booking.child_id, action, f"counselling:{view.booking.id}"
        )
        db.commit()


# --- choosing a counsellor and a slot (parent) ------------------------------------------------


def _counsellor(db: Session, counsellor_id: int) -> tuple[User, CounsellorProfile]:
    user = db.get(User, counsellor_id)
    profile = db.get(CounsellorProfile, counsellor_id)
    if user is None or profile is None or not user.is_counsellor or not profile.active:
        raise ApiError(404, "not_found")
    return user, profile


@router.get("/counselling/counsellors", operation_id="listCounsellors")
def list_counsellors(_parent: CounsellingParent, db: DbSession) -> list[CounsellorCard]:
    now = utcnow()
    cards = []
    for user, profile in core.bookable_counsellors(db):
        slots = core.slots_for(db, user, profile, now)
        cards.append(
            CounsellorCard(
                id=user.id,
                name=user.name,
                specialty=user.specialty,
                organisation=user.organisation,
                registration_no=user.registration_no,
                languages=profile.languages,
                fee_bdt=profile.fee_bdt,
                session_minutes=profile.session_minutes,
                next_slots=slots[:NEXT_SLOTS],
            )
        )
    db.commit()
    return cards


@router.get("/counselling/counsellors/{counsellor_id}/slots", operation_id="listCounsellorSlots")
def list_slots(
    counsellor_id: int,
    _parent: CounsellingParent,
    db: DbSession,
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    to: datetime | None = None,
) -> SlotList:
    user, profile = _counsellor(db, counsellor_id)
    now = utcnow()
    slots = core.slots_for(db, user, profile, now)
    db.commit()
    start = from_.astimezone(UTC) if from_ and from_.tzinfo else from_
    end = to.astimezone(UTC) if to and to.tzinfo else to
    return SlotList(
        slots=[s for s in slots if (start is None or s >= start) and (end is None or s < end)]
    )


@router.get("/counselling/counsellors/{counsellor_id}/terms", operation_id="getBookingTerms")
def get_terms(counsellor_id: int, parent: CounsellingParent, db: DbSession) -> BookingTerms:
    """How a booking would be paid, shown with the consent before any OTP (§3.2 step 5)."""
    _, profile = _counsellor(db, counsellor_id)
    terms = core.terms_for(db, parent, profile.fee_bdt)
    return BookingTerms(
        fee_bdt=terms.fee_bdt,
        payment=terms.payment,
        waived_reason=terms.waived_reason,
        amount=terms.amount_text,
        paid_at_booking=terms.paid_at_booking,
        left_to_pay=terms.left_to_pay,
        cancel_free_hours=int(core.CANCEL_FREE_BEFORE.total_seconds() // 3600),
        call_region=get_settings().livekit_region or None,
    )


# --- bookings ---------------------------------------------------------------------------------


@router.post(
    "/counselling/bookings", operation_id="createBooking", status_code=status.HTTP_201_CREATED
)
def create_booking(
    body: CreateBookingRequest, parent: CounsellingParent, db: DbSession
) -> BookingCreated:
    booking, charge = core.create_booking(
        db,
        parent,
        BookingRequest(
            counsellor_id=body.counsellor_id,
            child_id=body.child_id,
            starts_at=body.starts_at,
            reason=body.reason,
            share_brief=body.share_brief,
            fee_shown=body.fee_shown,
            amount_shown=body.amount_shown,
        ),
        utcnow(),
    )
    return BookingCreated(
        booking=booking_out(db, booking, CallSide.parent),
        charge=ChargeRef(id=charge.id, state=charge.state) if charge else None,
    )


@router.get("/counselling/bookings", operation_id="listBookings")
def list_bookings(user: CounsellingUser, db: DbSession) -> list[BookingOut]:
    """The parent's own bookings, or the counsellor's, newest first."""
    if user.role is Role.parent:
        side, column = CallSide.parent, CounsellingBooking.parent_id
    elif user.is_counsellor:
        side, column = CallSide.counsellor, CounsellingBooking.counsellor_id
    else:
        raise ApiError(404, "not_found")
    outcomes.housekeeping(db)
    query = select(CounsellingBooking).where(column == user.id)
    if side is CallSide.counsellor:
        # A counsellor has nothing to do with a payment a parent abandoned.
        query = query.where(
            CounsellingBooking.state.not_in([BookingState.held, BookingState.expired])
        )
    rows = db.scalars(query.order_by(CounsellingBooking.starts_at.desc()).limit(100))
    return [booking_out(db, b, side) for b in rows]


@router.get("/counselling/bookings/{booking_id}", operation_id="getBooking")
def get_booking(view: Own, db: DbSession) -> BookingOut:
    outcomes.housekeeping(db)
    db.refresh(view.booking)
    _audit_counsellor(db, view, "read")
    return booking_out(db, view.booking, view.side)


@router.post("/counselling/bookings/{booking_id}/cancel", operation_id="cancelBooking")
def cancel_booking(view: Own, db: DbSession) -> BookingOut:
    core.cancel(db, view, utcnow())
    return booking_out(db, view.booking, view.side)


@router.post("/counselling/bookings/{booking_id}/join", operation_id="joinCall")
def join_call(view: Own, db: DbSession) -> JoinOut:
    """Only inside the window: 10 minutes before the start to 15 after the end (§7.2)."""
    grant = outcomes.join(db, view, utcnow())
    _audit_counsellor(db, view, "join")
    return JoinOut(url=grant.url, token=grant.token, expires_at=grant.expires_at)


@router.post("/counselling/bookings/{booking_id}/report-problem", operation_id="reportProblem")
def report_problem(body: ProblemRequest, view: Own, db: DbSession) -> BookingOut:
    outcomes.report_problem(db, view, body.text, utcnow())
    return booking_out(db, view.booking, view.side)


@router.post("/counselling/bookings/{booking_id}/correct", operation_id="correctOutcome")
def correct_outcome(body: CorrectRequest, view: Own, db: DbSession) -> BookingOut:
    outcomes.correct(db, view, BookingState(body.outcome), utcnow())
    _audit_counsellor(db, view, "write")
    return booking_out(db, view.booking, view.side)


@router.get("/counselling/bookings/{booking_id}/brief", operation_id="getSessionBrief")
def get_brief(view: Own, db: DbSession) -> SessionBriefOut:
    brief = SessionBriefOut.model_validate(record.read_brief(db, view, utcnow()))
    brief.ai_available = llm.is_configured()
    return brief


@router.post(
    "/counselling/bookings/{booking_id}/brief/chat",
    operation_id="askSessionBrief",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}, "description": "The streamed reply"}},
)
def ask_session_brief(body: BriefChatRequest, view: Own, db: DbSession) -> StreamingResponse:
    """Shohojatri AI over the shared brief (§6.1): the counsellor's own reach and no more, and
    nothing kept. Streams like the results chat: `delta` events, then `done` or `error`."""
    brief = record.read_brief(db, view, utcnow(), via_ai=True)
    try:
        deltas = llm.stream_text(
            brief_ai.prompt(),
            brief_ai.context(brief, view.booking.reason_text, body.locale),
            brief_ai.history([(t.role, t.content) for t in body.history], body.message),
            db=db,
            user_id=view.user.id,
        )
    except llm.LLMNotConfiguredError as exc:
        raise ApiError(503, "ai_not_configured") from exc
    except llm.LLMQuotaExceededError as exc:
        raise ApiError(429, "ai_quota_exceeded") from exc
    except llm.LLMError as exc:
        raise ApiError(502, "ai_unavailable") from exc

    def events() -> Iterator[str]:
        replied = False
        try:
            for text in deltas:
                replied = replied or bool(text.strip())
                yield sse_event("delta", {"text": text})
        except llm.LLMError:
            yield sse_event("error", {"message_key": "errors.ai_unavailable"})
            return
        if not replied:
            yield sse_event("error", {"message_key": "errors.ai_unavailable"})
            return
        yield sse_event("done", {})

    return StreamingResponse(events(), media_type="text/event-stream", headers=SSE_HEADERS)


@router.put("/counselling/bookings/{booking_id}/note", operation_id="saveSessionNote")
def save_note(body: NoteRequest, view: Own, db: DbSession) -> BookingOut:
    record.save_note(db, view, body.text, utcnow())
    return booking_out(db, view.booking, view.side)


@router.post(
    "/counselling/bookings/{booking_id}/note/add-to-timeline", operation_id="addNoteToTimeline"
)
def add_note_to_timeline(body: AddToTimelineRequest, view: Own, db: DbSession) -> TimelineAdded:
    log = record.add_to_timeline(db, view, body.visibility, utcnow())
    return TimelineAdded(log_id=log.id)


@router.get("/counselling/credits", operation_id="listCredits")
def list_credits(parent: CounsellingParent, db: DbSession) -> list[CreditOut]:
    rows = db.scalars(
        select(BookingCredit)
        .where(BookingCredit.parent_id == parent.id)
        .order_by(BookingCredit.created_at.desc())
    )
    return [
        CreditOut(
            id=c.id,
            amount=f"{c.amount:.2f}",
            state=c.state,
            booking_id=c.booking_id,
            created_at=c.created_at,
        )
        for c in rows
    ]


# --- the counsellor's own settings (§2) -------------------------------------------------------


def _profile_out(user: User, profile: CounsellorProfile) -> CounsellorProfileOut:
    return CounsellorProfileOut(
        fee_bdt=profile.fee_bdt,
        session_minutes=profile.session_minutes,
        languages=profile.languages,
        active=profile.active,
        name=user.name,
        registration_no=user.registration_no,
    )


def check_fee(fee_bdt: int) -> None:
    """A paid session is at least the ৳10 that is credited against it."""
    if 0 < fee_bdt < core.CHARGE_TAKA:
        raise ApiError(422, "counsellor_fee_too_low", detail={"field": "fee_bdt"})


@router.get("/counselling/me/profile", operation_id="getCounsellorProfile")
def get_profile(user: Counsellor, db: DbSession) -> CounsellorProfileOut:
    profile = core.profile_of(db, user)
    db.commit()
    return _profile_out(user, profile)


@router.put("/counselling/me/profile", operation_id="updateCounsellorProfile")
def update_profile(
    body: UpdateCounsellorProfile, user: Counsellor, db: DbSession
) -> CounsellorProfileOut:
    """Booked sessions keep the fee and length they were booked with."""
    check_fee(body.fee_bdt)
    profile = core.profile_of(db, user)
    profile.fee_bdt = body.fee_bdt
    profile.session_minutes = body.session_minutes
    profile.languages = [locale.value for locale in body.languages]
    profile.active = body.active
    db.commit()
    return _profile_out(user, profile)


def _blocks_out(db: Session, user: User) -> list[AvailabilityBlock]:
    return [
        AvailabilityBlock(weekday=b.weekday, start=b.start, end=b.end)
        for b in core.blocks_of(db, user.id)
    ]


@router.get("/counselling/me/availability", operation_id="getAvailability")
def get_availability(user: Counsellor, db: DbSession) -> list[AvailabilityBlock]:
    return _blocks_out(db, user)


@router.put("/counselling/me/availability", operation_id="setAvailability")
def set_availability(
    body: list[AvailabilityBlock], user: Counsellor, db: DbSession
) -> list[AvailabilityBlock]:
    """Replaces the weekly schedule. Existing bookings are kept; only new slots change."""
    if len(body) > BLOCKS_MAX:
        raise ApiError(422, "availability_invalid", detail={"problems": ["too_many"]})
    blocks = [
        Block(b.weekday, b.start.replace(tzinfo=None), b.end.replace(tzinfo=None)) for b in body
    ]
    problems = block_problems(blocks)
    if problems:
        raise ApiError(422, "availability_invalid", detail={"problems": problems})
    db.execute(
        delete(CounsellorAvailability).where(CounsellorAvailability.counsellor_id == user.id)
    )
    for block in blocks:
        db.add(
            CounsellorAvailability(
                counsellor_id=user.id,
                weekday=block.weekday,
                start_local=block.start,
                end_local=block.end,
            )
        )
    db.commit()
    return _blocks_out(db, user)


def _time_off_out(db: Session, user: User) -> list[TimeOffOut]:
    rows = db.scalars(
        select(CounsellorTimeOff)
        .where(CounsellorTimeOff.counsellor_id == user.id)
        .order_by(CounsellorTimeOff.starts_at)
    )
    return [TimeOffOut(id=r.id, starts_at=r.starts_at, ends_at=r.ends_at) for r in rows]


@router.get("/counselling/me/time-off", operation_id="getTimeOff")
def get_time_off(user: Counsellor, db: DbSession) -> list[TimeOffOut]:
    return _time_off_out(db, user)


@router.put("/counselling/me/time-off", operation_id="setTimeOff")
def set_time_off(body: list[TimeOffIn], user: Counsellor, db: DbSession) -> list[TimeOffOut]:
    """Replaces the list. Past ranges are dropped; booked sessions inside a new range stay
    booked until the counsellor cancels them."""
    now = utcnow()
    if len(body) > TIME_OFF_MAX:
        raise ApiError(422, "time_off_invalid", detail={"problems": ["too_many"]})
    for item in body:
        if item.starts_at.tzinfo is None or item.ends_at.tzinfo is None:
            raise ApiError(422, "time_off_invalid", detail={"problems": ["timezone"]})
        if item.ends_at <= item.starts_at:
            raise ApiError(422, "time_off_invalid", detail={"problems": ["order"]})
        if item.starts_at > now + HORIZON + timedelta(days=365):
            raise ApiError(422, "time_off_invalid", detail={"problems": ["too_far"]})
    db.execute(delete(CounsellorTimeOff).where(CounsellorTimeOff.counsellor_id == user.id))
    for item in body:
        if item.ends_at > now:
            db.add(
                CounsellorTimeOff(
                    counsellor_id=user.id, starts_at=item.starts_at, ends_at=item.ends_at
                )
            )
    db.commit()
    return _time_off_out(db, user)


# --- LiveKit's webhook (§7.4) -----------------------------------------------------------------


@router.post("/calls/webhook", operation_id="callsWebhook")
async def calls_webhook(request: Request, db: DbSession) -> OkResponse:
    """Who joined and left, signed by LiveKit with the API secret. Unsigned, forged or
    tampered calls are refused; a repeated event is recorded once."""
    if not core.enabled():
        raise ApiError(404, "not_found")
    body = await request.body()
    try:
        event = calls.verify_webhook(body, request.headers.get("authorization"))
    except calls.WebhookRejectedError as exc:
        raise ApiError(401, "webhook_rejected") from exc
    outcomes.record_webhook(db, event)
    return OkResponse()
