"""Campaign messages: authoring, targeting, consent and paced SMS (COMPANION_SPEC §17).

AppLink is faked, so nothing here sends a real SMS. The most important tests are the consent
matrix and the idempotency pair: between them they are what stops this feature messaging
someone who asked not to be messaged, or charging them twice for the same notice.
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.applink import client as applink
from app.core import campaigns as service
from app.core.config import get_settings
from app.models import (
    Campaign,
    CampaignRecipient,
    CampaignStatus,
    Locale,
    Notification,
    NotificationKind,
    Role,
    SmsState,
    User,
)
from app.models.base import utcnow
from tests.conftest import MakeUser

CAMPAIGNS = "/api/v1/admin/campaigns"
PREFERENCES = "/api/v1/me/sms-preferences"

BANGLALINK = "+8801912345678"
GRAMEENPHONE = "+8801712345678"


@dataclass
class FakeAppLink:
    sent: list[tuple[str, str]] = field(default_factory=list)
    error: Exception | None = None
    fail_after: int | None = None

    def send_sms(self, subscriber_id: str, message: str) -> applink.SmsSend:
        self.sent.append((subscriber_id, message))
        if self.fail_after is not None and len(self.sent) > self.fail_after:
            raise applink.AppLinkStatusError("E1319", "Daily limit")
        if self.error is not None:
            raise self.error
        return applink.SmsSend(request_id=f"SMS{len(self.sent)}")


@pytest.fixture
def fake_applink(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeAppLink]:
    fake = FakeAppLink()
    settings = get_settings()
    monkeypatch.setattr(settings, "applink_application_id", "APP_000375")
    monkeypatch.setattr(settings, "applink_password", "secret")
    # No pacing in tests; the real default sleeps a second between sends.
    monkeypatch.setattr(settings, "sms_per_second", 0)
    monkeypatch.setattr(service.applink, "send_sms", fake.send_sms)
    yield fake


@pytest.fixture
def admin(make_user: MakeUser, client_for: Callable[[str], TestClient]) -> TestClient:
    make_user(Role.admin, email="admin@test.bd")
    return client_for("admin@test.bd")


def draft_body(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "kind": "informative",
        "source_name": "Shohojatri",
        "title_bn": "জেলায় স্ক্রিনিং ক্যাম্প",
        "title_en": "Screening camp in your district",
        "body_bn": "আগামী শুক্রবার কমিউনিটি ক্লিনিকে বিনামূল্যে স্ক্রিনিং হবে।",
        "body_en": "Free screening at the community clinic this Friday.",
        "sms_text_bn": "শুক্রবার ক্লিনিকে স্ক্রিনিং ক্যাম্প।",
        "sms_text_en": "Screening camp at the clinic on Friday.",
        "audience": "everyone",
        "roles": ["parent"],
        "send_sms": True,
    }
    body.update(overrides)
    return body


def create(admin: TestClient, **overrides: Any) -> int:
    response = admin.post(CAMPAIGNS, json=draft_body(**overrides))
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


def error_code(response: Any) -> str:
    return str(response.json()["error"]["code"])


_phones = iter(range(10_000_000, 11_000_000))

# `phone=AUTO` gives each user a distinct Banglalink number (users.phone is unique);
# `phone=None` means no number at all.
AUTO = "auto"


def masked(phone: str) -> str:
    """A stand-in for the opaque id AppLink gives a subscriber on ShohoBD (core/subscribers.py)."""
    return f"tel:m{phone.removeprefix('+')}"


def opted_in(
    make_user: MakeUser,
    *,
    email: str,
    phone: str | None = AUTO,
    informative: bool = True,
    promotional: bool = False,
    stopped: bool = False,
    connected: bool = True,
    **fields: Any,
) -> User:
    now = utcnow()
    number = f"+88019{next(_phones)}" if phone == AUTO else phone
    return make_user(
        Role.parent,
        email=email,
        phone=number,
        sms_informative_opt_in_at=now if informative else None,
        sms_promotional_opt_in_at=now if promotional else None,
        sms_stopped_at=now if stopped else None,
        applink_subscriber_id=masked(number) if connected and number else None,
        **fields,
    )


# --- consent: the matrix that decides who may be messaged ----------------------------------


@pytest.mark.parametrize(
    ("kind", "phone", "informative", "promotional", "stopped", "expected"),
    [
        # Informative, with informative consent: the only yes for this kind.
        ("informative", BANGLALINK, True, False, False, SmsState.queued),
        ("informative", BANGLALINK, False, True, False, SmsState.skipped_no_consent),
        ("informative", BANGLALINK, False, False, False, SmsState.skipped_no_consent),
        # Promotional needs its own consent; agreeing to useful information is not enough.
        ("promotional", BANGLALINK, True, False, False, SmsState.skipped_no_consent),
        ("promotional", BANGLALINK, False, True, False, SmsState.queued),
        # A STOP text outranks whatever the switches say.
        ("informative", BANGLALINK, True, False, True, SmsState.skipped_stopped),
        ("promotional", BANGLALINK, True, True, True, SmsState.skipped_stopped),
        # Reachability is checked after consent, so the reason reported is the user's choice.
        ("informative", GRAMEENPHONE, True, False, False, SmsState.skipped_not_banglalink),
        ("promotional", GRAMEENPHONE, False, True, False, SmsState.skipped_not_banglalink),
        ("informative", None, True, False, False, SmsState.skipped_no_phone),
    ],
)
def test_consent_matrix(
    admin: TestClient,
    make_user: MakeUser,
    fake_applink: FakeAppLink,
    db: Session,
    kind: str,
    phone: str | None,
    informative: bool,
    promotional: bool,
    stopped: bool,
    expected: SmsState,
) -> None:
    opted_in(
        make_user,
        email="p@test.bd",
        phone=phone,
        informative=informative,
        promotional=promotional,
        stopped=stopped,
    )
    campaign_id = create(admin, kind=kind)

    admin.post(f"{CAMPAIGNS}/{campaign_id}/send")

    recipient = db.scalar(
        select(CampaignRecipient).where(CampaignRecipient.campaign_id == campaign_id)
    )
    assert recipient is not None
    assert recipient.sms_state == expected
    # Whatever the SMS outcome, the notice always landed in the app.
    assert recipient.notified_at is not None


def test_an_in_app_only_campaign_queues_no_sms(
    admin: TestClient, make_user: MakeUser, fake_applink: FakeAppLink, db: Session
) -> None:
    opted_in(make_user, email="p@test.bd")
    campaign_id = create(admin, send_sms=False)

    response = admin.post(f"{CAMPAIGNS}/{campaign_id}/send")

    assert response.json()["campaign"]["status"] == CampaignStatus.sent
    recipient = db.scalar(select(CampaignRecipient))
    assert recipient is not None
    assert recipient.sms_state == SmsState.skipped_not_requested
    assert fake_applink.sent == []


# --- in-app delivery reaches everyone -------------------------------------------------------


def test_everyone_targeted_gets_the_notification_exactly_once(
    admin: TestClient, make_user: MakeUser, fake_applink: FakeAppLink, db: Session
) -> None:
    """The point of one record with two channels: no phone is still told."""
    reachable = opted_in(make_user, email="a@test.bd")
    other_operator = opted_in(make_user, email="b@test.bd", phone=GRAMEENPHONE)
    no_phone = opted_in(make_user, email="c@test.bd", phone=None)
    refused = opted_in(make_user, email="d@test.bd", phone=BANGLALINK, informative=False)
    campaign_id = create(admin)

    body = admin.post(f"{CAMPAIGNS}/{campaign_id}/send").json()

    assert body["reach"]["targeted"] == 4
    assert body["reach"]["in_app"] == 4
    assert body["reach"]["sms_queued"] == 1
    for user in (reachable, other_operator, no_phone, refused):
        count = db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(
                Notification.user_id == user.id,
                Notification.kind == NotificationKind.campaign,
            )
        )
        assert count == 1, f"{user.email} got {count} notifications"


def test_the_notification_carries_both_languages(
    admin: TestClient, make_user: MakeUser, fake_applink: FakeAppLink, db: Session
) -> None:
    """A snapshot, so the reader sees it in their own language without re-reading the campaign."""
    opted_in(make_user, email="p@test.bd")
    campaign_id = create(admin)
    admin.post(f"{CAMPAIGNS}/{campaign_id}/send")

    notification = db.scalar(
        select(Notification).where(Notification.kind == NotificationKind.campaign)
    )
    assert notification is not None
    assert notification.payload_json["title_bn"] == draft_body()["title_bn"]
    assert notification.payload_json["title_en"] == draft_body()["title_en"]
    assert notification.payload_json["source_name"] == "Shohojatri"
    assert notification.payload_json["campaign_id"] == campaign_id


# --- targeting ------------------------------------------------------------------------------


def test_a_district_campaign_reaches_only_that_district(
    admin: TestClient, make_user: MakeUser, fake_applink: FakeAppLink
) -> None:
    opted_in(make_user, email="in@test.bd", district="sylhet")
    opted_in(make_user, email="out@test.bd", district="khulna")
    campaign_id = create(admin, audience="district", district="sylhet")

    body = admin.post(f"{CAMPAIGNS}/{campaign_id}/send").json()

    assert body["reach"]["targeted"] == 1


def test_a_user_with_no_district_gets_nationwide_only(
    admin: TestClient, make_user: MakeUser, fake_applink: FakeAppLink
) -> None:
    """We don't know where they are, and guessing would message the wrong people."""
    opted_in(make_user, email="nowhere@test.bd", district=None)
    district_campaign = create(admin, audience="district", district="sylhet")
    nationwide = create(admin, audience="everyone")

    assert admin.post(f"{CAMPAIGNS}/{district_campaign}/send").json()["reach"]["targeted"] == 0
    assert admin.post(f"{CAMPAIGNS}/{nationwide}/send").json()["reach"]["targeted"] == 1


