from fastapi import APIRouter

from app.core import districts, sms_consent
from app.core.deps import CurrentUser, DbSession, UserPendingPasswordChange
from app.core.errors import ApiError
from app.models import ConsentSource, SmsChannel
from app.schemas.users import SmsPreferencesRequest, UpdateMeRequest, UserOut

router = APIRouter(prefix="/me", tags=["me"])


@router.get("", operation_id="getMe")
def get_me(user: UserPendingPasswordChange) -> UserOut:
    # Allowed before a forced password change: the web app reads must_change_password here.
    return UserOut.model_validate(user)


@router.patch("", operation_id="updateMe")
def update_me(body: UpdateMeRequest, user: CurrentUser, db: DbSession) -> UserOut:
    # The language toggle's choice, remembered per user (CLAUDE.md §6).
    user.preferred_locale = body.preferred_locale
    db.commit()
    return UserOut.model_validate(user)


@router.put("/sms-preferences", operation_id="updateSmsPreferences")
def update_sms_preferences(
    body: SmsPreferencesRequest, user: CurrentUser, db: DbSession
) -> UserOut:
    """The user's own control over campaign messages (COMPANION_SPEC §17).

    Both channels start off. Turning either on also clears an earlier STOP, since this is the
    one screen where the user can see what they are agreeing to.
    """
    sent = body.model_fields_set
    if "district" in sent:
        if body.district and not districts.is_district(body.district):
            raise ApiError(422, "unknown_district", detail={"field": "district"})
        user.district = body.district or None
    if body.informative is not None:
        sms_consent.set_opt_in(
            db, user, SmsChannel.informative, body.informative, ConsentSource.settings
        )
    if body.promotional is not None:
        sms_consent.set_opt_in(
            db, user, SmsChannel.promotional, body.promotional, ConsentSource.settings
        )
    db.commit()
    return UserOut.model_validate(user)
