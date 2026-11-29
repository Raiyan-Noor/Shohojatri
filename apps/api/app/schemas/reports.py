"""Report payloads (SCREENING_SPEC §7).

Three renderings, three models, on purpose:

* `ParentReportOut` has **no `result` field at all**, so no code path can leak the 0-100 score
  to a parent even by mistake. It carries the doctor's verdict and nothing of the AI's.
* `ReferralSheetOut` is the parent's printable "for your doctor" sheet: the answer and
  capture-quality tables, the verdict and the signature — but no score and no per-trial AI data.
* `ClinicalReportOut` is the old `ReportOut`: score-full, for the reviewing doctor and the
  child's approved care-team specialists only.
"""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from app.core.screening_results import TaskSlug, Variant
from app.models import Informant, Locale, Sex
from app.schemas.screenings import CaptureQuality, DeviceInfo
from app.scoring.items import ItemType
from app.scoring.names import RiskClass
from app.scoring.results import RiskResult


class ReportChild(BaseModel):
    name: str
    dob: date
    sex: Sex | None


class ReportItem(BaseModel):
    """One questionnaire row of the doctor report: the item, the answer and how it scored."""

    item_id: str
    number: int  # position in the questionnaire (q07 → 7)
    domain: str
    type: ItemType
    critical: bool
    text_bn: str
    text_en: str
    option: str | None
    # The parent's own words, verbatim, with the card they confirmed (§3.3).
    other_text: str | None
    mapped_by_ai: bool
    concern: float | None  # None when not scored (not_sure, q20)
    failed: bool


class ReferralItem(BaseModel):
    """One questionnaire row of the referral sheet: the question and the parent's answer.

    Deliberately *not* `ReportItem`: that model carries `concern`, the AI's per-item weight, and
    the whole point of this sheet is that it hands a clinician the evidence without handing them
    the app's arithmetic. `failed` stays, because "a key question was not met" is a fact about
    the answer, not a score.
    """

    item_id: str
    number: int
    domain: str
    type: ItemType
    critical: bool
    text_bn: str
    text_en: str
    option: str | None
    other_text: str | None
    mapped_by_ai: bool
    failed: bool


class ReportTask(BaseModel):
    """How an activity was captured. Scores and trials are in `result.tasks`."""

    task: TaskSlug
    variant: Variant | None
    demo: bool
    device: DeviceInfo | None  # doctor report only
    quality: CaptureQuality | None


class ScoreBand(BaseModel):
    risk_class: RiskClass
    max_score: int


class NextStepOut(BaseModel):
    """A canned `recommendations.*` key (rendered in the reader's language) or the doctor's own
    words (shown as written)."""

    key: str | None
    text: str | None


class SignedByOut(BaseModel):
    """Who signed the report: the reviewing doctor, snapshotted at approval.

    That is the whole "signature" — a named clinician took responsibility for the conclusion.
    There is no cryptography, so the copy says "reviewed and signed by", never "verified",
    "certified" or "notarised" (SCREENING_SPEC §7.5, OPEN_QUESTIONS #28).
    """

    signed_at: datetime
    signer_name: str
    signer_registration_no: str
    signer_specialty: str | None
    signer_organisation: str | None
    # A parent must see a withdrawal, never a silently changed report.
    revoked_at: datetime | None
    revoked_reason: str | None


class DoctorVerdict(BaseModel):
    """What the doctor concluded, in their own words. This — not the score — is the result."""

    confirmed_class: RiskClass
    narrative: str
    narrative_locale: Locale
    strengths_text: str | None
    next_steps: list[NextStepOut]
    reviewed_at: datetime


class _ReportBase(BaseModel):
    screening_id: int
    report_no: str
    is_demo: bool
    child: ReportChild
    age_months: int  # at the screening
    informant: Informant
    locale: Locale  # the language the parent screened in
    created_at: datetime
    finalized_at: datetime  # when the AI draft was scored
    questionnaire_version: str


class ParentReportOut(_ReportBase):
    """The parent's report. Structurally incapable of carrying a score: there is no field for
    one. Built by `build_parent_report`, which never touches `screening.result_json`."""

    audience: Literal["parent"] = "parent"
    approved_at: datetime
    verdict: DoctorVerdict
    signed_by: SignedByOut | None


class ReferralSheetOut(_ReportBase):
    """ "Take this to your doctor": everything a clinician needs to act on, minus the AI's
    numbers. No score, no `score_class`, no components, no floors, no confidence, no per-trial
    output."""

    audience: Literal["referral"] = "referral"
    approved_at: datetime
    verdict: DoctorVerdict
    signed_by: SignedByOut | None
    parent_note: str | None
    items: list[ReferralItem]
    tasks: list[ReportTask]


class ClinicalReportOut(_ReportBase):
    """The doctor's full report — the old `ReportOut`. Score-full, and restricted to the
    reviewing doctor and the child's approved care-team specialists."""

    audience: Literal["clinician"] = "clinician"
    # Null while the screening is still in the queue: the reviewer's workspace renders this
    # same model as the AI-draft panel, before any verdict exists.
    approved_at: datetime | None
    verdict: DoctorVerdict | None
    signed_by: SignedByOut | None
    parent_note: str | None
    items: list[ReportItem]
    tasks: list[ReportTask]
    # Class bands and component weights from the scoring config, for the gauge and method note.
    score_bands: list[ScoreBand]
    weights: dict[str, float]
    # The AI draft. Never rendered on a parent-reachable surface.
    result: RiskResult
    # The doctor's verdict beside the draft it was formed from, so disagreement is visible.
    ai_class: RiskClass | None
    clinical_note: str | None


class PendingReportOut(BaseModel):
    """Everything the parent's "waiting for the doctor" screen needs (§6.6)."""

    screening_id: int
    status: str
    submitted_at: datetime | None
    is_demo: bool
    child_name: str
    # Oldest-first position in the shared queue, 1-based; null once it is claimed.
    queue_position: int | None
    in_review: bool
    retake_tasks: list[str]
    retake_reason: str | None


class CreateShareRequest(BaseModel):
    # The share sheet offers 24 hours, 7 days and 30 days; 30 days is the default (§7).
    expires_in_days: Literal[1, 7, 30] = 30


class ShareOut(BaseModel):
    id: int
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None
    views: int
    last_viewed_at: datetime | None
    status: Literal["active", "expired", "revoked"]


class ShareCreated(ShareOut):
    # Only returned here: the server keeps a hash, so the link can't be shown again later.
    token: str


class SharedReportOut(BaseModel):
    """The public view of a share link: the **parent** report, read-only. It used to be the
    clinician report, which put the score on the public internet."""

    expires_at: datetime
    report: ParentReportOut
