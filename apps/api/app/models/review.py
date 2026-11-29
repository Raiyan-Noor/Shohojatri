"""A panel doctor's review of a screening (SCREENING_SPEC §8).

The report carries **the reviewing doctor's name**, and that is all the "signature" is: the
doctor's identity, snapshotted onto the review so the report stays truthful if their account is
later changed or removed. There is no cryptography here — see OPEN_QUESTIONS #28 for what a real
signature would need, and why it is not worth it for a proof of concept.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, UtcDateTime, utcnow
from app.models.screening import ReviewDecision, Screening
from app.models.user import Locale, User
from app.scoring.names import RiskClass


class ScreeningReview(Base):
    """One review *attempt*. Release-and-reclaim and retake cycles each open a new attempt, so
    history survives and an approved review is never mutated afterwards."""

    __tablename__ = "screening_reviews"
    __table_args__ = (
        UniqueConstraint("screening_id", "attempt"),
        Index("ix_screening_reviews_reviewer_decided", "reviewer_id", "decided_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    screening_id: Mapped[int] = mapped_column(
        ForeignKey("screenings.id", ondelete="CASCADE"), index=True
    )
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    # Queue ordering: oldest first, so nobody waits behind a later submission.
    submitted_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, index=True)
    # SET NULL, not CASCADE: deleting a doctor's account must not delete a clinical opinion.
    # The signer fields below are snapshotted for the same reason.
    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    claimed_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    released_at: Mapped[datetime | None] = mapped_column(UtcDateTime)

    decision: Mapped[ReviewDecision | None] = mapped_column(
        SAEnum(ReviewDecision, native_enum=False, length=16)
    )
    decided_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    # The doctor's own conclusion. May differ from `ai_class`; that disagreement is the point.
    confirmed_class: Mapped[RiskClass | None] = mapped_column(
        SAEnum(RiskClass, native_enum=False, length=16)
    )
    # Written in one language (the doctor's), so the parent report says which.
    narrative: Mapped[str | None] = mapped_column(Text)
    narrative_locale: Mapped[Locale | None] = mapped_column(
        SAEnum(Locale, native_enum=False, length=2)
    )
    strengths_text: Mapped[str | None] = mapped_column(Text)
    # [{"key": "recommendations.x"} | {"text": "..."}] — canned keys render bilingually.
    next_steps_json: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    # Doctor-only, forever: never in the parent report, the referral sheet or a share link.
    clinical_note: Mapped[str | None] = mapped_column(Text)
    # {"tasks": [...], "reason": "..."} when the doctor asked for activities again.
    retake_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    # --- who signed it (SCREENING_SPEC §7.5) ---
    # Snapshotted at approval, so the report still names the right doctor with the right
    # registration number however their account changes afterwards.
    signer_name: Mapped[str | None] = mapped_column(String(120))
    signer_registration_no: Mapped[str | None] = mapped_column(String(60))
    signer_specialty: Mapped[str | None] = mapped_column(String(120))
    signer_organisation: Mapped[str | None] = mapped_column(String(200))
    # A parent must see a withdrawal, never a silently changed report.
    revoked_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    revoked_reason: Mapped[str | None] = mapped_column(Text)

    # Snapshots of the AI draft at submit, so doctor-vs-AI agreement can be measured later
    # without re-reading a result the engine may since have rescored differently.
    ai_score: Mapped[int | None] = mapped_column(Integer)
    ai_class: Mapped[RiskClass | None] = mapped_column(
        SAEnum(RiskClass, native_enum=False, length=16)
    )
    ai_scoring_version: Mapped[str | None] = mapped_column(String(40))

    draft_saved_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, onupdate=utcnow)

    screening: Mapped[Screening] = relationship(back_populates="reviews")
    reviewer: Mapped[User | None] = relationship()

    @property
    def is_decided(self) -> bool:
        return self.decided_at is not None

    @property
    def is_signed(self) -> bool:
        """Approved, and not withdrawn since."""
        return (
            self.decision is ReviewDecision.approved
            and self.signer_name is not None
            and self.revoked_at is None
        )
