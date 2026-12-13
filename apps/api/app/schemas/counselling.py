"""Counselling sessions (COUNSELLING_SPEC §11).

`SessionBriefOut` is typed field by field rather than passed through as a dict, so a draft
score could only reach a counsellor by someone adding a field here (CLAUDE.md rule 2).
"""

from datetime import datetime, time
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

from app.models import (
    BookingPayment,
    BookingState,
    CaasChargeState,
    CallSide,
    CreditState,
    Locale,
    LogVisibility,
    WaivedReason,
)
from app.scoring.names import RiskClass

SessionMinutes = Literal[20, 30, 45]
# Whole taka. ৳0 runs free sessions; otherwise at least the ৳10 that is credited against it.
FeeBdt = Annotated[int, Field(ge=0, le=100_000)]


class CounsellorCard(BaseModel):
    """What a parent sees before booking (§3.2 step 1)."""

    id: int
    name: str
    specialty: str | None
    organisation: str | None
    registration_no: str | None
    languages: list[Locale]
    fee_bdt: int
    session_minutes: int
    next_slots: list[datetime]


class SlotList(BaseModel):
    slots: list[datetime]


class BookingTerms(BaseModel):
    """How this booking would be paid, shown with the consent before any OTP (§3.2, §8)."""

    fee_bdt: int
    payment: BookingPayment
    waived_reason: WaivedReason | None
    # Charged now, "10.00" or "0.00". Sent back as `amount_shown`.
    amount: str
    paid_at_booking: int
    left_to_pay: int
    cancel_free_hours: int
    # Where the call's audio and video travel (OPEN_QUESTIONS #36), e.g. "Singapore".
    call_region: str | None


class CreateBookingRequest(BaseModel):
    counsellor_id: int
    child_id: int
    starts_at: datetime
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None
    share_brief: bool = False
    # What the parent was shown: a changed fee or amount is refused, never charged.
    fee_shown: int
    amount_shown: Annotated[str, StringConstraints(strip_whitespace=True, max_length=12)]
    # The consent screen (§8) was shown and agreed to.
    consent: Literal[True]


class BookingPerson(BaseModel):
    name: str
    specialty: str | None
    organisation: str | None
    registration_no: str | None


class BookingChild(BaseModel):
    # Null for the counsellor: a child id would open nothing for them, and says nothing useful.
    id: int | None
    name: str
    age_months: int


class FeeOut(BaseModel):
    """ "Doctor's fee ৳500 · paid at booking ৳10 · pay the doctor ৳490" (§5)."""

    fee_bdt: int
    paid_at_booking: int
    left_to_pay: int


class ChargeRef(BaseModel):
    id: int
    state: CaasChargeState


class ProblemOut(BaseModel):
    by: CallSide
    text: str
    at: datetime


class NoteOut(BaseModel):
    text: str
    author_name: str
    author_registration_no: str | None
    author_specialty: str | None
    author_organisation: str | None
    created_at: datetime
    updated_at: datetime
    editable_until: datetime
    timeline_log_id: int | None


class BookingOut(BaseModel):
    id: int
    # Which side is looking: the same booking reads differently to each.
    viewer: CallSide
    state: BookingState
    starts_at: datetime
    ends_at: datetime
    counsellor: BookingPerson
    parent_name: str | None
    child: BookingChild
    reason: str | None
    share_brief: bool
    payment: BookingPayment
    waived_reason: WaivedReason | None
    # The parent's own charge, to enter the OTP and poll; never shown to the counsellor.
    charge: ChargeRef | None
    fee: FeeOut
    credit_state: CreditState | None
    hold_expires_at: datetime | None
    join_opens_at: datetime
    join_closes_at: datetime
    # Cancelling before this keeps the ৳10 as a credit.
    cancel_free_until: datetime
    # Reporting a problem, and the counsellor's corrections, close at this time.
    correctable_until: datetime | None
    problems: list[ProblemOut]
    note: NoteOut | None
    created_at: datetime


class BookingCreated(BaseModel):
    booking: BookingOut
    # Set when the parent now needs to enter an OTP (POST /payments/{id}/verify).
    charge: ChargeRef | None


class JoinOut(BaseModel):
    url: str
    token: str
    expires_at: datetime


