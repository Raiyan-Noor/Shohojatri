from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.models import Locale, Role

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
OptionalText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
# Upper bound only: argon2 has no length limit, but unbounded input is a cheap DoS.
Password = Annotated[str, StringConstraints(max_length=128)]


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: Role
    name: str
    email: str | None
    phone: str | None
    preferred_locale: Locale
    organisation: str | None
    registration_no: str | None
    specialty: str | None
    verified: bool
    must_change_password: bool
    # Campaign messages (COMPANION_SPEC §17). Timestamps rather than flags, so the Settings
    # screen can say when consent was given; null means never agreed, the default for both.
    district: str | None = None
    phone_verified_at: datetime | None = None
    sms_informative_opt_in_at: datetime | None = None
    sms_promotional_opt_in_at: datetime | None = None
    sms_stopped_at: datetime | None = None
    # Whether AppLink can reach this user (core/subscribers.py). The id itself never leaves
    # the server.
    sms_connected: bool = False
    # Set for a specialist an admin put on the review panel. `homePathFor` then sends them to
    # /reviews rather than /specialist.
    panel_reviewer_since: datetime | None = None
    # Set for a specialist on the counselling panel (COUNSELLING_SPEC §2): the header then
    # offers their sessions.
    counsellor_since: datetime | None = None


class SmsPreferencesRequest(BaseModel):
    """Only the fields sent are changed, so one switch can be flipped on its own.

    `district: null` clears it; omitting the field leaves it alone.
    """

    informative: bool | None = None
    promotional: bool | None = None
    district: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] | None = None


class SignupRequest(BaseModel):
    """Self sign-up. Specialists and admins can't sign up (CLAUDE.md §3).

    Email and/or phone; either can be used to log in."""

    role: Literal[Role.parent, Role.teacher]
    name: Name
    email: OptionalText | None = None
    phone: OptionalText | None = None
    password: Password
    # School name. Required for teachers.
    organisation: OptionalText | None = None
    preferred_locale: Locale = Locale.bn


class LoginRequest(BaseModel):
    # Email or phone number.
    identifier: Annotated[str, StringConstraints(strip_whitespace=True, max_length=254)]
    password: Password


class ChangePasswordRequest(BaseModel):
    # Not needed while replacing a temporary password: the user just logged in with it.
    current_password: Password | None = None
    new_password: Password


class PasswordResetRequest(BaseModel):
    """A Bangladeshi mobile number; only Banglalink (019/014) can receive a code."""

    phone: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20)]


class PasswordResetStarted(BaseModel):
    # Our own opaque handle. AppLink's referenceNo stays server-side: it is a capability.
    reset_id: str
    expires_at: datetime
    # Demo mode only (OTP_DEMO_MODE, refused in production): the code that would have been sent
    # by SMS, so the flow can be shown while the operator allowlist is pending. Always None
    # otherwise, and the screen that shows it says no message was sent.
    demo_code: str | None = None


class PasswordResetVerifyRequest(BaseModel):
    reset_id: Annotated[str, StringConstraints(strip_whitespace=True, max_length=32)]
    # The code's length isn't documented and is confirmed when the app is approved, so accept
    # the plausible range rather than hard-coding six. Bangla digits are normalised client-side.
    otp: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=4, max_length=8, pattern=r"^\d+$")
    ]


class PasswordResetVerified(BaseModel):
    # Single-use, and only good for the password step.
    reset_token: str
    expires_at: datetime


class PasswordResetCompleteRequest(BaseModel):
    reset_id: Annotated[str, StringConstraints(strip_whitespace=True, max_length=32)]
    reset_token: Annotated[str, StringConstraints(strip_whitespace=True, max_length=64)]
    new_password: Password


class SmsConnectStarted(BaseModel):
    token: str
    expires_at: datetime


class SmsConnectVerifyRequest(BaseModel):
    token: Annotated[str, StringConstraints(strip_whitespace=True, max_length=32)]
    otp: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=4, max_length=8, pattern=r"^\d+$")
    ]


class UpdateMeRequest(BaseModel):
    preferred_locale: Locale


class OkResponse(BaseModel):
    ok: Literal[True] = True


class SpecialistOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str | None
    phone: str | None
    specialty: str | None
    registration_no: str | None
    organisation: str | None
    verified: bool
    is_active: bool
    must_change_password: bool
    created_at: datetime
    # Panel review (SCREENING_SPEC §8). A reviewer needs a registration number, which is why
    # the admin page shows it alongside this.
    panel_reviewer_since: datetime | None = None


class CreateSpecialistRequest(BaseModel):
    name: Name
    specialty: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
    ]
    # BMDC or other licensing-body registration number.
    registration_no: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)
    ]
    organisation: OptionalText | None = None
    email: OptionalText | None = None
    phone: OptionalText | None = None
    preferred_locale: Locale = Locale.bn


class CreatedSpecialist(BaseModel):
    specialist: SpecialistOut
    # Shown to the admin exactly once; only its hash is stored.
    temporary_password: str


class UpdateSpecialistRequest(BaseModel):
    """Only the fields sent are changed, so deactivating cannot silently de-panel."""

    is_active: bool | None = None
    is_panel_reviewer: bool | None = None


class TemporaryPassword(BaseModel):
    temporary_password: str
