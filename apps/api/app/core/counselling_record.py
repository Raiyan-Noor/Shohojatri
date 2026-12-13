"""What a counsellor may read about the child, and what reaches the record afterwards
(COUNSELLING_SPEC §6, §9).

The **session brief** is a snapshot taken when the booking confirms, and only if the parent
ticked "share a brief". It carries the signed screening's class and the reviewer's own words —
never the AI draft or its score (CLAUDE.md rule 2) — and every read is audit-logged against
the child, so the parent sees it in the activity feed.

The **session note** is the counsellor's own text. It is not part of the child's record until
the parent adds it to the timeline; from then on it is a log like any other, which the
companion chat can cite.
"""

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.snapshot import characteristics_by_section, diagnosis_text, latest_characteristics
from app.core import audit
from app.core.counselling import BookingView
from app.core.dates import age_in_months, today_bd
from app.core.errors import ApiError
from app.core.notifications import notify
from app.models import (
    BookingState,
    CallSide,
    Child,
    CounsellingBooking,
    CounsellingNote,
    Goal,
    GoalStatus,
    Log,
    LogType,
    LogVisibility,
    NotificationKind,
    Role,
    Screening,
    ScreeningReview,
    User,
)

BRIEF_AFTER_END = timedelta(hours=24)
NOTE_EDIT_WINDOW = timedelta(days=7)
NOTE_MAX = 4000

# A brief is readable for a session that is going ahead or has happened — not a cancelled one.
_BRIEF_STATES = frozenset(
    {
        BookingState.confirmed,
        BookingState.completed,
        BookingState.interrupted,
        BookingState.no_show_parent,
        BookingState.no_show_counsellor,
    }
)
# A note needs a session to be about.
_NOTE_STATES = frozenset(
    {
        BookingState.confirmed,
        BookingState.completed,
        BookingState.interrupted,
        BookingState.no_show_parent,
    }
)


# --- the brief (§6) ---------------------------------------------------------------------------


def _signed_screening(db: Session, child_id: int) -> dict[str, Any] | None:
    """The latest signed result: the doctor's class and words, and who signed. No score."""
    reviews = db.scalars(
        select(ScreeningReview)
        .join(Screening, Screening.id == ScreeningReview.screening_id)
        .where(Screening.child_id == child_id)
        .order_by(ScreeningReview.decided_at.desc())
    )
    review = next((r for r in reviews if r.is_signed), None)
    if review is None or review.decided_at is None or review.confirmed_class is None:
        return None
    return {
        "confirmed_class": review.confirmed_class.value,
        "narrative": review.narrative,
        "narrative_locale": review.narrative_locale.value if review.narrative_locale else None,
        "strengths_text": review.strengths_text,
        "signer_name": review.signer_name,
        "signer_registration_no": review.signer_registration_no,
        "signer_specialty": review.signer_specialty,
        "signer_organisation": review.signer_organisation,
        "signed_at": review.decided_at.isoformat(),
    }


def build_brief(db: Session, booking: CounsellingBooking) -> dict[str, Any]:
    """The snapshot the parent agreed to share (§6). Everything the parent sees in the record,
    minus timeline entries, plus the signed screening result."""
    child = db.get(Child, booking.child_id)
    assert child is not None
    row = latest_characteristics(db, child.id)
    sections = characteristics_by_section(row, show_medicines=True) if row else []
    goals = db.scalars(
        select(Goal)
        .where(Goal.child_id == child.id, Goal.status == GoalStatus.active)
        .order_by(Goal.id)
    )
    return {
        "child": {
            "name": child.name,
            "age_months": age_in_months(child.dob, today_bd()),
            "sex": child.sex.value if child.sex else None,
        },
        "diagnosis": diagnosis_text(child.diagnosis_json) if child.diagnosis_json else None,
        "characteristics": [
            {"id": s.id, "title_bn": s.title_bn, "title_en": s.title_en, "answers": answers}
            for s, answers in sections
        ],
        "goals": [{"title": g.title, "domain": g.domain} for g in goals],
        "screening": _signed_screening(db, child.id),
    }


