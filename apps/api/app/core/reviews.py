"""Panel-review access (SCREENING_SPEC §8), shaped like `core/screenings.py`.

A panel reviewer has no `AccessGrant`, so `resolve_access` keeps returning None for them and
**every existing `/children/{child_id}` route goes on 404-ing with no code change at all**. The
reviewer's reach is bounded structurally by which routes opt in to the dependencies below,
rather than by a permission-table cell being correct.

What authorises them is the parent's explicit submit-time consent
(`Screening.review_consent_at`), it expires when the claim does, and it is visible to the parent
in the child's activity feed — because, exactly like `authorize()`, these dependencies write an
`audit_log` row and commit it (CLAUDE.md §9).
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated

from fastapi import Depends
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import get_settings
from app.core.deps import CurrentUser, DbSession
from app.core.errors import ApiError
from app.core.permissions import Need
from app.models import Child, Screening, ScreeningReview, User
from app.models.base import utcnow


def require_panel_reviewer(user: CurrentUser) -> User:
    """404, not 403: someone who isn't on the panel must not learn the queue exists."""
    if not user.is_panel_reviewer:
        raise ApiError(404, "not_found")
    return user


PanelReviewer = Annotated[User, Depends(require_panel_reviewer)]


def claim_expired(review: ScreeningReview, *, now: object = None) -> bool:
    """A reviewer who claims a screening and vanishes must not block a parent forever."""
    if review.claimed_at is None or review.is_decided:
        return False
    hours = get_settings().review_claim_hours
    return review.claimed_at + timedelta(hours=hours) <= (now or utcnow())


def is_free(review: ScreeningReview) -> bool:
    """In the shared queue: the live attempt, and either unclaimed or claimed and gone stale."""
    if review.is_decided or review.released_at is not None:
        return False
    return review.reviewer_id is None or claim_expired(review)


def open_review(db: Session, screening: Screening) -> ScreeningReview:
    """The current attempt, or a new one. Attempts are append-only so a signature binds to a
    row that is never mutated after signing."""
    attempt = max((r.attempt for r in screening.reviews), default=0) + 1
    result = screening.result_json or {}
    review = ScreeningReview(
        screening_id=screening.id,
        attempt=attempt,
        submitted_at=utcnow(),
        ai_score=result.get("score"),
        ai_class=result.get("risk_class"),
        ai_scoring_version=screening.scoring_version,
    )
    db.add(review)
    return review


def latest_review(screening: Screening) -> ScreeningReview | None:
    return max(screening.reviews, key=lambda r: r.attempt, default=None)


def approved_review(screening: Screening) -> ScreeningReview | None:
    """The signed review the parent's report is rendered from, if there is one."""
    signed = [r for r in screening.reviews if r.is_signed]
    return max(signed, key=lambda r: r.attempt, default=None)


def release(db: Session, review: ScreeningReview, screening: Screening) -> ScreeningReview:
    """Hands a claimed attempt back. The draft stays on the old row for the record; a fresh
    attempt goes into the queue, and the ex-reviewer loses the video and draft immediately."""
    review.released_at = utcnow()
    return open_review(db, screening)


def claim(
    db: Session, review: ScreeningReview, screening: Screening, user: User
) -> ScreeningReview:
    """Atomic: `WEB_CONCURRENCY: 2` means two workers with no shared state, so an in-process
    lock would be wrong. Correct on Postgres without SELECT FOR UPDATE, fine on SQLite.

    A stale claim is stolen rather than taken over: the old attempt is released (keeping its
    half-written draft for the record) and a fresh one is claimed.
    """
    if review.is_decided or review.released_at is not None:
        raise ApiError(409, "review_already_claimed")
    if review.reviewer_id is not None:
        if not claim_expired(review):
            raise ApiError(409, "review_already_claimed")
        review = release(db, review, screening)
        db.flush()
    updated = db.execute(
        update(ScreeningReview)
        .where(
            ScreeningReview.id == review.id,
            ScreeningReview.decided_at.is_(None),
            ScreeningReview.released_at.is_(None),
            ScreeningReview.reviewer_id.is_(None),
        )
        .values(reviewer_id=user.id, claimed_at=utcnow())
    )
    if updated.rowcount == 0:
        raise ApiError(409, "review_already_claimed")
    db.commit()
    db.refresh(review)
    return review


@dataclass(frozen=True)
class ReviewAccess:
    review: ScreeningReview
    screening: Screening
    child: Child
    reviewer: User


def _review_access(*, write: bool) -> Callable[..., ReviewAccess]:
    need = Need.write_screening_review if write else Need.read_screening_review

    def dependency(review_id: int, user: PanelReviewer, db: DbSession) -> ReviewAccess:
        review = db.get(ScreeningReview, review_id)
        if review is None:
            raise ApiError(404, "not_found")
        screening = db.get(Screening, review.screening_id)
        child = db.get(Child, screening.child_id) if screening else None
        if screening is None or child is None or child.deleted_at is not None:
            raise ApiError(404, "not_found")
        if review.reviewer_id != user.id:
            # Unclaimed → 404 (there is nothing here for you). Held by someone else → 409, so
            # the UI can say "Dr X is reviewing this" instead of pretending it doesn't exist.
            if review.reviewer_id is None or claim_expired(review):
                raise ApiError(404, "not_found")
            raise ApiError(409, "review_claimed_by_other")
        if review.released_at is not None:
            raise ApiError(409, "review_withdrawn")
        if write and review.is_decided:
            raise ApiError(409, "review_decided")
        # Committed now, as `authorize()` does, so read-only endpoints are audited too.
        audit.record(db, user.id, child.id, need.verb, f"screening_review:{review.id}")
        db.commit()
        return ReviewAccess(review, screening, child, user)

    return dependency


ClaimedReview = Annotated[ReviewAccess, Depends(_review_access(write=False))]
EditableReview = Annotated[ReviewAccess, Depends(_review_access(write=True))]


def queue_rows(db: Session) -> list[ScreeningReview]:
    """The shared queue, oldest first. Includes claims that have gone stale."""
    rows = db.scalars(
        select(ScreeningReview)
        .where(ScreeningReview.decided_at.is_(None), ScreeningReview.released_at.is_(None))
        .order_by(ScreeningReview.submitted_at, ScreeningReview.id)
    )
    return [row for row in rows if is_free(row)]


def panel_reviewers(db: Session) -> list[User]:
    return list(
        db.scalars(
            select(User)
            .where(User.panel_reviewer_since.is_not(None), User.is_active)
            .order_by(User.panel_reviewer_since)
        )
    )
