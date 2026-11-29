"""AppLink's three callbacks to us (COMPANION_SPEC §17, app/routers/sms.py).

These are unauthenticated endpoints on the public internet. The tests that matter most are the
ones asserting what a payload *cannot* do: no password changes, no sessions, no opting anybody
in. A forged callback may cost someone their marketing messages and nothing more.
"""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import (
    AppLinkEvent,
    AppLinkEventKind,
    Campaign,
    CampaignAudience,
    CampaignKind,
    CampaignRecipient,
    CampaignStatus,
    ConsentSource,
    RefreshToken,
    Role,
    SmsConsentEvent,
    SmsState,
    User,
)
from app.models.base import utcnow
from tests.conftest import PASSWORD, MakeUser

SECRET = "webhook-secret-for-tests"
INBOUND = "/api/v1/sms/inbound"
SUBSCRIPTION = "/api/v1/sms/subscription-notifications"
REPORTS = "/api/v1/sms/delivery-reports"

PHONE = "+8801912345678"
SUBSCRIBER = "tel:8801912345678"


@pytest.fixture(autouse=True)
def webhook_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "applink_webhook_secret", SECRET)


def post(client: TestClient, path: str, payload: dict[str, Any], key: str = SECRET) -> Any:
    return client.post(f"{path}?k={key}", json=payload)


@pytest.fixture
def subscriber(make_user: MakeUser) -> User:
    now = utcnow()
    return make_user(
        Role.parent,
        email="parent@test.bd",
        phone=PHONE,
        sms_informative_opt_in_at=now,
        sms_promotional_opt_in_at=now,
    )


# --- the secret is the only authenticity we have --------------------------------------------


@pytest.mark.parametrize("path", [INBOUND, SUBSCRIPTION, REPORTS])
def test_a_wrong_or_missing_secret_is_a_404(client: TestClient, path: str, db: Session) -> None:
    """404 rather than 403, so a bad guess doesn't confirm the endpoint exists."""
    assert post(client, path, {}, key="guessed").status_code == 404
    assert client.post(path, json={}).status_code == 404
    assert db.scalar(select(func.count()).select_from(AppLinkEvent)) == 0


@pytest.mark.parametrize("path", [INBOUND, SUBSCRIPTION, REPORTS])
def test_without_a_configured_secret_the_endpoints_are_off(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    """An endpoint that can't tell a real callback from a forged one is better switched off."""
    monkeypatch.setattr(get_settings(), "applink_webhook_secret", "")

    assert post(client, path, {}, key="").status_code == 404
    assert post(client, path, {}).status_code == 404


# --- always ack, whatever arrives -----------------------------------------------------------


@pytest.mark.parametrize("path", [INBOUND, SUBSCRIPTION, REPORTS])
@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"unexpected": "shape"},
        {"subscriberId": 12345},
        {"message": None},
        {"subscriberId": SUBSCRIBER, "message": ""},
    ],
)
def test_garbage_is_acknowledged_not_rejected(
    client: TestClient, path: str, payload: dict[str, Any], db: Session
) -> None:
    """AppLink retries anything but a 200, and a retry loop on a bad payload helps nobody."""
    response = post(client, path, payload)

    assert response.status_code == 200
    assert response.json() == {"statusCode": "S1000", "statusDetail": "Success"}
    assert db.scalar(select(func.count()).select_from(AppLinkEvent)) == 1


@pytest.mark.parametrize(
    ("path", "kind"),
    [
        (INBOUND, AppLinkEventKind.sms_inbound),
        (SUBSCRIPTION, AppLinkEventKind.subscription_notification),
        (REPORTS, AppLinkEventKind.delivery_report),
    ],
)
def test_each_callback_records_exactly_one_event(
    client: TestClient, path: str, kind: AppLinkEventKind, db: Session
) -> None:
    post(client, path, {"subscriberId": SUBSCRIBER, "status": "REGISTERED"})

    event = db.scalar(select(AppLinkEvent))
    assert event is not None
    assert event.kind == kind
    assert event.subscriber_hash is not None
    assert event.forwarded_ip_hash is not None


def test_the_stored_payload_has_the_number_redacted(client: TestClient, db: Session) -> None:
    """CLAUDE.md §11: no real personal data kept in logs."""
    post(client, SUBSCRIPTION, {"subscriberId": SUBSCRIBER, "note": "hello"})

    event = db.scalar(select(AppLinkEvent))
    assert event is not None
    assert event.payload_json["subscriberId"] == "tel:88*********78"
    assert "8801912345678" not in str(event.payload_json)
    # The hash still allows matching the same number across events.
    assert event.subscriber_hash != ""


# --- STOP is the one thing a callback may change --------------------------------------------