class ProblemRequest(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class CorrectRequest(BaseModel):
    outcome: Literal[BookingState.completed, BookingState.interrupted]


class NoteRequest(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class AddToTimelineRequest(BaseModel):
    visibility: LogVisibility


class TimelineAdded(BaseModel):
    log_id: int


class CreditOut(BaseModel):
    id: int
    amount: str
    state: CreditState
    booking_id: int | None
    created_at: datetime


# --- the session brief (§6) -------------------------------------------------------------------


class BriefChild(BaseModel):
    name: str
    age_months: int
    sex: str | None


class BriefSection(BaseModel):
    id: str
    title_bn: str
    title_en: str
    # "label: answer" lines from the parent's questionnaire, labels in English.
    answers: list[str]


class BriefGoal(BaseModel):
    title: str
    domain: str


class BriefScreening(BaseModel):
    """The signed result: the reviewing doctor's class and words. Never the AI draft."""

    confirmed_class: RiskClass
    narrative: str | None
    narrative_locale: Locale | None
    strengths_text: str | None
    signer_name: str
    signer_registration_no: str
    signer_specialty: str | None = None
    signer_organisation: str | None = None
    signed_at: datetime


class SessionBriefOut(BaseModel):
    child: BriefChild
    diagnosis: str | None
    characteristics: list[BriefSection]
    goals: list[BriefGoal]
    screening: BriefScreening | None
    # Whether Shohojatri AI can be asked about this brief (§6.1): false without an OpenAI key.
    ai_available: bool = False


class BriefChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: Annotated[str, StringConstraints(max_length=6000)]


class BriefChatRequest(BaseModel):
    """One question about the brief (§6.1). The conversation so far comes from the browser:
    nothing of it is stored on the server."""

    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    # The app's current language: the reply is written in it.
    locale: Locale
    history: Annotated[list[BriefChatTurn], Field(max_length=12)] = []


# --- the counsellor's own settings (§2) -------------------------------------------------------


class CounsellorProfileOut(BaseModel):
    fee_bdt: int
    session_minutes: int
    languages: list[Locale]
    active: bool
    name: str
    registration_no: str | None


class UpdateCounsellorProfile(BaseModel):
    fee_bdt: FeeBdt
    session_minutes: SessionMinutes
    languages: Annotated[list[Locale], Field(min_length=1, max_length=4)]
    active: bool

    @field_validator("languages")
    @classmethod
    def _unique(cls, value: list[Locale]) -> list[Locale]:
        return list(dict.fromkeys(value))


class AvailabilityBlock(BaseModel):
    weekday: Annotated[int, Field(ge=0, le=6)]  # Monday 0 … Sunday 6
    start: time  # Bangladesh time
    end: time


class TimeOffIn(BaseModel):
    starts_at: datetime
    ends_at: datetime


class TimeOffOut(TimeOffIn):
    id: int


# --- admin (§9) -------------------------------------------------------------------------------


class SetCounsellorRequest(BaseModel):
    on: bool
    # Required the first time someone joins the panel; otherwise their current fee stays.
    fee_bdt: FeeBdt | None = None


class CounsellorAdminOut(BaseModel):
    user_id: int
    name: str
    specialty: str | None
    registration_no: str | None
    counsellor_since: datetime | None
    fee_bdt: int | None
    session_minutes: int | None
    active: bool | None
    upcoming: int


class CreditRef(BaseModel):
    id: int
    state: CreditState


class StatementRow(BaseModel):
    counsellor_id: int
    name: str
    registration_no: str | None
    sessions: int
    completed: int
    interrupted: int
    no_show_parent: int
    no_show_counsellor: int
    cancelled_by_parent: int
    cancelled_by_counsellor: int
    # What settlement with the doctor is computed from (OPEN_QUESTIONS #31).
    credits_applied: int
    credits_applied_bdt: int


class StatementBooking(BaseModel):
    id: int
    counsellor_name: str
    parent_name: str
    starts_at: datetime
    state: BookingState
    payment: BookingPayment
    waived_reason: WaivedReason | None
    fee_bdt: int
    credit: CreditRef | None
    problems: list[ProblemOut]


class Statement(BaseModel):
    month: str  # YYYY-MM, Bangladesh time
    rows: list[StatementRow]
    bookings: list[StatementBooking]


class AdminChargeOut(BaseModel):
    id: int
    product: str
    amount: str
    state: CaasChargeState
    status_code: str | None
    user_name: str
    booking_id: int | None
    created_at: datetime
    settled_at: datetime | None
