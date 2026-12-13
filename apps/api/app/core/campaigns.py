"""Sending a campaign: resolve the audience, deliver in-app, then send SMS in paced batches.

COMPANION_SPEC §17. The two channels are deliberately asymmetric:

* **In-app** is written for everyone targeted, in one transaction, with no external call. It
  either all happens or none of it does, so the record of who was told is never half-written.
* **SMS** goes out afterwards in small batches the admin drives, because there is no scheduler
  in this app and the API sleeps when idle (docs/DEPLOY.md). A background task would be killed
  mid-send with no record of where it stopped; a batch endpoint is resumable, shows real
  progress, and never spends money while nobody is watching.

Idempotency comes from the unique (campaign_id, user_id) on `campaign_recipients` plus the rule
that sending only ever moves a row *out of* `queued`. A repeated send adds nothing and re-sends
nothing, which matters because every SMS costs the recipient money.
"""

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from datetime import time as clock_time

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.applink import client as applink
from app.core import districts, sms_consent
from app.core.config import get_settings
from app.core.dates import BD_TZ, today_bd
from app.core.errors import ApiError
from app.core.notifications import notify
from app.models import (
    Campaign,
    CampaignAudience,
    CampaignRecipient,
    CampaignStatus,
    Locale,
    NotificationKind,
    Role,
    SmsState,
    User,
)
from app.models.base import utcnow

logger = logging.getLogger(__name__)

# States a recipient can still be sent in.
SENDABLE = SmsState.queued


@dataclass
class Reach:
    """Where a campaign's audience actually goes. Shown to the admin before and after sending."""

    targeted: int = 0
    in_app: int = 0
    sms_queued: int = 0
    # SmsState value -> how many, for every reason an SMS was not queued.
    skipped: dict[str, int] = field(default_factory=dict)

    def count(self, state: SmsState) -> None:
        if state == SmsState.queued:
            self.sms_queued += 1
        else:
            self.skipped[state.value] = self.skipped.get(state.value, 0) + 1


@dataclass
class BatchResult:
    sent: int = 0
    failed: int = 0
    skipped: int = 0
    remaining: int = 0


def _roles(campaign: Campaign) -> list[Role]:
    valid = []
    for name in campaign.roles or []:
        try:
            valid.append(Role(name))
        except ValueError:
            logger.warning("campaign %s names unknown role %r", campaign.id, name)
    return valid


def resolve_audience(db: Session, campaign: Campaign) -> list[User]:
    """Active users this campaign is for, in a stable order.

    A user with no district gets nationwide campaigns only — never a district one, because we
    do not know where they are and guessing would message the wrong people.
    """
    roles = _roles(campaign)
    if not roles:
        return []
    query = select(User).where(User.is_active.is_(True), User.role.in_(roles))
    if campaign.audience == CampaignAudience.district:
        query = query.where(User.district == campaign.district)
    return list(db.scalars(query.order_by(User.id)))


def preview(db: Session, campaign: Campaign) -> Reach:
    """What `send` would do. Makes no change and sends nothing."""
    reach = Reach()
    for user in resolve_audience(db, campaign):
        reach.targeted += 1
        reach.in_app += 1
        reach.count(_initial_state(campaign, user))
    return reach


def _initial_state(campaign: Campaign, user: User) -> SmsState:
    if not campaign.send_sms:
        return SmsState.skipped_not_requested
    return sms_consent.sms_eligibility(user, campaign.kind)


def _sms_text(campaign: Campaign, user: User) -> str:
    """The message in the reader's own language (CLAUDE.md §6)."""
    if user.preferred_locale == Locale.en and campaign.sms_text_en:
        return campaign.sms_text_en
    return campaign.sms_text_bn or campaign.sms_text_en


def check_sendable(campaign: Campaign) -> None:
    """Raises 422 when a draft isn't complete enough to send."""
    missing = [
        name
        for name, value in (
            ("title_bn", campaign.title_bn),
            ("title_en", campaign.title_en),
            ("body_bn", campaign.body_bn),
            ("body_en", campaign.body_en),
        )
        if not value.strip()
    ]
    # Both languages always, so nobody receives a notice they cannot read (CLAUDE.md §6).
    if missing:
        raise ApiError(422, "campaign_incomplete", detail={"fields": missing})
    if campaign.send_sms and not (campaign.sms_text_bn.strip() and campaign.sms_text_en.strip()):
        raise ApiError(
            422, "campaign_incomplete", detail={"fields": ["sms_text_bn", "sms_text_en"]}
        )
    if campaign.audience == CampaignAudience.district and not districts.is_district(
        campaign.district or ""
    ):
        raise ApiError(422, "unknown_district", detail={"field": "district"})
    if not _roles(campaign):
        raise ApiError(422, "campaign_incomplete", detail={"fields": ["roles"]})