@pytest.mark.parametrize(
    "message",
    [
        "STOP",
        "stop",
        " Stop ",
        "STOP please",
        "unsub",
        "UNSUBSCRIBE",
        "off",
        "cancel",
        "বন্ধ",
        "না",
        "sjbd STOP",
        "SJBD বন্ধ",
    ],
)
def test_a_stop_text_withdraws_both_channels(
    client: TestClient, subscriber: User, db: Session, message: str
) -> None:
    post(client, INBOUND, {"sourceAddress": SUBSCRIBER, "message": message})

    db.expire_all()
    user = db.get(User, subscriber.id)
    assert user is not None
    assert user.sms_stopped_at is not None
    assert user.sms_informative_opt_in_at is None
    assert user.sms_promotional_opt_in_at is None
    event = db.scalar(select(SmsConsentEvent))
    assert event is not None
    assert event.source == ConsentSource.sms_stop
    assert (
        event.detail_json["keyword"]
        == message.lower().split()[-1 if message.lower().startswith("sjbd") else 0]
    )


@pytest.mark.parametrize(
    "message", ["hello", "what is this", "STOPPED", "information please", "sjbd", "sjbd hello"]
)
def test_an_ordinary_text_changes_nothing(
    client: TestClient, subscriber: User, db: Session, message: str
) -> None:
    post(client, INBOUND, {"sourceAddress": SUBSCRIBER, "message": message})

    db.expire_all()
    user = db.get(User, subscriber.id)
    assert user is not None
    assert user.sms_stopped_at is None
    assert user.sms_informative_opt_in_at is not None
    assert db.scalar(select(func.count()).select_from(SmsConsentEvent)) == 0


def test_a_callback_can_never_opt_anybody_in(
    client: TestClient, make_user: MakeUser, db: Session
) -> None:
    """The reason acting on STOP is safe: the only direction available is off."""
    user = make_user(Role.parent, email="p@test.bd", phone=PHONE)

    for message in ("START", "SUBSCRIBE", "YES", "ON", "informative"):
        post(client, INBOUND, {"sourceAddress": SUBSCRIBER, "message": message})
    post(client, SUBSCRIPTION, {"subscriberId": SUBSCRIBER, "status": "REGISTERED"})

    db.expire_all()
    refreshed = db.get(User, user.id)
    assert refreshed is not None
    assert refreshed.sms_informative_opt_in_at is None
    assert refreshed.sms_promotional_opt_in_at is None


def test_a_stop_for_an_unknown_number_is_recorded_and_ignored(
    client: TestClient, db: Session
) -> None:
    response = post(client, INBOUND, {"sourceAddress": "tel:8801999999999", "message": "STOP"})

    assert response.status_code == 200
    assert db.scalar(select(func.count()).select_from(AppLinkEvent)) == 1
    assert db.scalar(select(func.count()).select_from(SmsConsentEvent)) == 0


def test_repeating_stop_records_the_change_once(
    client: TestClient, subscriber: User, db: Session
) -> None:
    post(client, INBOUND, {"sourceAddress": SUBSCRIBER, "message": "STOP"})
    post(client, INBOUND, {"sourceAddress": SUBSCRIBER, "message": "STOP"})

    assert db.scalar(select(func.count()).select_from(SmsConsentEvent)) == 1
    assert db.scalar(select(func.count()).select_from(AppLinkEvent)) == 2


# --- what no callback may ever do -----------------------------------------------------------


@pytest.mark.parametrize("path", [INBOUND, SUBSCRIPTION, REPORTS])
def test_no_callback_touches_credentials_or_sessions(
    client: TestClient, subscriber: User, db: Session, path: str
) -> None:
    """This is the shape of endpoint that becomes an auth bypass, so it is pinned down."""
    before = subscriber.password_hash

    response = post(
        client,
        path,
        {
            "subscriberId": SUBSCRIBER,
            "message": "STOP",
            # Everything an attacker might hope the handler reads.
            "password": "newpassword1",
            "must_change_password": False,
            "role": "admin",
            "is_active": True,
            "phone_verified_at": "2026-01-01T00:00:00Z",
        },
    )

    assert response.status_code == 200
    assert not response.cookies
    db.expire_all()
    user = db.get(User, subscriber.id)
    assert user is not None
    assert user.password_hash == before
    assert user.role == Role.parent
    # A verified phone is something only a real OTP grants.
    assert user.phone_verified_at is None
    assert not user.must_change_password
    assert db.scalar(select(func.count()).select_from(RefreshToken)) == 0


def test_the_old_password_still_works_after_a_callback(
    client: TestClient, subscriber: User
) -> None:
    post(client, INBOUND, {"sourceAddress": SUBSCRIBER, "message": "STOP", "password": "hacked1"})

    login = client.post(
        "/api/v1/auth/login", json={"identifier": "parent@test.bd", "password": PASSWORD}
    )
    assert login.status_code == 200


# --- delivery reports -----------------------------------------------------------------------


