from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.ai.answer_mapper import MappingStatus
from app.core.screening_results import TaskSlug, Variant
from app.models import Informant, Locale, ScreeningStatus
from app.scoring.inputs import AudioEvent, Frame, Marker
from app.scoring.items import ItemType
from app.scoring.names import RiskClass

OtherText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class CreateScreeningRequest(BaseModel):
    child_id: int
    locale: Locale
    informant: Informant


class ConsentRequest(BaseModel):
    # The version of the consent text the parent was shown (the web app owns the text).
    version: Annotated[str, StringConstraints(max_length=40)]


class AnswerRequest(BaseModel):
    option: Annotated[str, StringConstraints(max_length=24)]
    # The parent's own words, kept verbatim alongside the card they confirmed.
    other_text: OtherText | None = None


class MapOtherRequest(BaseModel):
    other_text: OtherText


class CompleteQuestionnaireRequest(BaseModel):
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None


class OtherMappingOut(BaseModel):
    """`suggested`: confirm `option` or pick another card. `unclear` / `unavailable`: the parent
    picks the closest card (or not_sure)."""

    status: MappingStatus
    option: str | None
    confidence: float | None
    reason: str | None


class ItemOut(BaseModel):
    id: str
    domain: str
    type: ItemType
    text_bn: str
    text_en: str
    options: list[str]
    # False for q20: "Other" text is kept as the answer instead of being mapped to a card.
    maps_other: bool


class AnswerOut(BaseModel):
    item_id: str
    option: str
    other_text: str | None
    mapped_by_ai: bool
    ai_mapping: OtherMappingOut | None
    # False while an "Other" answer waits for the parent to confirm a card.
    final: bool
    updated_at: datetime


class DeviceInfo(BaseModel):
    """What the browser reports about the capture (shown in the doctor report)."""

    model_config = ConfigDict(extra="forbid")

    camera: Literal["front", "rear"] | None = None
    # Phone held by the parent, or a laptop/tablet on a table (§4.2).
    device_type: Literal["phone", "laptop"] | None = None
    width: int | None = Field(default=None, ge=0, le=10_000)
    height: int | None = Field(default=None, ge=0, le=10_000)
    fps: float | None = Field(default=None, ge=0, le=240)  # processing rate achieved
    user_agent: Annotated[str, StringConstraints(max_length=300)] | None = None


class CaptureQuality(BaseModel):
    """Capture conditions the browser measures and the scorer doesn't (§4.9)."""

    model_config = ConfigDict(extra="forbid")

    mean_luma: float | None = Field(default=None, ge=0, le=255)
    noise_db: float | None = Field(default=None, le=0)  # background RMS, dBFS


class TaskUpload(BaseModel):
    """One activity's extracted features (§4.1). Never video or audio."""

    frames: list[Frame]
    markers: list[Marker] = []
    audio_events: list[AudioEvent] = []
    # joint_attention / imitation only; on_screen when not given.
    variant: Variant | None = None
    device: DeviceInfo | None = None
    quality: CaptureQuality | None = None
    # Replayed from a recorded sample session (demo mode, §9): the screening is labelled Demo.
    demo: bool = False


class TaskOut(BaseModel):
    task: TaskSlug
    variant: Variant | None
    # Task status, or ok / fallback for the calibration (the browser retries once on fallback).
    status: Literal["ok", "low", "inconclusive", "fallback"]
    # Why a task is inconclusive (§4.9) or why the calibration fell back (§4.3).
    reason: str | None
    demo: bool
    created_at: datetime
    # A video of this game reached the bucket for the doctor (§4.10).
    clip: bool = False


class ScreeningSummary(BaseModel):
    """Every card and list the parent sees. There is **no score field and no AI class** here,
    so the home screen, the child timeline and the screening list cannot show one even by
    accident (SCREENING_SPEC §6.6)."""

    id: int
    child_id: int
    status: ScreeningStatus
    is_demo: bool
    age_months: int
    consent_at: datetime | None
    questionnaire_completed_at: datetime | None
    created_at: datetime
    # When the AI draft was scored.
    finalized_at: datetime | None
    submitted_at: datetime | None
    approved_at: datetime | None
    # Questionnaire progress: items with a final answer / items shown at this age.
    answered: int
    total: int
    # The reviewing doctor's confirmed class, and their name — only once they have signed.
    confirmed_class: RiskClass | None
    doctor_name: str | None
    # Activities the doctor asked to be done again (status `retake_requested`).
    retake_tasks: list[str]


class SubmitScreeningRequest(BaseModel):
    """`review_consent` is the parent authorising a panel doctor to read this screening's
    measurements and the draft. It is required, and the server records which consent text was
    shown."""

    review_consent: bool = False


class ScreeningOut(ScreeningSummary):
    child_name: str
    locale: Locale
    informant: Informant
    # Outside the 16-48 month design range the results are less reliable (SCREENING_SPEC §2).
    age_notice: Literal["younger", "older"] | None
    consent_version: str | None
    parent_note: str | None
    items: list[ItemOut]
    answers: list[AnswerOut]
    tasks: list[TaskOut]
    # Video for the doctor (§4.10): whether this deployment can store it at all, and whether
    # the parent said yes for this screening.
    video_available: bool
    video_consent: bool


class VideoConsentRequest(BaseModel):
    """The parent's optional yes (or a later no) to short videos of the games for the doctor.
    Saying no deletes every clip already sent."""

    allow: bool
    # The version of the question the parent was shown; required to say yes.
    version: Annotated[str, StringConstraints(max_length=40)] | None = None


class ClipUploadRequest(BaseModel):
    """Announces one game's video. The API answers with a presigned URL for exactly this many
    bytes of exactly this type."""

    # What MediaRecorder makes: WebM (Chrome, Android, Firefox) or MP4 (Safari). The codecs
    # parameter is dropped by the browser before it asks.
    content_type: Literal["video/webm", "video/mp4"]
    size_bytes: int = Field(gt=0)
    duration_ms: int = Field(gt=0)
    # When recording started, ms after the game's feature timeline started.
    offset_ms: int = Field(ge=0, le=60_000)


class ClipUploadOut(BaseModel):
    clip_id: int
    upload_url: str
    # Send these headers, exactly, with the PUT.
    headers: dict[str, str]
    expires_in: int
