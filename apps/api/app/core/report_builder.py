"""Builds the three report renderings (SCREENING_SPEC §7).

Shared so the review workspace renders the same clinician report the care team sees, and so the
one invariant that matters is stated in one place:

**`build_parent_report` never calls `RiskResult.model_validate(screening.result_json)`.** It
cannot reach the score, and `tests/test_no_score_leaks.py` asserts it.
"""

from app.core.questionnaire import load_questionnaire
from app.core.reviews import approved_review, latest_review
from app.core.screenings import shown_items
from app.models import Child, Screening, ScreeningReview
from app.schemas.reports import (
    ClinicalReportOut,
    DoctorVerdict,
    NextStepOut,
    ParentReportOut,
    PendingReportOut,
    ReferralItem,
    ReferralSheetOut,
    ReportChild,
    ReportItem,
    ReportTask,
    ScoreBand,
    SignedByOut,
)
from app.scoring.config import load_config
from app.scoring.results import RiskResult


def report_no(screening: Screening) -> str:
    """The *screening* month, which is what a clinician wants; the approval date is a separate
    line in the report header."""
    assert screening.finalized_at is not None
    return f"SJ-{screening.finalized_at:%y%m}-{screening.id:04d}"


def signed_by(review: ScreeningReview) -> SignedByOut | None:
    """Who took responsibility for this conclusion, from the snapshot taken at approval."""
    if review.signer_name is None or review.decided_at is None:
        return None
    return SignedByOut(
        signed_at=review.decided_at,
        signer_name=review.signer_name,
        signer_registration_no=review.signer_registration_no or "",
        signer_specialty=review.signer_specialty,
        signer_organisation=review.signer_organisation,
        revoked_at=review.revoked_at,
        revoked_reason=review.revoked_reason,
    )


def next_steps_out(review: ScreeningReview) -> list[NextStepOut]:
    return [
        NextStepOut(key=step.get("key"), text=step.get("text"))
        for step in (review.next_steps_json or [])
    ]


def verdict_of(review: ScreeningReview) -> DoctorVerdict:
    assert review.confirmed_class is not None
    assert review.narrative is not None and review.narrative_locale is not None
    assert review.decided_at is not None
    return DoctorVerdict(
        confirmed_class=review.confirmed_class,
        narrative=review.narrative,
        narrative_locale=review.narrative_locale,
        strengths_text=review.strengths_text,
        next_steps=next_steps_out(review),
        reviewed_at=review.decided_at,
    )


def _base(screening: Screening, child: Child) -> dict[str, object]:
    assert screening.finalized_at is not None
    return {
        "screening_id": screening.id,
        "report_no": report_no(screening),
        "is_demo": screening.is_demo,
        "child": ReportChild(name=child.name, dob=child.dob, sex=child.sex),
        "age_months": screening.age_months,
        "informant": screening.informant,
        "locale": screening.locale,
        "created_at": screening.created_at,
        "finalized_at": screening.finalized_at,
        "questionnaire_version": load_questionnaire().version,
    }


def build_parent_report(
    screening: Screening, child: Child, review: ScreeningReview
) -> ParentReportOut:
    """The doctor's conclusion, and nothing of the AI's. Deliberately does not read
    `screening.result_json` — the model has no field it could be put in."""
    assert screening.approved_at is not None
    return ParentReportOut(
        **_base(screening, child),  # type: ignore[arg-type]
        approved_at=screening.approved_at,
        verdict=verdict_of(review),
        signed_by=signed_by(review),
    )


def build_referral_sheet(
    screening: Screening, child: Child, review: ScreeningReview
) -> ReferralSheetOut:
    """The parent's printable sheet for an appointment. Built from the clinical builder's
    tables minus the AI's numbers, so a parent walking into a government hospital still has
    something complete on paper."""
    result = RiskResult.model_validate(screening.result_json)
    assert screening.approved_at is not None
    return ReferralSheetOut(
        **_base(screening, child),  # type: ignore[arg-type]
        approved_at=screening.approved_at,
        verdict=verdict_of(review),
        signed_by=signed_by(review),
        parent_note=screening.parent_note,
        items=[
            ReferralItem(**row.model_dump(exclude={"concern"}))
            for row in report_items(screening, result)
        ],
        tasks=report_tasks(screening, with_device=False),
    )


def build_clinical_report(
    screening: Screening, child: Child, review: ScreeningReview | None
) -> ClinicalReportOut:
    """Score-full. With `review=None`, or an undecided one, this is the **AI draft** the
    reviewer's workspace renders — the same 698 lines of exactly the right content, rather
    than a second draft view built from scratch."""
    result = RiskResult.model_validate(screening.result_json)
    cfg = load_config()
    decided = review is not None and review.is_decided and review.confirmed_class is not None
    return ClinicalReportOut(
        **_base(screening, child),  # type: ignore[arg-type]
        approved_at=screening.approved_at,
        verdict=verdict_of(review) if decided and review else None,
        signed_by=signed_by(review) if review else None,
        parent_note=screening.parent_note,
        items=report_items(screening, result),
        tasks=report_tasks(screening, with_device=True),
        score_bands=[ScoreBand(risk_class=b.name, max_score=b.max_score) for b in cfg.classes],
        weights={str(name): weight for name, weight in cfg.weights.items()},
        result=result,
        ai_class=review.ai_class if review else result.risk_class,
        clinical_note=review.clinical_note if review else None,
    )


def report_items(screening: Screening, result: RiskResult) -> list[ReportItem]:
    answers = {a.item_id: a for a in screening.answers}
    scores = {s.item_id: s for s in result.questionnaire.items}
    rows = []
    for number, item in enumerate(shown_items(screening), start=1):
        answer, score = answers.get(item.id), scores.get(item.id)
        rows.append(
            ReportItem(
                item_id=item.id,
                number=number,
                domain=item.domain,
                type=item.type,
                critical=item.critical,
                text_bn=item.text_bn,
                text_en=item.text_en,
                option=answer.option if answer else None,
                other_text=answer.other_text if answer else None,
                mapped_by_ai=answer.mapped_by_ai if answer else False,
                concern=score.concern if score else None,
                failed=score.failed if score else False,
            )
        )
    return rows


def report_tasks(screening: Screening, *, with_device: bool) -> list[ReportTask]:
    return [
        ReportTask.model_validate(
            {
                "task": row.task,
                "variant": row.variant,
                "demo": row.demo,
                "device": (row.payload_json or {}).get("device") if with_device else None,
                "quality": (row.payload_json or {}).get("quality"),
            }
        )
        for row in screening.tasks
        if row.payload_json is not None
    ]


def build_pending(
    screening: Screening, child: Child, queue_position: int | None
) -> PendingReportOut:
    review = latest_review(screening)
    retake = (review.retake_json or {}) if review else {}
    return PendingReportOut(
        screening_id=screening.id,
        status=screening.status.value,
        submitted_at=screening.submitted_at,
        is_demo=screening.is_demo,
        child_name=child.name,
        queue_position=queue_position,
        in_review=review is not None and review.claimed_at is not None and not review.is_decided,
        retake_tasks=list(retake.get("tasks") or []),
        retake_reason=retake.get("reason"),
    )


__all__ = [
    "approved_review",
    "build_clinical_report",
    "build_parent_report",
    "build_pending",
    "build_referral_sheet",
    "next_steps_out",
    "report_items",
    "report_no",
    "report_tasks",
    "signed_by",
    "verdict_of",
]
