"""Panel review: the queue, the workspace draft and the doctor's verdict (SCREENING_SPEC §8)."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.core.clips import ClipTask
from app.models import Locale, ReviewDecision, Sex
from app.schemas.reports import ClinicalReportOut, SignedByOut
from app.scoring.names import RiskClass

Narrative = Annotated[str, StringConstraints(strip_whitespace=True, min_length=50, max_length=4000)]
Strengths = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
StepText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
ClinicalNote = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)]
RetakeReason = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=10, max_length=1000)
]


class NextStep(BaseModel):
    """Either a canned `recommendations.*` key (renders in the parent's language) or the
    doctor's own words (stored as written)."""

    key: Annotated[str, StringConstraints(max_length=80)] | None = None
    text: StepText | None = None


class ClipChapter(BaseModel):
    """A moment worth jumping to in a game's video: a call, a cue, a response window."""

    # Seconds into the video (the marker's time minus when recording started).
    at: float
    type: Literal["prompt", "cue", "response_window", "stimulus", "something_wrong"]
    trial: int | None = None
    side: Literal["left", "right"] | None = None
    action: str | None = None
    attempt: int | None = None


class ReviewClip(BaseModel):
    task: ClipTask
    variant: str | None
    content_type: str
    duration_ms: int
    # A presigned GET, valid until `expires_at`. Never stored, never shared.
    url: str
    chapters: list[ClipChapter]


class ReviewClipsOut(BaseModel):
    """The games' videos, for the claiming reviewer only (SCREENING_SPEC §4.10, §8). Empty with
    `video_consent: false` when the parent chose measurements only."""

    video_consent: bool
    expires_at: datetime | None
    clips: list[ReviewClip]


class QueueItem(BaseModel):
    """What an **unclaimed** review exposes: queue metadata only.

    No child name, and no AI class — showing the class would let reviewers cherry-pick easy
    cases, and it is child data. The Child ID code never appears here at all.
    """

    id: int
    # The screening this attempt belongs to. Not child data, and it opens nothing: every
    # `/screenings/{id}` route still 404s for a reviewer (`resolve_access` returns None). It is
    # here so a reviewer can recognise an attempt they released earlier, and so their own list
    # and the workspace agree on what they are looking at.
    screening_id: int
    attempt: int
    submitted_at: datetime
    waiting_days: int
    age_months: int
    locale: Locale
    is_demo: bool
    tasks: int
    # True while another reviewer holds it and the claim has not gone stale.
    claimed: bool


class ReviewChild(BaseModel):
    """Only after claiming: an assessment from video is meaningless without age and sex."""

    name: str
    dob: date
    sex: Sex | None


class ReviewDraftOut(BaseModel):
    """The workspace. `report` is the existing clinician report — the AI draft *is* that
    report, it has simply stopped being parent-visible."""

    id: int
    screening_id: int
    attempt: int
    status: str
    submitted_at: datetime
    claimed_at: datetime | None
    claim_expires_at: datetime | None
    decision: ReviewDecision | None
    decided_at: datetime | None
    child: ReviewChild
    # The doctor's work in progress (autosaved).
    confirmed_class: RiskClass | None
    narrative: str | None
    narrative_locale: Locale | None
    strengths_text: str | None
    next_steps: list[NextStep]
    clinical_note: str | None
    draft_saved_at: datetime | None
    ai_score: int | None
    ai_class: RiskClass | None
    signed_by: SignedByOut | None
    report: ClinicalReportOut


class SaveDraftRequest(BaseModel):
    """Autosave: every field optional, nothing validated as final yet."""

    confirmed_class: RiskClass | None = None
    narrative: Annotated[str, StringConstraints(max_length=4000)] | None = None
    narrative_locale: Locale | None = None
    strengths_text: Strengths | None = None
    next_steps: list[NextStep] | None = None
    clinical_note: ClinicalNote | None = None


class ApproveRequest(BaseModel):
    confirmed_class: RiskClass
    narrative: Narrative
    narrative_locale: Locale
    next_steps: Annotated[list[NextStep], Field(min_length=1, max_length=8)]
    strengths_text: Strengths | None = None
    clinical_note: ClinicalNote | None = None
    # "I have reviewed the measurements and this is my assessment."
    confirm: Literal[True]


class RetakeRequest(BaseModel):
    tasks: Annotated[list[Annotated[str, StringConstraints(max_length=24)]], Field(max_length=8)]
    reason: RetakeReason
    clinical_note: ClinicalNote | None = None


class WithdrawRequest(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=1000)]


class PanelStats(BaseModel):
    """Cheap, and high pitch value: `GET /admin/panel`."""

    queued: int
    in_review: int
    oldest_wait_days: int | None
    reviewers: list["PanelReviewerOut"]


class PanelReviewerOut(BaseModel):
    id: int
    name: str
    specialty: str | None
    organisation: str | None
    registration_no: str | None
    panel_reviewer_since: datetime | None
    is_active: bool
    claimed: int
    approved: int
