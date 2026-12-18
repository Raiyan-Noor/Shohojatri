"""The doctor's side of a screening: the shared queue, the workspace, the verdict and the
signature (SCREENING_SPEC §8, API §10).

Nothing here goes through `authorize()`. A panel reviewer has no `AccessGrant`, so every
`/children/{child_id}` route keeps 404-ing for them with no code change; what they can reach is
exactly the handlers below. See `app/core/reviews.py` for why that is the stronger guarantee.
"""

from datetime import timedelta

from fastapi import APIRouter
from sqlalchemy import func, select

from app.core import audit, clips, reviews
from app.core.config import get_settings
from app.core.deps import AdminUser, CurrentUser, DbSession
from app.core.errors import ApiError
from app.core.notifications import notify
from app.core.report_builder import build_clinical_report, next_steps_out, signed_by
from app.core.reviews import (
    ClaimedReview,
    EditableReview,
    PanelReviewer,
    claim_expired,
)
from app.models import (
    Child,
    NotificationKind,
    ReviewDecision,
    Role,
    Screening,
    ScreeningReview,
    ScreeningStatus,
    User,
)
from app.models.base import utcnow
from app.schemas.reviews import (
    ApproveRequest,
    ClipChapter,
    NextStep,
    PanelStats,
    QueueItem,
    RetakeRequest,
    ReviewChild,
    ReviewClip,
    ReviewClipsOut,
    ReviewDraftOut,
    SaveDraftRequest,
    WithdrawRequest,
)
from app.schemas.users import OkResponse
from app.storage import client as storage

router = APIRouter(tags=["reviews"])


@router.get("/reviews/queue", operation_id="listReviewQueue")
def list_queue(reviewer: PanelReviewer, db: DbSession) -> list[QueueItem]:
    """Oldest first, so nobody waits behind a later submission."""
    return [_queue_item(db, row) for row in reviews.queue_rows(db)]


@router.get("/reviews/mine", operation_id="listMyReviews")
def list_mine(reviewer: PanelReviewer, db: DbSession) -> list[QueueItem]:
    rows = db.scalars(
        select(ScreeningReview)
        .where(ScreeningReview.reviewer_id == reviewer.id, ScreeningReview.released_at.is_(None))
        .order_by(ScreeningReview.decided_at.is_(None).desc(), ScreeningReview.submitted_at)
    )
    return [_queue_item(db, row) for row in rows]


@router.post("/reviews/{review_id}/claim", operation_id="claimReview")
def claim_review(review_id: int, reviewer: PanelReviewer, db: DbSession) -> ReviewDraftOut:
    review = db.get(ScreeningReview, review_id)
    screening = db.get(Screening, review.screening_id) if review else None
    child = db.get(Child, screening.child_id) if screening else None
    if review is None or screening is None or child is None or child.deleted_at is not None:
        raise ApiError(404, "not_found")
    if review.reviewer_id == reviewer.id and review.released_at is None:
        return _draft_out(review, screening, child)
    review = reviews.claim(db, review, screening, reviewer)
    if screening.status is ScreeningStatus.submitted:
        screening.status = ScreeningStatus.in_review
    audit.record(db, reviewer.id, child.id, "claim", f"screening_review:{review.id}")
    db.commit()
    return _draft_out(review, screening, child)


@router.post("/reviews/{review_id}/release", operation_id="releaseReview")
def release_review(access: ClaimedReview, db: DbSession) -> OkResponse:
    """Hands it back to the queue. The ex-reviewer loses the draft and the video immediately;
    the audit rows stay."""
    if access.review.is_decided:
        raise ApiError(409, "review_decided")
    reviews.release(db, access.review, access.screening)
    access.screening.status = ScreeningStatus.submitted
    audit.record(
        db, access.reviewer.id, access.child.id, "release", f"screening_review:{access.review.id}"
    )
    db.commit()
    return OkResponse()


@router.get("/reviews/{review_id}", operation_id="getReviewDraft")
def get_review(access: ClaimedReview) -> ReviewDraftOut:
    return _draft_out(access.review, access.screening, access.child)


@router.get("/reviews/{review_id}/clips", operation_id="listReviewClips")
def list_clips(access: ClaimedReview) -> ReviewClipsOut:
    """The games' videos, for the claiming reviewer only (SCREENING_SPEC §4.10). Each URL is a
    presigned GET that expires in half an hour; asking again is audited again, like every read
    through `ClaimedReview`. Releasing the claim stops new URLs at once."""
    screening = access.screening
    store = storage.get_store()
    consented = clips.has_video_consent(screening)
    if store is None or not consented:
        return ReviewClipsOut(video_consent=consented, expires_at=None, clips=[])
    tasks = {row.task: row for row in screening.tasks}
    out = []
    for clip in screening.clips:
        task = tasks.get(clip.task)
        if clip.uploaded_at is None or task is None:
            continue
        out.append(
            ReviewClip(
                task=clip.task,
                variant=task.variant,
                content_type=clip.content_type,
                duration_ms=clip.duration_ms,
                url=store.download_url(clip.object_key, expires=clips.PLAY_URL_SECONDS),
                chapters=_chapters((task.payload_json or {}).get("markers") or [], clip.offset_ms),
            )
        )
    return ReviewClipsOut(
        video_consent=True,
        expires_at=utcnow() + timedelta(seconds=clips.PLAY_URL_SECONDS),
        clips=out,
    )