def read_brief(
    db: Session, view: BookingView, now: datetime, *, via_ai: bool = False
) -> dict[str, Any]:
    """The counsellor's read, directly or through Shohojatri AI (§6.1), which reaches exactly
    what this does. Audited and committed before anything is returned (CLAUDE.md §9)."""
    booking = view.booking
    if view.side is not CallSide.counsellor:
        raise ApiError(404, "not_found")
    readable = (
        booking.share_brief
        and booking.brief_json is not None
        and booking.state in _BRIEF_STATES
        and now <= booking.ends_at + BRIEF_AFTER_END
    )
    if not readable:
        raise ApiError(404, "not_found")
    action, kind = ("use", "session_brief_ai") if via_ai else ("read", "session_brief")
    audit.record(db, view.user.id, booking.child_id, action, f"{kind}:{booking.id}")
    db.commit()
    return booking.brief_json or {}


# --- the note (§9) ----------------------------------------------------------------------------


def note_of(db: Session, booking: CounsellingBooking) -> CounsellingNote | None:
    return db.get(CounsellingNote, booking.id)


def note_editable_until(note: CounsellingNote) -> datetime:
    return note.created_at + NOTE_EDIT_WINDOW


def save_note(db: Session, view: BookingView, text: str, now: datetime) -> CounsellingNote:
    """Written or edited by the counsellor, in their own words. Commits."""
    booking = view.booking
    if view.side is not CallSide.counsellor:
        raise ApiError(403, "forbidden")
    if booking.state not in _NOTE_STATES or now < booking.starts_at:
        raise ApiError(409, "note_not_open")
    text = text.strip()
    if not text:
        raise ApiError(422, "note_empty", detail={"field": "text"})
    note = note_of(db, booking)
    author = view.user
    if note is None:
        note = CounsellingNote(booking_id=booking.id, created_at=now, text=text, author_name="")
        db.add(note)
        notify(
            db,
            booking.parent_id,
            NotificationKind.counselling_note_ready,
            booking_id=booking.id,
            counsellor_name=author.name,
        )
    elif note.timeline_log_id is not None:
        # The parent made it part of the record; the record is append-only.
        raise ApiError(409, "note_in_record")
    elif now > note_editable_until(note):
        raise ApiError(409, "note_locked")
    note.text = text[:NOTE_MAX]
    note.author_id = author.id
    # Snapshotted like a signed review's signer (SCREENING_SPEC §7.5).
    note.author_name = author.name
    note.author_registration_no = author.registration_no
    note.author_specialty = author.specialty
    note.author_organisation = author.organisation
    note.updated_at = now
    audit.record(db, author.id, booking.child_id, "write", f"session_note:{booking.id}")
    db.commit()
    return note


def add_to_timeline(
    db: Session, view: BookingView, visibility: LogVisibility, now: datetime
) -> Log:
    """The parent's choice: the note becomes a timeline entry authored by the counsellor, which
    the context engine and chat then use like any other. Commits."""
    booking = view.booking
    if view.side is not CallSide.parent:
        raise ApiError(403, "forbidden")
    note = note_of(db, booking)
    if note is None:
        raise ApiError(404, "not_found")
    if note.timeline_log_id is not None:
        raise ApiError(409, "note_in_record")
    counsellor = db.get(User, booking.counsellor_id)
    log = Log(
        child_id=booking.child_id,
        author_id=booking.counsellor_id,
        author_role=counsellor.role if counsellor else Role.specialist,
        type=LogType.counselling_note,
        occurred_at=booking.starts_at,
        domains=[],
        ratings_json={},
        text=note.text,
        visibility=visibility,
        created_at=now,
    )
    db.add(log)
    db.flush()
    note.timeline_log_id = log.id
    db.commit()
    return log
