from datetime import datetime
from enum import StrEnum

from sqlalchemy import Boolean, ForeignKey, String
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UtcDateTime, utcnow


class Role(StrEnum):
    parent = "parent"
    teacher = "teacher"
    specialist = "specialist"
    admin = "admin"


class Locale(StrEnum):
    bn = "bn"
    en = "en"


class User(Base):
    """COMPANION_SPEC §15 `users`. A login is identified by email or phone (OPEN_QUESTIONS #15)."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    role: Mapped[Role] = mapped_column(SAEnum(Role, native_enum=False, length=16))
    name: Mapped[str] = mapped_column(String(120))
    # Stored lower-cased.
    email: Mapped[str | None] = mapped_column(String(254), unique=True)
    # Stored as +8801XXXXXXXXX.
    phone: Mapped[str | None] = mapped_column(String(16), unique=True)
    # Set when the number passed an SMS code (COMPANION_SPEC §3.1). Only Banglalink numbers can
    # reach that flow, so NULL says nothing about whether a number is real.
    phone_verified_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    password_hash: Mapped[str] = mapped_column(String(255))
    preferred_locale: Mapped[Locale] = mapped_column(
        SAEnum(Locale, native_enum=False, length=2), default=Locale.bn
    )
    # School (teacher) or clinic/hospital (specialist).
    organisation: Mapped[str | None] = mapped_column(String(200))
    registration_no: Mapped[str | None] = mapped_column(String(60))
    specialty: Mapped[str | None] = mapped_column(String(120))
    # Admin-onboarded specialists are verified; shown as a badge to parents.
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Specialists an admin put on the Shohojatri review panel (SCREENING_SPEC §8). A timestamp
    # rather than a flag, so there is a record of when; `AuditLog.child_id` is non-nullable, so
    # a panel change could not be audited there anyway.
    panel_reviewer_since: Mapped[datetime | None] = mapped_column(UtcDateTime)
    # Specialists an admin put on the counselling panel (COUNSELLING_SPEC §2). Independent of
    # the review panel, with the same precondition: a registration number.
    counsellor_since: Mapped[datetime | None] = mapped_column(UtcDateTime)

    # --- campaign messages (COMPANION_SPEC §17) ---
    # Optional, and only ever asked for: no district means nationwide campaigns only, never a
    # district one. A code from app/core/districts.py; the names live in the message catalogue.
    district: Mapped[str | None] = mapped_column(String(40), index=True)
    # Consent is kept as timestamps, not flags, so there is a record of when it was given.
    # NULL means never agreed, which is the default for both channels.
    sms_informative_opt_in_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    sms_promotional_opt_in_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    # Set by a STOP text to the shortcode. Overrides both opt-ins while it is set, so a user who
    # texts STOP is silenced even if a switch is still on in Settings.
    sms_stopped_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    # Who this user is to AppLink: the address `/otp/verify` answered with, opaque on ShohoBD
    # (a masked-number application). SMS and CaaS reach a subscriber only through it; NULL
    # means not connected (core/subscribers.py). Never shown, never logged.
    applink_subscriber_id: Mapped[str | None] = mapped_column(String(100), unique=True)

    @property
    def sms_connected(self) -> bool:
        return self.applink_subscriber_id is not None

    @property
    def is_panel_reviewer(self) -> bool:
        """Read per request (the user row already is), so de-panelling takes effect at once."""
        return (
            self.role == Role.specialist
            and self.panel_reviewer_since is not None
            and self.is_active
        )

    @property
    def is_counsellor(self) -> bool:
        """Read per request, so taking someone off the counselling panel works at once."""
        return self.role == Role.specialist and self.counsellor_since is not None and self.is_active


class RefreshToken(Base):
    """One row per issued refresh token, so sessions can be revoked (logout, password change,
    deactivation) and rotated on every refresh."""

    __tablename__ = "refresh_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # The token's `jti` claim. Not secret on its own: the token is also signed.
    jti: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