@router.put("/reviews/{review_id}/draft", operation_id="saveReviewDraft")
def save_draft(body: SaveDraftRequest, access: EditableReview, db: DbSession) -> ReviewDraftOut:
    """Autosave. Nothing is validated as final here — `approve` does that."""
    review = access.review
    fields = body.model_dump(exclude_unset=True)
    if "next_steps" in fields:
        review.next_steps_json = _steps_json(body.next_steps or [])
        del fields["next_steps"]
    for name, value in fields.items():
        setattr(review, name, value)
    review.draft_saved_at = utcnow()
    db.commit()
    return _draft_out(review, access.screening, access.child)


@router.post("/reviews/{review_id}/approve", operation_id="approveReview")
def approve_review(body: ApproveRequest, access: EditableReview, db: DbSession) -> ReviewDraftOut:
    """One transaction: write the review, snapshot who signed it, approve the screening and
    notify the parent."""
    review, screening, child = access.review, access.screening, access.child
    if not _has_step(body.next_steps):
        raise ApiError(422, "validation_error", detail={"fields": [{"loc": ["next_steps"]}]})
    now = utcnow()
    review.decision = ReviewDecision.approved
    review.decided_at = now
    review.confirmed_class = body.confirmed_class
    review.narrative = body.narrative
    review.narrative_locale = body.narrative_locale
    review.strengths_text = body.strengths_text or None
    review.next_steps_json = _steps_json(body.next_steps)
    review.clinical_note = body.clinical_note or None
    review.retake_json = None
    # Snapshotted now, so the report keeps naming the right doctor with the right registration
    # number however their account changes afterwards.
    review.signer_name = access.reviewer.name
    review.signer_registration_no = access.reviewer.registration_no
    review.signer_specialty = access.reviewer.specialty
    review.signer_organisation = access.reviewer.organisation
    screening.status = ScreeningStatus.approved
    screening.approved_at = now
    notify(
        db,
        child.parent_id,
        NotificationKind.screening_approved,
        child_id=child.id,
        child_name=child.name,
        screening_id=screening.id,
        doctor_name=access.reviewer.name,
    )
    audit.record(db, access.reviewer.id, child.id, "approve", f"screening_review:{review.id}")
    db.commit()
    return _draft_out(review, screening, child)


@router.post("/reviews/{review_id}/retake", operation_id="requestRetake")
def request_retake(body: RetakeRequest, access: EditableReview, db: DbSession) -> ReviewDraftOut:
    """The doctor couldn't tell from the measurements they were sent, and wants the activities
    done again."""
    review, screening, child = access.review, access.screening, access.child
    now = utcnow()
    review.decision = ReviewDecision.retake
    review.decided_at = now
    review.retake_json = {"tasks": list(body.tasks), "reason": body.reason}
    review.clinical_note = body.clinical_note or None
    screening.status = ScreeningStatus.retake_requested
    notify(
        db,
        child.parent_id,
        NotificationKind.screening_retake_requested,
        child_id=child.id,
        child_name=child.name,
        screening_id=screening.id,
        doctor_name=access.reviewer.name,
        tasks=list(body.tasks),
    )
    audit.record(db, access.reviewer.id, child.id, "retake", f"screening_review:{review.id}")
    db.commit()
    return _draft_out(review, screening, child)


@router.post("/reviews/{review_id}/withdraw", operation_id="withdrawReview")
def withdraw_review(
    review_id: int, body: WithdrawRequest, user: CurrentUser, db: DbSession
) -> OkResponse:
    """The signing doctor or an admin takes the report back. A parent must see a withdrawal,
    never a silently changed report: the screening returns to `in_review` and every surface
    says who withdrew it and why. A fresh attempt goes into the shared queue, so "a new review
    is in progress" is true: without one the screening sat in no doctor's queue."""
    review = db.get(ScreeningReview, review_id)
    if review is None or not review.is_signed:
        raise ApiError(404, "not_found")
    is_signer = user.is_panel_reviewer and review.reviewer_id == user.id
    if not (is_signer or user.role is Role.admin):
        raise ApiError(404, "not_found")
    if review.revoked_at is not None:
        # Already withdrawn (a double tap): its new attempt is already queued.
        return OkResponse()
    review.revoked_at = utcnow()
    review.revoked_reason = body.reason
    screening = db.get(Screening, review.screening_id)
    if screening is not None:
        screening.status = ScreeningStatus.in_review
        screening.approved_at = None
        reviews.open_review(db, screening)
        audit.record(db, user.id, screening.child_id, "revoke", f"screening_review:{review.id}")
    db.commit()
    return OkResponse()