@pytest.fixture
def sent_recipient(db: Session, make_user: MakeUser) -> CampaignRecipient:
    admin = make_user(Role.admin, email="admin@test.bd")
    user = make_user(Role.parent, email="p@test.bd", phone=PHONE)
    campaign = Campaign(
        kind=CampaignKind.informative,
        source_name="Shohojatri",
        title_bn="শিরোনাম",
        title_en="Title",
        body_bn="বার্তা",
        body_en="Body",
        sms_text_bn="বার্তা",
        sms_text_en="Body",
        audience=CampaignAudience.everyone,
        roles=["parent"],
        send_sms=True,
        status=CampaignStatus.sending,
        created_by=admin.id,
    )
    db.add(campaign)
    db.flush()
    recipient = CampaignRecipient(
        campaign_id=campaign.id,
        user_id=user.id,
        notified_at=utcnow(),
        sms_state=SmsState.sent,
        sms_reference_no="SMS1",
        sms_sent_at=utcnow(),
    )
    db.add(recipient)
    db.commit()
    return recipient


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("DELIVERED", SmsState.delivered),
        ("delivered", SmsState.delivered),
        ("DELIVRD", SmsState.delivered),
        ("UNDELIV", SmsState.undelivered),
        ("UNDELIVERED", SmsState.undelivered),
        ("EXPIRED", SmsState.undelivered),
        ("REJECTED", SmsState.undelivered),
        ("", SmsState.undelivered),
    ],
)
def test_a_report_moves_that_one_row(
    client: TestClient,
    sent_recipient: CampaignRecipient,
    db: Session,
    status: str,
    expected: SmsState,
) -> None:
    post(client, REPORTS, {"requestId": "SMS1", "deliveryStatus": status})

    db.expire_all()
    recipient = db.get(CampaignRecipient, sent_recipient.id)
    assert recipient is not None
    assert recipient.sms_state == expected
    assert recipient.sms_report_at is not None


def test_a_report_for_an_unknown_reference_is_ignored(
    client: TestClient, sent_recipient: CampaignRecipient, db: Session
) -> None:
    response = post(client, REPORTS, {"referenceNo": "NOT-OURS", "deliveryStatus": "DELIVERED"})

    assert response.status_code == 200
    db.expire_all()
    recipient = db.get(CampaignRecipient, sent_recipient.id)
    assert recipient is not None and recipient.sms_state == SmsState.sent
    # Kept for debugging even though it matched nothing.
    assert db.scalar(select(func.count()).select_from(AppLinkEvent)) == 1


@pytest.mark.parametrize("state", [SmsState.cancelled, SmsState.failed, SmsState.skipped_stopped])
def test_a_late_report_cannot_resurrect_a_row_we_never_sent(
    client: TestClient, sent_recipient: CampaignRecipient, db: Session, state: SmsState
) -> None:
    sent_recipient.sms_state = state
    db.commit()

    post(client, REPORTS, {"referenceNo": "SMS1", "deliveryStatus": "DELIVERED"})

    db.expire_all()
    recipient = db.get(CampaignRecipient, sent_recipient.id)
    assert recipient is not None and recipient.sms_state == state


def test_a_report_does_not_need_login(
    client: TestClient, sent_recipient: CampaignRecipient
) -> None:
    """AppLink has no account here; the secret in the URL is the whole gate."""
    response = post(client, REPORTS, {"referenceNo": "SMS1", "deliveryStatus": "DELIVERED"})
    assert response.status_code == 200


# --- flooding -------------------------------------------------------------------------------


def test_a_flood_is_rate_limited(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.core.applink_webhooks as webhooks

    monkeypatch.setattr(webhooks, "WEBHOOK_HITS_PER_HOUR", 3)

    codes = [post(client, SUBSCRIPTION, {}).status_code for _ in range(5)]

    assert codes[:3] == [200, 200, 200]
    assert codes[3:] == [429, 429]


def test_the_api_key_in_a_subscription_notification_is_never_stored(
    client: TestClient, db: Session
) -> None:
    """AppLink puts our own password in this callback's body (Applink skill, 07-callbacks)."""
    post(
        client,
        SUBSCRIPTION,
        {
            "timeStamp": "20261129082110",
            "version": "1.0",
            "applicationId": "APP_000375",
            "password": "the-real-api-key",
            "subscriberId": SUBSCRIBER,
            "frequency": "monthly",
            "status": "REGISTERED",
        },
    )

    event = db.scalar(select(AppLinkEvent))
    assert event is not None
    assert "password" not in event.payload_json
    assert "the-real-api-key" not in str(event.payload_json)
    assert event.payload_json["status"] == "REGISTERED"


@pytest.mark.parametrize("status", ["ACCEPTED", "ACCEPTD", "UNKNOWN"])
def test_an_interim_report_leaves_the_row_sent(
    client: TestClient, sent_recipient: CampaignRecipient, db: Session, status: str
) -> None:
    """ACCEPTED means the network took it, not that it arrived, nor that it failed."""
    post(client, REPORTS, {"requestId": "SMS1", "deliveryStatus": status})

    db.expire_all()
    recipient = db.get(CampaignRecipient, sent_recipient.id)
    assert recipient is not None
    assert recipient.sms_state == SmsState.sent
    assert recipient.sms_report_at is None
