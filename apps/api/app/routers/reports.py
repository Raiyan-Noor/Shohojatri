"""Screening reports, share links and public signature verification (SCREENING_SPEC §7, §7.5,
API §10).

`?audience=` is gone. Three renderings, three endpoints, three response models — because a
query parameter that decides whether a 0-100 score is in the payload is one defaulted argument
away from putting it in front of a parent.
"""

import hashlib
import secrets
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Path, status
from sqlalchemy import select

from app.core.deps import CurrentUser, DbSession
from app.core.errors import ApiError
from app.core.permissions import Holder, Need, authorize
from app.core.report_builder import (
    build_clinical_report,
    build_parent_report,
    build_referral_sheet,
)
from app.core.reviews import approved_review
from app.core.screenings import ScreeningReader, ScreeningWriter, require_approved
from app.models import Child, ReportShare, Screening, ScreeningReview
from app.models.base import utcnow
from app.schemas.reports import (
    ClinicalReportOut,
    CreateShareRequest,
    ParentReportOut,
    ReferralSheetOut,
    ShareCreated,
    SharedReportOut,
    ShareOut,
)

router = APIRouter(tags=["reports"])


def _signed(screening: Screening) -> ScreeningReview:
    require_approved(screening)
    review = approved_review(screening)
    if review is None:
        raise ApiError(409, "screening_not_approved", detail={"status": screening.status.value})
    return review


@router.get("/screenings/{screening_id}/report", operation_id="getParentReport")
def get_parent_report(reader: ScreeningReader) -> ParentReportOut:
    """The doctor's signed conclusion. No score — the model has no field for one."""
    return build_parent_report(reader.screening, reader.access.child, _signed(reader.screening))


@router.get("/screenings/{screening_id}/referral", operation_id="getReferralSheet")
def get_referral_sheet(reader: ScreeningReader) -> ReferralSheetOut:
    """ "Take this to your doctor." Everything a clinician needs on paper — the verdict, the
    answer table, the capture quality, the signature — minus the AI's numbers.

    A parent could always print the full clinical report and carry it to an appointment; making
    the score doctor-only would have taken that away, which is a real regression for a parent
    walking into a government hospital. This is the replacement.
    """
    return build_referral_sheet(reader.screening, reader.access.child, _signed(reader.screening))


@router.get("/screenings/{screening_id}/clinical-report", operation_id="getClinicalReport")
def get_clinical_report(reader: ScreeningReader, db: DbSession) -> ClinicalReportOut:
    """Score-full, and therefore restricted: the child's approved care-team specialists, or the
    reviewing doctor. A parent gets 403 and is pointed at the referral sheet."""
    screening = reader.screening
    review = _signed(screening)
    if reader.access.holder is not Holder.clinical:
        reviewed_here = review.reviewer_id == reader.access.user.id
        if not reviewed_here:
            raise ApiError(403, "clinician_report_restricted")
    return build_clinical_report(screening, reader.access.child, review)


@router.get("/screenings/{screening_id}/shares", operation_id="listReportShares")
def list_shares(writer: ScreeningWriter) -> list[ShareOut]:
    return [_share_out(share) for share in reversed(writer.screening.shares)]


@router.post(
    "/screenings/{screening_id}/shares",
    operation_id="createReportShare",
    status_code=status.HTTP_201_CREATED,
)
def create_share(body: CreateShareRequest, writer: ScreeningWriter, db: DbSession) -> ShareCreated:
    """A read-only link to the **parent** report. The token is returned once; only its hash is
    kept, so a leaked database can't open reports."""
    _signed(writer.screening)
    token = secrets.token_urlsafe(32)
    now = utcnow()
    share = ReportShare(
        token_hash=_hash(token),
        created_at=now,
        expires_at=now + timedelta(days=body.expires_in_days),
    )
    writer.screening.shares.append(share)
    db.commit()
    return ShareCreated(**_share_out(share).model_dump(), token=token)


@router.delete("/shares/{share_id}", operation_id="revokeReportShare")
def revoke_share(share_id: int, user: CurrentUser, db: DbSession) -> ShareOut:
    """By id rather than token: the parent's page can't show the token again after creating it."""
    share = db.get(ReportShare, share_id)
    if share is None:
        raise ApiError(404, "not_found")
    authorize(db, user, share.screening.child_id, Need.write_screenings)
    if share.revoked_at is None:
        share.revoked_at = utcnow()
        db.commit()
    return _share_out(share)


@router.get("/share/{token}", operation_id="getSharedReport")
def get_shared_report(
    token: Annotated[str, Path(max_length=100)], db: DbSession
) -> SharedReportOut:
    """Public: anyone with the link sees the parent report, read-only, until it expires or the
    parent revokes it. It used to render the clinician report, which put the 0-100 score on the
    public internet. Every open is counted."""
    share = db.scalar(select(ReportShare).where(ReportShare.token_hash == _hash(token)))
    child = db.get(Child, share.screening.child_id) if share else None
    if share is None or child is None or child.deleted_at is not None:
        raise ApiError(404, "share_not_found")
    if share.revoked_at is not None:
        raise ApiError(410, "share_revoked")
    if share.expires_at <= utcnow():
        raise ApiError(410, "share_expired")
    review = approved_review(share.screening)
    if review is None:
        raise ApiError(409, "screening_not_approved")
    share.views += 1
    share.last_viewed_at = utcnow()
    db.commit()
    return SharedReportOut(
        expires_at=share.expires_at,
        report=build_parent_report(share.screening, child, review),
    )


def _share_out(share: ReportShare) -> ShareOut:
    if share.revoked_at is not None:
        state = "revoked"
    elif share.expires_at <= utcnow():
        state = "expired"
    else:
        state = "active"
    return ShareOut(
        id=share.id,
        created_at=share.created_at,
        expires_at=share.expires_at,
        revoked_at=share.revoked_at,
        views=share.views,
        last_viewed_at=share.last_viewed_at,
        status=state,
    )


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
