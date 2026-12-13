"""Reaching a user through AppLink on a masked-number application (app/core/subscribers.py).

ShohoBD names subscribers by an opaque id and accepts no plain number for SMS or charging, so
the id from `/otp/verify` is kept per user. These cover connecting from Settings, and the two
callbacks that find a user by that id. AppLink is faked; nothing here sends anything.
"""

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.applink import client as applink
from app.core.config import get_settings
from app.models import Role, User
from app.models.base import utcnow
from tests.conftest import MakeUser

CONNECT = "/api/v1/me/sms-connection"
VERIFY = "/api/v1/me/sms-connection/verify"
PHONE = "+8801912345678"
# The shape of a real ShohoBD id: base64 of "<sha256 hex>:banglalink", 104 characters.
MASKED = (
    "tel:ODllZjNiYTEzYTk4MWM0NzkyYzJlZjYwZTc5YmNhYmNiYTFiYTMxMDFkZDRlMjlh"
    "YTA1YjI3NWRkNjNiNjRkNzpiYW5nbGFsaW5r"
)
CODE = "482913"
SECRET = "webhook-secret-for-tests"


@dataclass
class FakeOtp:
    requested: list[str] = field(default_factory=list)
    verified: list[tuple[str, str]] = field(default_factory=list)
    request_error: Exception | None = None
    subscriber_id: str = MASKED

    def request_otp(self, subscriber_id: str) -> applink.OtpRequest:
        self.requested.append(subscriber_id)
        if self.request_error is not None:
            raise self.request_error
        return applink.OtpRequest(reference_no=f"REF{len(self.requested)}")

    def verify_otp(self, reference_no: str, otp: str) -> applink.OtpVerify:
        self.verified.append((reference_no, otp))
        if otp != CODE:
            raise applink.AppLinkStatusError("E1850", "Invalid OTP")
        return applink.OtpVerify(subscription_status="REGISTERED", subscriber_id=self.subscriber_id)


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeOtp]:
    fake = FakeOtp()
    settings = get_settings()
    monkeypatch.setattr(settings, "applink_application_id", "APP_000375")
    monkeypatch.setattr(settings, "applink_password", "secret")
    monkeypatch.setattr(settings, "applink_webhook_secret", SECRET)
    monkeypatch.setattr(applink, "request_otp", fake.request_otp)
    monkeypatch.setattr(applink, "verify_otp", fake.verify_otp)
    yield fake


@pytest.fixture
def parent(make_user: MakeUser) -> User:
    return make_user(Role.parent, email="parent@test.bd", phone=PHONE)


@pytest.fixture
def as_parent(client_for: Any, parent: User) -> TestClient:
    return client_for("parent@test.bd")  # type: ignore[no-any-return]


def error_code(response: Any) -> str:
    return response.json()["error"]["code"]  # type: ignore[no-any-return]


# --- connecting from Settings ---------------------------------------------------------------


def test_the_column_holds_a_real_shaped_id() -> None:
    # SQLite ignores VARCHAR lengths, so only this catches an id Postgres would refuse.
    length = User.__table__.c.applink_subscriber_id.type.length
    assert length is not None and length >= len(MASKED) + 50


def test_connecting_keeps_applinks_id_and_never_shows_it(
    as_parent: TestClient, parent: User, fake: FakeOtp, db: Session
) -> None:
    assert as_parent.get("/api/v1/me").json()["sms_connected"] is False

    started = as_parent.post(CONNECT)
    assert started.status_code == 200, started.text
    # AppLink's code goes to the plain number; only its answer carries the id.
    assert fake.requested == ["tel:8801912345678"]

    done = as_parent.post(VERIFY, json={"token": started.json()["token"], "otp": CODE})

    assert done.status_code == 200, done.text
    assert done.json()["sms_connected"] is True
    assert MASKED not in done.text
    db.expire_all()
    user = db.get(User, parent.id)
    assert user is not None
    assert user.applink_subscriber_id == MASKED
    assert user.phone_verified_at is not None


def test_a_wrong_code_connects_nothing(
    as_parent: TestClient, parent: User, fake: FakeOtp, db: Session
) -> None:
    token = as_parent.post(CONNECT).json()["token"]

    response = as_parent.post(VERIFY, json={"token": token, "otp": "000000"})

    assert response.status_code == 400
    assert error_code(response) == "otp_invalid"
    db.expire_all()
    assert db.get(User, parent.id).applink_subscriber_id is None  # type: ignore[union-attr]


