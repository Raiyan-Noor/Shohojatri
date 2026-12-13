from fastapi import APIRouter, Request

from app.core import districts, rate_limit, sms_consent, subscribers
from app.core.deps import CurrentUser, DbSession, UserPendingPasswordChange
from app.core.errors import ApiError
from app.models import ConsentSource, SmsChannel
from app.schemas.users import (
    SmsConnectStarted,
    SmsConnectVerifyRequest,
    SmsPreferencesRequest,
    UpdateMeRequest,
    UserOut,
)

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


@router.post("/sms-connection", operation_id="startSmsConnection")
def start_sms_connection(request: Request, user: CurrentUser, db: DbSession) -> SmsConnectStarted:
    """Texts AppLink's code to the user's own number, which subscribes it to ShohoBD.

    How AppLink learns to reach this user for SMS and the ৳10 charge (core/subscribers.py).
    The screen states the daily charge before this is called.
    """
    started = subscribers.connect(db, user, rate_limit.client_ip(request))
    return SmsConnectStarted(token=started.token, expires_at=started.expires_at)


@router.post("/sms-connection/verify", operation_id="verifySmsConnection")
def verify_sms_connection(
    body: SmsConnectVerifyRequest, request: Request, user: CurrentUser, db: DbSession
) -> UserOut:
    user = subscribers.confirm(db, user, rate_limit.client_ip(request), body.token, body.otp)
    return UserOut.model_validate(user)
