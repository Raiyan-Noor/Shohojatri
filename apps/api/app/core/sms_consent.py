"""The one place that decides whether a user may be sent a campaign SMS.

Keeping this in a single function matters because the question has four independent reasons to
be "no", and because getting it wrong means messaging someone who asked not to be messaged —
or charging them for it.

Reasons are returned rather than collapsed into a boolean, so a campaign's report can say
honestly where its audience went ("1,240 in-app, 62 by SMS") instead of quoting a number that
flatters the channel.
"""

from sqlalchemy.orm import Session

from app.applink import phone as applink_phone
from app.models import (
    CampaignKind,
    ConsentAction,
    ConsentSource,
    SmsChannel,
    SmsConsentEvent,
    SmsState,
    User,
)
from app.models.base import utcnow


def opted_in(user: User, kind: CampaignKind) -> bool:
    """The two consents are independent: agreeing to useful information is not agreeing to
    promotion."""
    if kind == CampaignKind.promotional:
        return user.sms_promotional_opt_in_at is not None
    return user.sms_informative_opt_in_at is not None


def sms_eligibility(user: User, kind: CampaignKind) -> SmsState:
    """`SmsState.queued` when this user may be sent `kind` by SMS, else why not.

    Order matters only for which reason is reported; any one of them is disqualifying.
    """
    if not user.phone:
        return SmsState.skipped_no_phone
    # A STOP text outranks the switches in Settings, so someone who texted STOP stays silent
    # even if a switch was left on.
    if user.sms_stopped_at is not None:
        return SmsState.skipped_stopped
    if not opted_in(user, kind):
        return SmsState.skipped_no_consent
    # The AppLink app is registered for Banglalink alone; other operators are unreachable.
    if not applink_phone.is_banglalink(user.phone):
        return SmsState.skipped_not_banglalink
    # AppLink reaches a subscriber only by the id it gave us (core/subscribers.py).
    if user.applink_subscriber_id is None:
        return SmsState.skipped_not_connected
    return SmsState.queued


def record_consent(
    db: Session,
    user: User,
    channel: SmsChannel,
    action: ConsentAction,
    source: ConsentSource,
    **detail: object,
) -> None:
    """Appends to the consent history. The caller commits.

    "Did this person agree to be messaged, and when" is a question we may have to answer, and
    the current flags on `users` cannot answer it.
    """
    db.add(
        SmsConsentEvent(
            user_id=user.id,
            channel=channel,
            action=action,
            source=source,
            detail_json=dict(detail),
        )
    )


def set_opt_in(
    db: Session,
    user: User,
    channel: SmsChannel,
    wanted: bool,
    source: ConsentSource,
) -> None:
    """Turns one channel on or off, recording the change. The caller commits.

    Turning either channel on also clears an earlier STOP: the user is asking for messages
    again, in the one place where they can see what they are agreeing to.
    """
    now = utcnow() if wanted else None
    if channel == SmsChannel.promotional:
        if (user.sms_promotional_opt_in_at is not None) == wanted:
            return
        user.sms_promotional_opt_in_at = now
    else:
        if (user.sms_informative_opt_in_at is not None) == wanted:
            return
        user.sms_informative_opt_in_at = now

    if wanted and user.sms_stopped_at is not None:
        user.sms_stopped_at = None
    record_consent(
        db,
        user,
        channel,
        ConsentAction.opt_in if wanted else ConsentAction.opt_out,
        source,
    )


def stop_all(db: Session, user: User, source: ConsentSource, **detail: object) -> bool:
    """Withdraws both channels, e.g. for a STOP text. The caller commits.

    Returns whether anything changed. This only ever *removes* consent, which is why the
    unauthenticated inbound-SMS webhook is allowed to call it (app/routers/sms.py).
    """
    already_silent = (
        user.sms_stopped_at is not None
        and user.sms_informative_opt_in_at is None
        and user.sms_promotional_opt_in_at is None
    )
    if already_silent:
        return False
    user.sms_stopped_at = utcnow()
    user.sms_informative_opt_in_at = None
    user.sms_promotional_opt_in_at = None
    record_consent(db, user, SmsChannel.both, ConsentAction.opt_out, source, **detail)
    return True