def test_a_double_tap_sends_one_code(as_parent: TestClient, parent: User, fake: FakeOtp) -> None:
    first = as_parent.post(CONNECT).json()["token"]
    second = as_parent.post(CONNECT).json()["token"]

    assert first == second
    assert len(fake.requested) == 1


def test_someone_elses_code_is_no_use(
    as_parent: TestClient,
    client_for: Any,
    make_user: MakeUser,
    parent: User,
    fake: FakeOtp,
    db: Session,
) -> None:
    make_user(Role.parent, email="other@test.bd", phone="+8801498765432")
    token = client_for("other@test.bd").post(CONNECT).json()["token"]

    response = as_parent.post(VERIFY, json={"token": token, "otp": CODE})

    assert response.status_code == 410
    assert fake.verified == []


def test_an_already_connected_user_sends_nothing(
    as_parent: TestClient, parent: User, fake: FakeOtp, db: Session
) -> None:
    parent.applink_subscriber_id = MASKED
    db.commit()

    response = as_parent.post(CONNECT)

    assert response.status_code == 409
    assert error_code(response) == "sms_already_connected"
    assert fake.requested == []


@pytest.mark.parametrize(
    ("phone", "expected"),
    [(None, "sms_no_phone"), ("+8801712345678", "otp_operator_unsupported")],
)
def test_only_a_banglalink_number_can_connect(
    as_parent: TestClient,
    parent: User,
    fake: FakeOtp,
    db: Session,
    phone: str | None,
    expected: str,
) -> None:
    parent.phone = phone
    db.commit()

    response = as_parent.post(CONNECT)

    assert response.status_code == 400
    assert error_code(response) == expected
    assert fake.requested == []


def test_subscribed_without_a_known_id_says_how_to_recover(
    as_parent: TestClient, parent: User, fake: FakeOtp
) -> None:
    fake.request_error = applink.AppLinkStatusError("E1351", "user already registered")

    response = as_parent.post(CONNECT)

    assert response.status_code == 409
    assert error_code(response) == "sms_already_subscribed"


def test_an_id_moves_to_the_account_that_proved_it(
    as_parent: TestClient, make_user: MakeUser, parent: User, fake: FakeOtp, db: Session
) -> None:
    """One AppLink id, one account: a number that changed hands stops reaching the old one."""
    previous = make_user(
        Role.parent, email="old@test.bd", phone="+8801498765432", applink_subscriber_id=MASKED
    )
    token = as_parent.post(CONNECT).json()["token"]

    assert as_parent.post(VERIFY, json={"token": token, "otp": CODE}).status_code == 200

    db.expire_all()
    assert db.get(User, previous.id).applink_subscriber_id is None  # type: ignore[union-attr]
    assert db.get(User, parent.id).applink_subscriber_id == MASKED  # type: ignore[union-attr]


def test_connecting_needs_sign_in(client: TestClient, fake: FakeOtp) -> None:
    assert client.post(CONNECT).status_code == 401
    assert fake.requested == []


# --- callbacks find the user by the id ------------------------------------------------------


def webhook(client: TestClient, path: str, payload: dict[str, Any]) -> None:
    response = client.post(f"/api/v1/sms/{path}?k={SECRET}", json=payload)
    assert response.status_code == 200, response.text


def test_a_stop_from_a_masked_address_reaches_the_user(
    client: TestClient, make_user: MakeUser, fake: FakeOtp, db: Session
) -> None:
    user = make_user(
        Role.parent,
        email="p@test.bd",
        phone=PHONE,
        applink_subscriber_id=MASKED,
        sms_informative_opt_in_at=utcnow(),
    )

    webhook(client, "inbound", {"sourceAddress": MASKED, "message": "sjbd STOP"})

    db.expire_all()
    assert db.get(User, user.id).sms_stopped_at is not None  # type: ignore[union-attr]


def test_an_unsubscribe_notice_forgets_the_id(
    client: TestClient, make_user: MakeUser, fake: FakeOtp, db: Session
) -> None:
    user = make_user(Role.parent, email="p@test.bd", phone=PHONE, applink_subscriber_id=MASKED)
    notice = {"subscriberId": MASKED, "frequency": "daily", "version": "1.0"}

    webhook(client, "subscription-notifications", {**notice, "status": "REGISTERED"})
    db.expire_all()
    assert db.get(User, user.id).applink_subscriber_id == MASKED  # type: ignore[union-attr]

    # AppLink's own sample spells it with a trailing dot.
    webhook(client, "subscription-notifications", {**notice, "status": "UNREGISTERED."})
    db.expire_all()
    assert db.get(User, user.id).applink_subscriber_id is None  # type: ignore[union-attr]