def test_role_targeting(admin: TestClient, make_user: MakeUser, fake_applink: FakeAppLink) -> None:
    opted_in(make_user, email="parent@test.bd")
    make_user(Role.teacher, email="teacher@test.bd", organisation="School")
    make_user(Role.specialist, email="doc@test.bd")
    campaign_id = create(admin, roles=["parent"])

    body = admin.post(f"{CAMPAIGNS}/{campaign_id}/send").json()

    assert body["reach"]["targeted"] == 1


def test_a_deactivated_user_is_not_targeted(
    admin: TestClient, make_user: MakeUser, fake_applink: FakeAppLink
) -> None:
    opted_in(make_user, email="gone@test.bd", is_active=False)
    campaign_id = create(admin)

    assert admin.post(f"{CAMPAIGNS}/{campaign_id}/send").json()["reach"]["targeted"] == 0


@pytest.mark.parametrize("district", ["", "atlantis", "DHAKA", "dhaka-city"])
def test_an_unknown_district_is_refused(admin: TestClient, district: str) -> None:
    response = admin.post(CAMPAIGNS, json=draft_body(audience="district", district=district))

    assert response.status_code == 422
    assert error_code(response) == "unknown_district"


# --- preview changes nothing ----------------------------------------------------------------


def test_preview_sends_nothing_and_matches_what_send_then_does(
    admin: TestClient, make_user: MakeUser, fake_applink: FakeAppLink, db: Session
) -> None:
    opted_in(make_user, email="a@test.bd")
    opted_in(make_user, email="b@test.bd", phone=GRAMEENPHONE)
    campaign_id = create(admin)

    preview = admin.post(f"{CAMPAIGNS}/{campaign_id}/preview").json()

    assert fake_applink.sent == []
    assert db.scalar(select(func.count()).select_from(CampaignRecipient)) == 0
    assert db.scalar(select(func.count()).select_from(Notification)) == 0
    assert preview["reach"]["targeted"] == 2
    assert preview["reach"]["sms_queued"] == 1
    assert preview["reach"]["skipped"]["skipped_not_banglalink"] == 1
    # A Bangla SMS is UCS-2, so the estimate is in 70-character segments.
    assert preview["sms"]["encoding_bn"] == "ucs2"
    assert preview["estimated_sms_messages"] == preview["sms"]["segments_bn"]

    sent = admin.post(f"{CAMPAIGNS}/{campaign_id}/send").json()
    assert sent["reach"]["targeted"] == preview["reach"]["targeted"]


