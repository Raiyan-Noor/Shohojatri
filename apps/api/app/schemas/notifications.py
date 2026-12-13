from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models import NotificationKind, Role


class NotificationPayload(BaseModel):
    """Parameters for the translated text. Which fields are set depends on `kind`."""

    child_id: int | None = None
    child_name: str | None = None
    # Declined requests only carry the code the requester typed, never the child's name.
    child_code: str | None = None
    requester_name: str | None = None
    requester_role: Role | None = None
    # log_added: who wrote the entry.
    author_name: str | None = None
    author_role: Role | None = None
    log_id: int | None = None
    # log_digest: how many entries it stands for.
    count: int | None = None
    # campaign (COMPANION_SPEC §17): who the notice is from, and its title in both languages.
    # Stored as a snapshot, so it still reads correctly if the campaign is edited or deleted.
    campaign_id: int | None = None
    source_name: str | None = None
    title_bn: str | None = None
    title_en: str | None = None
    # counselling_* (COUNSELLING_SPEC §3.2): the booking, its start, who the other person is,
    # who cancelled, and how long until a reminder's session.
    booking_id: int | None = None
    starts_at: datetime | None = None
    counsellor_name: str | None = None
    by: str | None = None
    minutes: int | None = None
    # screening_* (SCREENING_SPEC §8): the screening, the signing or asking doctor, and for the
    # reviewers' queue only the review and the child's age — never a name before a claim.
    screening_id: int | None = None
    review_id: int | None = None
    doctor_name: str | None = None
    age_months: int | None = None


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: NotificationKind
    payload: NotificationPayload
    read_at: datetime | None
    created_at: datetime


class NotificationList(BaseModel):
    items: list[NotificationOut]
    unread: int