def send(db: Session, campaign: Campaign) -> Reach:
    """Writes every recipient row and in-app notification in one transaction. Commits.

    Raises 409 `campaign_not_draft` if it has already been sent, which is also what stops a
    double-submitted form from notifying everybody twice.
    """
    if campaign.status != CampaignStatus.draft:
        raise ApiError(409, "campaign_not_draft")
    check_sendable(campaign)

    now = utcnow()
    reach = Reach()
    for user in resolve_audience(db, campaign):
        state = _initial_state(campaign, user)
        db.add(
            CampaignRecipient(
                campaign_id=campaign.id, user_id=user.id, notified_at=now, sms_state=state
            )
        )
        notify(
            db,
            user.id,
            NotificationKind.campaign,
            campaign_id=campaign.id,
            source_name=campaign.source_name,
            title_bn=campaign.title_bn,
            title_en=campaign.title_en,
        )
        reach.targeted += 1
        reach.in_app += 1
        reach.count(state)

    campaign.started_at = now
    # Nothing to send by SMS → the campaign is already finished.
    if reach.sms_queued:
        campaign.status = CampaignStatus.sending
    else:
        campaign.status = CampaignStatus.sent
        campaign.finished_at = now
    db.commit()
    return reach


def _sent_today(db: Session) -> int:
    """SMS we have sent since midnight in Bangladesh, across all campaigns."""
    start = datetime.combine(today_bd(), clock_time.min, tzinfo=BD_TZ)
    return (
        db.scalar(
            select(func.count())
            .select_from(CampaignRecipient)
            .where(CampaignRecipient.sms_sent_at >= start)
        )
        or 0
    )


def _remaining(db: Session, campaign: Campaign) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(CampaignRecipient)
            .where(
                CampaignRecipient.campaign_id == campaign.id,
                CampaignRecipient.sms_state == SENDABLE,
            )
        )
        or 0
    )


def send_sms_batch(db: Session, campaign: Campaign) -> BatchResult:
    """Sends at most SMS_BATCH_SIZE queued messages, paced. Commits.

    Raises 409 `campaign_not_sending`, 503 `sms_unavailable` or 429 `sms_daily_cap_reached`.
    """
    if campaign.status != CampaignStatus.sending:
        raise ApiError(409, "campaign_not_sending")
    if not applink.is_configured():
        raise ApiError(503, "sms_unavailable")

    settings = get_settings()
    # A soft ceiling, checked once per batch: a batch already under way may overshoot it by up
    # to SMS_BATCH_SIZE. That is deliberate — the alternative is a per-message check that still
    # cannot be exact, since AppLink counts the day in its own timezone.
    if settings.sms_daily_cap and _sent_today(db) >= settings.sms_daily_cap:
        raise ApiError(429, "sms_daily_cap_reached")

    rows = list(
        db.execute(
            select(CampaignRecipient, User)
            .join(User, User.id == CampaignRecipient.user_id)
            .where(
                CampaignRecipient.campaign_id == campaign.id,
                CampaignRecipient.sms_state == SENDABLE,
            )
            .order_by(CampaignRecipient.id)
            .limit(settings.sms_batch_size)
        )
    )

    result = BatchResult()
    pace = 1 / settings.sms_per_second if settings.sms_per_second > 0 else 0
    cap_reached = False
    for index, (recipient, user) in enumerate(rows):
        # Re-checked now, not at `send`: someone who opted out or texted STOP in between must
        # not receive this.
        state = sms_consent.sms_eligibility(user, campaign.kind)
        if state != SmsState.queued:
            recipient.sms_state = state
            result.skipped += 1
            continue
        if pace and index:
            # AppLink rejects bursts with E1318, and a rejected send is still a failed row.
            time.sleep(pace)
        try:
            # Eligibility guarantees the id: ShohoBD accepts no plain number (subscribers.py).
            sent = applink.send_sms(user.applink_subscriber_id or "", _sms_text(campaign, user))
        except applink.AppLinkStatusError as exc:
            recipient.sms_status_code = exc.status_code
            recipient.sms_state = SmsState.failed
            result.failed += 1
            if exc.status_code == "E1951":
                # No longer a subscriber: stop addressing them until they connect again.
                user.applink_subscriber_id = None
            if exc.status_code == "E1319":
                # The operator's daily ceiling: stop rather than burn the rest of the batch.
                cap_reached = True
                break
        except (applink.AppLinkNotConfiguredError, applink.AppLinkError, ValueError):
            recipient.sms_state = SmsState.failed
            result.failed += 1
        else:
            # The column predates the contract check; it holds AppLink's requestId.
            recipient.sms_reference_no = sent.request_id or None
            recipient.sms_state = SmsState.sent
            recipient.sms_sent_at = utcnow()
            result.sent += 1

    # Flushed first so the count reflects this batch; the session runs with autoflush off.
    db.flush()
    result.remaining = _remaining(db, campaign)
    if result.remaining == 0 and not cap_reached:
        campaign.status = CampaignStatus.sent
        campaign.finished_at = utcnow()
    db.commit()
    if cap_reached:
        raise ApiError(429, "sms_daily_cap_reached")
    return result


def cancel(db: Session, campaign: Campaign) -> int:
    """Stops a campaign. Commits, and returns how many queued messages were dropped.

    Messages already sent cannot be recalled; the UI says so.
    """
    if campaign.status not in (CampaignStatus.draft, CampaignStatus.sending):
        raise ApiError(409, "campaign_not_sending")
    dropped = 0
    for recipient in db.scalars(
        select(CampaignRecipient).where(
            CampaignRecipient.campaign_id == campaign.id,
            CampaignRecipient.sms_state == SENDABLE,
        )
    ):
        recipient.sms_state = SmsState.cancelled
        dropped += 1
    campaign.status = CampaignStatus.cancelled
    campaign.finished_at = utcnow()
    db.commit()
    return dropped