# --- idempotency: nothing may be sent twice -------------------------------------------------


def test_sending_twice_is_refused(
    admin: TestClient, make_user: MakeUser, fake_applink: FakeAppLink, db: Session
) -> None:
    """A double-submitted form must not notify everyone twice."""
    opted_in(make_user, email="p@test.bd")
    campaign_id = create(admin)
    assert admin.post(f"{CAMPAIGNS}/{campaign_id}/send").status_code == 200

    again = admin.post(f"{CAMPAIGNS}/{campaign_id}/send")

    assert again.status_code == 409
    assert error_code(again) == "campaign_not_draft"
    assert db.scalar(select(func.count()).select_from(CampaignRecipient)) == 1
    assert db.scalar(select(func.count()).select_from(Notification)) == 1


def test_a_second_batch_re_sends_nothing(
    admin: TestClient, make_user: MakeUser, fake_applink: FakeAppLink
) -> None:
    opted_in(make_user, email="p@test.bd")
    campaign_id = create(admin)
    admin.post(f"{CAMPAIGNS}/{campaign_id}/send")

    first = admin.post(f"{CAMPAIGNS}/{campaign_id}/send-sms-batch").json()
    assert first == {"sent": 1, "failed": 0, "skipped": 0, "remaining": 0}
    assert len(fake_applink.sent) == 1

    # The campaign is finished now, so a repeated call is refused outright.
    second = admin.post(f"{CAMPAIGNS}/{campaign_id}/send-sms-batch")
    assert second.status_code == 409
    assert len(fake_applink.sent) == 1