@router.get("/admin/panel", operation_id="getPanelStats")
def panel_stats(_: AdminUser, db: DbSession) -> PanelStats:
    queue = reviews.queue_rows(db)
    in_review = db.scalar(
        select(func.count())
        .select_from(ScreeningReview)
        .where(
            ScreeningReview.decided_at.is_(None),
            ScreeningReview.released_at.is_(None),
            ScreeningReview.reviewer_id.is_not(None),
        )
    )
    now = utcnow()
    oldest = min((row.submitted_at for row in queue), default=None)
    return PanelStats(
        queued=len(queue),
        in_review=int(in_review or 0),
        oldest_wait_days=(now - oldest).days if oldest else None,
        reviewers=[_reviewer_out(db, user) for user in reviews.panel_reviewers(db)],
    )


# --- helpers ----------------------------------------------------------------------------------


def _reviewer_out(db: DbSession, user: User) -> object:
    from app.schemas.reviews import PanelReviewerOut

    claimed = db.scalar(
        select(func.count())
        .select_from(ScreeningReview)
        .where(ScreeningReview.reviewer_id == user.id, ScreeningReview.decided_at.is_(None))
    )
    approved = db.scalar(
        select(func.count())
        .select_from(ScreeningReview)
        .where(
            ScreeningReview.reviewer_id == user.id,
            ScreeningReview.decision == ReviewDecision.approved,
        )
    )
    return PanelReviewerOut(
        id=user.id,
        name=user.name,
        specialty=user.specialty,
        organisation=user.organisation,
        registration_no=user.registration_no,
        panel_reviewer_since=user.panel_reviewer_since,
        is_active=user.is_active,
        claimed=int(claimed or 0),
        approved=int(approved or 0),
    )


CHAPTER_TYPES = {"prompt", "cue", "response_window", "stimulus", "something_wrong"}


def _chapters(markers: list[dict[str, object]], offset_ms: int) -> list[ClipChapter]:
    """The task's own markers, moved onto the video's clock. They are what the scorer measured
    from, so jumping to one shows the doctor the moment behind a number."""
    out = []
    for marker in markers:
        if marker.get("type") not in CHAPTER_TYPES:
            continue
        at = max(0.0, (float(marker["t"]) - offset_ms) / 1000)  # type: ignore[arg-type]
        side = marker.get("side") or marker.get("social_side")
        out.append(
            ClipChapter.model_validate(
                {
                    "at": round(at, 1),
                    "type": marker["type"],
                    "trial": marker.get("trial"),
                    "side": side,
                    "action": marker.get("action"),
                    "attempt": marker.get("attempt"),
                }
            )
        )
    return out


def _steps_json(steps: list[NextStep]) -> list[dict[str, str]]:
    rows = []
    for step in steps:
        if step.key:
            rows.append({"key": step.key})
        elif step.text:
            rows.append({"text": step.text})
    return rows


def _has_step(steps: list[NextStep]) -> bool:
    return any(step.key or step.text for step in steps)


def _queue_item(db: DbSession, review: ScreeningReview) -> QueueItem:
    """Queue metadata only: no child name, and no AI class. Showing the class would let
    reviewers cherry-pick the easy cases, and it is child data."""
    screening = db.get(Screening, review.screening_id)
    assert screening is not None
    return QueueItem(
        id=review.id,
        screening_id=screening.id,
        attempt=review.attempt,
        submitted_at=review.submitted_at,
        waiting_days=(utcnow() - review.submitted_at).days,
        age_months=screening.age_months,
        locale=screening.locale,
        is_demo=screening.is_demo,
        tasks=sum(1 for t in screening.tasks if t.payload_json is not None),
        claimed=review.reviewer_id is not None and not claim_expired(review),
    )


def _draft_out(review: ScreeningReview, screening: Screening, child: Child) -> ReviewDraftOut:
    hours = get_settings().review_claim_hours
    return ReviewDraftOut(
        id=review.id,
        screening_id=screening.id,
        attempt=review.attempt,
        status=screening.status.value,
        submitted_at=review.submitted_at,
        claimed_at=review.claimed_at,
        claim_expires_at=(
            review.claimed_at + timedelta(hours=hours)
            if review.claimed_at and not review.is_decided
            else None
        ),
        decision=review.decision,
        decided_at=review.decided_at,
        child=ReviewChild(name=child.name, dob=child.dob, sex=child.sex),
        confirmed_class=review.confirmed_class,
        narrative=review.narrative,
        narrative_locale=review.narrative_locale,
        strengths_text=review.strengths_text,
        next_steps=[NextStep(**step.model_dump()) for step in next_steps_out(review)],
        clinical_note=review.clinical_note,
        draft_saved_at=review.draft_saved_at,
        ai_score=review.ai_score,
        ai_class=review.ai_class,
        signed_by=signed_by(review),
        report=build_clinical_report(screening, child, review),
    )