def test_a_batch_resumes_where_it_stopped(
    admin: TestClient,
    make_user: MakeUser,
    fake_applink: FakeAppLink,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Batches exist so a send survives the API sleeping halfway through."""
    monkeypatch.setattr(get_settings(), "sms_batch_size", 2)
    for index in range(5):
        opted_in(make_user, email=f"p{index}@test.bd", phone=f"+880191234567{index}")
    campaign_id = create(admin)
    admin.post(f"{CAMPAIGNS}/{campaign_id}/send")

    progress = []
    for _ in range(3):
        progress.append(admin.post(f"{CAMPAIGNS}/{campaign_id}/send-sms-batch").json())

    assert [step["sent"] for step in progress] == [2, 2, 1]
    assert [step["remaining"] for step in progress] == [3, 1, 0]
    assert len(fake_applink.sent) == 5
    # Every recipient sent exactly once.
    assert len(set(fake_applink.sent)) == 5


def test_consent_is_rechecked_at_send_time(
    admin: TestClient,
    make_user: MakeUser,
    fake_applink: FakeAppLink,
    client_for: Callable[[str], TestClient],
    db: Session,
) -> None:
    """Someone who opts out between `send` and the batch must not receive the SMS."""
    opted_in(make_user, email="p@test.bd")
    campaign_id = create(admin)
    admin.post(f"{CAMPAIGNS}/{campaign_id}/send")

    client_for("p@test.bd").put(PREFERENCES, json={"informative": False})
    result = admin.post(f"{CAMPAIGNS}/{campaign_id}/send-sms-batch").json()

    assert result == {"sent": 0, "failed": 0, "skipped": 1, "remaining": 0}
    assert fake_applink.sent == []
    recipient = db.scalar(select(CampaignRecipient))
    assert recipient is not None and recipient.sms_state == SmsState.skipped_no_consent


# --- language, pacing and caps --------------------------------------------------------------


def test_each_user_gets_the_sms_in_their_own_language(
    admin: TestClient, make_user: MakeUser, fake_applink: FakeAppLink
) -> None:
    opted_in(make_user, email="bn@test.bd", phone="+8801912345670", preferred_locale=Locale.bn)
    opted_in(make_user, email="en@test.bd", phone="+8801912345671", preferred_locale=Locale.en)
    campaign_id = create(admin)
    admin.post(f"{CAMPAIGNS}/{campaign_id}/send")

    admin.post(f"{CAMPAIGNS}/{campaign_id}/send-sms-batch")

    messages = dict(fake_applink.sent)
    # Sent to AppLink's id for each parent, never the plain number (ShohoBD refuses those).
    assert messages[masked("+8801912345670")] == draft_body()["sms_text_bn"]
    assert messages[masked("+8801912345671")] == draft_body()["sms_text_en"]


def test_our_daily_cap_stops_a_batch(
    admin: TestClient,
    make_user: MakeUser,
    fake_applink: FakeAppLink,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opted_in(make_user, email="a@test.bd", phone="+8801912345670")
    opted_in(make_user, email="b@test.bd", phone="+8801912345671")
    monkeypatch.setattr(get_settings(), "sms_batch_size", 1)
    monkeypatch.setattr(get_settings(), "sms_daily_cap", 1)
    campaign_id = create(admin)
    admin.post(f"{CAMPAIGNS}/{campaign_id}/send")
    assert admin.post(f"{CAMPAIGNS}/{campaign_id}/send-sms-batch").json()["sent"] == 1

    capped = admin.post(f"{CAMPAIGNS}/{campaign_id}/send-sms-batch")

    assert capped.status_code == 429
    assert error_code(capped) == "sms_daily_cap_reached"
    assert len(fake_applink.sent) == 1


def test_the_operators_daily_limit_stops_a_batch(
    admin: TestClient, make_user: MakeUser, fake_applink: FakeAppLink, db: Session
) -> None:
    """E1319 means the rest of the batch would fail too, so it stops instead of burning it."""
    for index in range(4):
        opted_in(make_user, email=f"p{index}@test.bd", phone=f"+880191234567{index}")
    fake_applink.fail_after = 1
    campaign_id = create(admin)
    admin.post(f"{CAMPAIGNS}/{campaign_id}/send")

    response = admin.post(f"{CAMPAIGNS}/{campaign_id}/send-sms-batch")

    assert response.status_code == 429
    assert error_code(response) == "sms_daily_cap_reached"
    # One sent, one failed on E1319, and the rest left queued for later rather than attempted.
    assert len(fake_applink.sent) == 2
    states = db.scalars(select(CampaignRecipient.sms_state)).all()
    assert sorted(states) == sorted(
        [SmsState.sent, SmsState.failed, SmsState.queued, SmsState.queued]
    )
    campaign = db.get(Campaign, campaign_id)
    assert campaign is not None and campaign.status == CampaignStatus.sending


def test_a_parent_applink_cannot_reach_yet_is_skipped(
    admin: TestClient, make_user: MakeUser, fake_applink: FakeAppLink, db: Session
) -> None:
    """Opted in, on Banglalink, but never connected: ShohoBD accepts no plain number."""
    opted_in(make_user, email="a@test.bd", connected=False)
    campaign_id = create(admin)

    body = admin.post(f"{CAMPAIGNS}/{campaign_id}/send").json()

    assert body["reach"]["sms_queued"] == 0
    assert body["reach"]["skipped"] == {"skipped_not_connected": 1}
    assert db.scalar(select(CampaignRecipient.sms_state)) == SmsState.skipped_not_connected


def test_an_unsubscribed_parent_is_forgotten(
    admin: TestClient, make_user: MakeUser, fake_applink: FakeAppLink, db: Session
) -> None:
    """E1951 on a stored id: they left ShohoBD, so stop addressing them until they reconnect."""
    parent = opted_in(make_user, email="a@test.bd", phone="+8801912345670")
    fake_applink.error = applink.AppLinkStatusError("E1951", "User Already UnRegistered")
    campaign_id = create(admin)
    admin.post(f"{CAMPAIGNS}/{campaign_id}/send")

    result = admin.post(f"{CAMPAIGNS}/{campaign_id}/send-sms-batch").json()

    assert result["failed"] == 1
    db.expire_all()
    assert db.get(User, parent.id).applink_subscriber_id is None  # type: ignore[union-attr]


def test_a_failed_send_is_recorded_and_the_batch_continues(
    admin: TestClient, make_user: MakeUser, fake_applink: FakeAppLink, db: Session
) -> None:
    opted_in(make_user, email="a@test.bd", phone="+8801912345670")
    opted_in(make_user, email="b@test.bd", phone="+8801912345671")
    fake_applink.error = applink.AppLinkStatusError("E1603", "temporary")
    campaign_id = create(admin)
    admin.post(f"{CAMPAIGNS}/{campaign_id}/send")

    result = admin.post(f"{CAMPAIGNS}/{campaign_id}/send-sms-batch").json()

    assert result["failed"] == 2
    assert result["remaining"] == 0
    states = db.scalars(select(CampaignRecipient.sms_state)).all()
    assert set(states) == {SmsState.failed}
    codes = db.scalars(select(CampaignRecipient.sms_status_code)).all()
    assert set(codes) == {"E1603"}


# --- cancelling -----------------------------------------------------------------------------


def test_cancel_drops_queued_messages_and_leaves_sent_ones(
    admin: TestClient,
    make_user: MakeUser,
    fake_applink: FakeAppLink,
    monkeypatch: pytest.MonkeyPatch,
    db: Session,
) -> None:
    monkeypatch.setattr(get_settings(), "sms_batch_size", 1)
    opted_in(make_user, email="a@test.bd", phone="+8801912345670")
    opted_in(make_user, email="b@test.bd", phone="+8801912345671")
    campaign_id = create(admin)
    admin.post(f"{CAMPAIGNS}/{campaign_id}/send")
    admin.post(f"{CAMPAIGNS}/{campaign_id}/send-sms-batch")

    cancelled = admin.post(f"{CAMPAIGNS}/{campaign_id}/cancel")

    assert cancelled.status_code == 200
    assert cancelled.json()["dropped"] == 1
    states = sorted(db.scalars(select(CampaignRecipient.sms_state)).all())
    assert states == sorted([SmsState.sent, SmsState.cancelled])
    # Already-sent messages cannot be recalled, and the count reflects that.
    assert len(fake_applink.sent) == 1
    assert admin.post(f"{CAMPAIGNS}/{campaign_id}/send-sms-batch").status_code == 409


# --- drafts ---------------------------------------------------------------------------------


def test_an_incomplete_draft_cannot_be_sent(admin: TestClient, make_user: MakeUser) -> None:
    """Both languages always, so nobody receives a notice they cannot read (CLAUDE.md §6)."""
    opted_in(make_user, email="p@test.bd")
    campaign_id = create(admin, send_sms=True, sms_text_bn="", sms_text_en="")

    response = admin.post(f"{CAMPAIGNS}/{campaign_id}/send")

    assert response.status_code == 422
    assert error_code(response) == "campaign_incomplete"
    assert "sms_text_bn" in response.json()["error"]["detail"]["fields"]


def test_only_a_draft_can_be_edited_or_deleted(
    admin: TestClient, make_user: MakeUser, fake_applink: FakeAppLink
) -> None:
    opted_in(make_user, email="p@test.bd")
    campaign_id = create(admin, send_sms=False)
    assert admin.patch(f"{CAMPAIGNS}/{campaign_id}", json={"title_en": "Edited"}).status_code == 200
    admin.post(f"{CAMPAIGNS}/{campaign_id}/send")

    assert admin.patch(f"{CAMPAIGNS}/{campaign_id}", json={"title_en": "Late"}).status_code == 409
    assert admin.delete(f"{CAMPAIGNS}/{campaign_id}").status_code == 409


def test_switching_away_from_district_clears_it(admin: TestClient) -> None:
    campaign_id = create(admin, audience="district", district="sylhet")

    body = admin.patch(f"{CAMPAIGNS}/{campaign_id}", json={"audience": "everyone"}).json()

    assert body["district"] is None


def test_a_missing_campaign_is_404(admin: TestClient) -> None:
    assert admin.get(f"{CAMPAIGNS}/9999").status_code == 404
    assert admin.post(f"{CAMPAIGNS}/9999/send").status_code == 404


# --- without AppLink -----------------------------------------------------------------------


def test_in_app_delivery_works_without_applink(
    admin: TestClient, make_user: MakeUser, db: Session
) -> None:
    """The whole in-app half must work before the app is approved (docs/DEPLOY.md)."""
    opted_in(make_user, email="p@test.bd")
    campaign_id = create(admin, send_sms=False)

    response = admin.post(f"{CAMPAIGNS}/{campaign_id}/send")

    assert response.status_code == 200
    assert db.scalar(select(func.count()).select_from(Notification)) == 1


def test_an_sms_batch_without_applink_reports_unavailable(
    admin: TestClient, make_user: MakeUser
) -> None:
    opted_in(make_user, email="p@test.bd")
    campaign_id = create(admin)
    admin.post(f"{CAMPAIGNS}/{campaign_id}/send")

    response = admin.post(f"{CAMPAIGNS}/{campaign_id}/send-sms-batch")

    assert response.status_code == 503
    assert error_code(response) == "sms_unavailable"


# --- access control -------------------------------------------------------------------------


ENDPOINTS = [
    ("GET", CAMPAIGNS),
    ("POST", CAMPAIGNS),
    ("GET", f"{CAMPAIGNS}/1"),
    ("PATCH", f"{CAMPAIGNS}/1"),
    ("DELETE", f"{CAMPAIGNS}/1"),
    ("POST", f"{CAMPAIGNS}/1/preview"),
    ("POST", f"{CAMPAIGNS}/1/send"),
    ("POST", f"{CAMPAIGNS}/1/send-sms-batch"),
    ("POST", f"{CAMPAIGNS}/1/cancel"),
]


@pytest.mark.parametrize(("method", "path"), ENDPOINTS)
@pytest.mark.parametrize("role", [Role.parent, Role.teacher, Role.specialist])
def test_only_an_admin_may_touch_campaigns(
    client_for: Callable[[str], TestClient],
    make_user: MakeUser,
    method: str,
    path: str,
    role: Role,
) -> None:
    extra = {"organisation": "School"} if role == Role.teacher else {}
    make_user(role, email=f"{role.value}@test.bd", **extra)
    as_role = client_for(f"{role.value}@test.bd")

    response = as_role.request(method, path, json=draft_body())

    assert response.status_code == 403, f"{method} {path} as {role.value}"


@pytest.mark.parametrize(("method", "path"), ENDPOINTS)
def test_signed_out_cannot_touch_campaigns(client: TestClient, method: str, path: str) -> None:
    assert client.request(method, path, json=draft_body()).status_code == 401


# --- the user's own switches ----------------------------------------------------------------


def test_both_channels_start_off(
    client_for: Callable[[str], TestClient], make_user: MakeUser
) -> None:
    make_user(Role.parent, email="p@test.bd", phone=BANGLALINK)

    me = client_for("p@test.bd").get("/api/v1/me").json()

    assert me["sms_informative_opt_in_at"] is None
    assert me["sms_promotional_opt_in_at"] is None


def test_the_switches_are_independent(
    client_for: Callable[[str], TestClient], make_user: MakeUser
) -> None:
    make_user(Role.parent, email="p@test.bd", phone=BANGLALINK)
    as_parent = client_for("p@test.bd")

    body = as_parent.put(PREFERENCES, json={"informative": True}).json()

    assert body["sms_informative_opt_in_at"] is not None
    assert body["sms_promotional_opt_in_at"] is None


def test_opting_in_again_clears_an_earlier_stop(
    client_for: Callable[[str], TestClient], make_user: MakeUser
) -> None:
    opted_in(make_user, email="p@test.bd", informative=False, stopped=True)
    as_parent = client_for("p@test.bd")

    body = as_parent.put(PREFERENCES, json={"informative": True}).json()

    assert body["sms_stopped_at"] is None
    assert body["sms_informative_opt_in_at"] is not None


def test_the_district_can_be_set_and_cleared(
    client_for: Callable[[str], TestClient], make_user: MakeUser
) -> None:
    make_user(Role.parent, email="p@test.bd")
    as_parent = client_for("p@test.bd")

    assert as_parent.put(PREFERENCES, json={"district": "sylhet"}).json()["district"] == "sylhet"
    assert as_parent.put(PREFERENCES, json={"district": None}).json()["district"] is None
    # Omitting the field leaves it alone.
    as_parent.put(PREFERENCES, json={"district": "khulna"})
    assert as_parent.put(PREFERENCES, json={"informative": True}).json()["district"] == "khulna"


def test_an_unknown_district_is_refused_from_settings(
    client_for: Callable[[str], TestClient], make_user: MakeUser
) -> None:
    make_user(Role.parent, email="p@test.bd")

    response = client_for("p@test.bd").put(PREFERENCES, json={"district": "atlantis"})

    assert response.status_code == 422
    assert error_code(response) == "unknown_district"


def test_the_district_list_covers_all_64(client: TestClient) -> None:
    body = client.get("/api/v1/districts").json()

    assert len(body) == 8
    assert sum(len(codes) for codes in body.values()) == 64
    assert "dhaka" in body["dhaka"]
    assert "coxs-bazar" in body["chattogram"]
