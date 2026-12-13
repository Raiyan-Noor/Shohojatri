"""Mobile-balance payments through AppLink CaaS (COMPANION_SPEC §18, app/core/caas.py).

The client tests check our request bodies against the contract hSenid publishes (the Applink
skill's catalog); the flow tests fake AppLink and pin the two rules that protect a parent's
money: nothing is `charged` without a notification for the full amount, and no failure or
timeout ever starts a second debit.
"""

import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.applink import client as applink
from app.core import caas
from app.core.caas_products import Product
from app.core.config import Settings, get_settings
from app.models import AppLinkEvent, AppLinkEventKind, CaasCharge, CaasChargeState, Role, User
from tests.conftest import MakeUser

PRODUCTS = "/api/v1/payments/products"
START = "/api/v1/payments/mobile"
NOTIFY = "/api/v1/caas/charging-notification"
SECRET = "hook-secret"
PHONE = "+8801912345678"
SUBSCRIBER = "tel:8801912345678"
# What AppLink knows the parent by on ShohoBD, a masked-number application (core/subscribers.py).
# The shape of a real ShohoBD id: base64 of "<sha256 hex>:banglalink", 104 characters.
MASKED = (
    "tel:ODllZjNiYTEzYTk4MWM0NzkyYzJlZjYwZTc5YmNhYmNiYTFiYTMxMDFkZDRlMjlh"
    "YTA1YjI3NWRkNjNiNjRkNzpiYW5nbGFsaW5r"
)
CORRELATOR = "8801442233146169943053700500040"
TIPS = Product(key="tips", name_bn="টিপস", name_en="Tips", amount=Decimal("5.00"))

Handler = Callable[[httpx.Request], httpx.Response]


# --- the client against the published contract ------------------------------------------------


@pytest.fixture
def configured(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "applink_application_id", "APP_000375")
    monkeypatch.setattr(settings, "applink_password", "test-api-key")
    monkeypatch.setattr(settings, "applink_caas_enabled", True)
    monkeypatch.setattr(settings, "applink_webhook_secret", SECRET)


@pytest.fixture
def wire(monkeypatch: pytest.MonkeyPatch) -> Callable[[dict[str, Any]], list[httpx.Request]]:
    def install(body: dict[str, Any]) -> list[httpx.Request]:
        seen: list[httpx.Request] = []

        def capture(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return httpx.Response(200, json=body)

        client = httpx.Client(transport=httpx.MockTransport(capture), base_url="https://a.test")
        monkeypatch.setattr(applink, "_client", lambda *_args, **_kwargs: client)
        return seen

    return install


def test_debit_sends_the_published_body_and_treats_p1003_as_pending(
    configured: None, wire: Callable[[dict[str, Any]], list[httpx.Request]]
) -> None:
    seen = wire(
        {
            "timeStamp": "2023-11-08T08:02:16.913Z",
            "externalTrxId": "20261129100000123",
            "statusDetail": "Request successfully proceed. OTP will send to user.",
            "requestCorrelator": CORRELATOR,
            "internalTrxId": "9110808020001876",
            "statusCode": "P1003",
        }
    )

    debit = applink.caas_debit("20261129100000123", SUBSCRIBER, "5.00")

    assert debit.request_correlator == CORRELATOR
    assert debit.internal_trx_id == "9110808020001876"
    body = json.loads(seen[0].content)
    assert seen[0].url.path == "/caas/direct/debit"
    assert body == {
        "applicationId": "APP_000375",
        "password": "test-api-key",
        "externalTrxId": "20261129100000123",
        "amount": "5.00",
        "paymentInstrumentName": "Mobile Account",
        "subscriberId": SUBSCRIBER,
        "Currency": "BDT",
    }


def test_debit_refuses_an_echo_of_someone_elses_transaction(
    configured: None, wire: Callable[[dict[str, Any]], list[httpx.Request]]
) -> None:
    wire({"statusCode": "P1003", "externalTrxId": "OTHER", "requestCorrelator": CORRELATOR})
    with pytest.raises(applink.AppLinkError):
        applink.caas_debit("MINE", SUBSCRIBER, "5.00")


def test_debit_answered_s1000_without_a_correlator_charged_without_an_otp(
    configured: None, wire: Callable[[dict[str, Any]], list[httpx.Request]]
) -> None:
    # As seen live: a number subscribed to the application is charged at once.
    wire({"statusCode": "S1000", "externalTrxId": "MINE", "internalTrxId": "INT9"})
    debit = applink.caas_debit("MINE", SUBSCRIBER, "5.00")
    assert debit.request_correlator is None
    assert debit.internal_trx_id == "INT9"


def test_debit_without_a_correlator_is_unusable(
    configured: None, wire: Callable[[dict[str, Any]], list[httpx.Request]]
) -> None:
    wire({"statusCode": "P1003"})
    with pytest.raises(applink.AppLinkError, match="requestCorrelator"):
        applink.caas_debit("MINE", SUBSCRIBER, "5.00")


def test_insufficient_balance_is_a_status_error(
    configured: None, wire: Callable[[dict[str, Any]], list[httpx.Request]]
) -> None:
    wire({"statusCode": "E1326", "statusDetail": "Insufficient balance"})
    with pytest.raises(applink.AppLinkStatusError) as caught:
        applink.caas_debit("MINE", SUBSCRIBER, "5.00")
    assert caught.value.status_code == "E1326"


def test_verify_passes_the_correlator_as_reference_no(
    configured: None, wire: Callable[[dict[str, Any]], list[httpx.Request]]
) -> None:
    seen = wire({"statusCode": "S1000", "statusDetail": "Success."})

    applink.caas_verify(CORRELATOR, "123456", SUBSCRIBER)

    assert seen[0].url.path == "/caas/otp/verify"
    assert json.loads(seen[0].content) == {
        "applicationId": "APP_000375",
        "password": "test-api-key",
        "referenceNo": CORRELATOR,
        "otp": "123456",
        "sourceAddress": SUBSCRIBER,
    }


def test_caas_needs_its_own_switch(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "applink_application_id", "APP_000375")
    monkeypatch.setattr(settings, "applink_password", "k")
    assert not applink.caas_configured()
    monkeypatch.setattr(settings, "applink_caas_enabled", True)
    assert applink.caas_configured()


def test_external_ids_are_digits_and_distinct() -> None:
    ids = {caas.new_external_trx_id() for _ in range(200)}
    assert len(ids) == 200
    assert all(value.isdigit() and len(value) <= 40 for value in ids)


def test_production_needs_credentials_and_the_secret_for_caas() -> None:
    settings = Settings(_env_file=None, applink_caas_enabled=True)  # type: ignore[call-arg]
    problems = settings.production_problems()
    assert any("APPLINK_CAAS_ENABLED needs APPLINK_APPLICATION_ID" in p for p in problems)
    assert any("APPLINK_CAAS_ENABLED needs APPLINK_WEBHOOK_SECRET" in p for p in problems)


# --- the flow, with AppLink faked -------------------------------------------------------------


@dataclass
class FakeCaas:
    debits: list[tuple[str, str, str]] = field(default_factory=list)
    verifies: list[tuple[str, str, str]] = field(default_factory=list)
    debit_error: Exception | None = None
    verify_errors: list[Exception] = field(default_factory=list)
    charge_at_once: bool = False

    def caas_debit(self, external_trx_id: str, subscriber_id: str, amount: str) -> Any:
        self.debits.append((external_trx_id, subscriber_id, amount))
        if self.debit_error is not None:
            raise self.debit_error
        correlator = None if self.charge_at_once else CORRELATOR
        return applink.CaasDebit(request_correlator=correlator, internal_trx_id="INT1")

    def caas_verify(self, correlator: str, otp: str, subscriber_id: str) -> None:
        self.verifies.append((correlator, otp, subscriber_id))
        if self.verify_errors:
            raise self.verify_errors.pop(0)


@pytest.fixture
def fake(configured: None, monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeCaas]:
    fake = FakeCaas()
    monkeypatch.setattr(caas.applink, "caas_debit", fake.caas_debit)
    monkeypatch.setattr(caas.applink, "caas_verify", fake.caas_verify)
    monkeypatch.setitem(caas.PRODUCTS, TIPS.key, TIPS)
    yield fake


@pytest.fixture
def parent(make_user: MakeUser) -> User:
    return make_user(Role.parent, email="parent@test.bd", phone=PHONE, applink_subscriber_id=MASKED)


@pytest.fixture
def as_parent(parent: User, login: Callable[[str], TestClient]) -> TestClient:
    return login("parent@test.bd")


def start(client: TestClient, amount: str = "5.00") -> Any:
    return client.post(START, json={"product": "tips", "amount": amount})


def notify(client: TestClient, external_trx_id: str, **overrides: str) -> Any:
    payload = {
        "timeStamp": "15-Nov-2023 11:55",
        "TotalAmount": "5.00",
        "externalTrxId": external_trx_id,
        "balanceDue": "0",
        "statusDetail": "Request was Successfully processed, Due amount fully paid.",
        "currency": "BDT",
        "version": "1.0",
        "internalTrxId": "INT1",
        "paidAmount": "5.00",
        "referenceId": CORRELATOR,
        "statusCode": "S1000",
        **overrides,
    }
    return client.post(f"{NOTIFY}?k={SECRET}", json=payload)


def charge_row(db: Session, charge_id: int) -> CaasCharge:
    db.expire_all()
    row = db.get(CaasCharge, charge_id)
    assert row is not None
    return row


def test_off_until_switched_on(as_parent: TestClient) -> None:
    assert as_parent.get(PRODUCTS).json() == []
    assert as_parent.get("/api/v1/client-config").json()["caas_available"] is False
    response = start(as_parent)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "caas_unavailable"


def test_a_full_charge(fake: FakeCaas, as_parent: TestClient, db: Session) -> None:
    assert as_parent.get(PRODUCTS).json() == [
        {"key": "tips", "name_bn": "টিপস", "name_en": "Tips", "amount": "5.00", "currency": "BDT"}
    ]

    started = start(as_parent)
    assert started.status_code == 201, started.text
    charge = started.json()
    assert charge["state"] == "otp_sent"
    # The capability that verifies the charge never reaches the browser.
    assert CORRELATOR not in started.text
    row = charge_row(db, charge["id"])
    # The stored AppLink id, never the plain number: ShohoBD refuses those (E1951).
    assert fake.debits == [(row.external_trx_id, MASKED, "5.00")]
    assert row.consent_at is not None

    verified = as_parent.post(f"/api/v1/payments/{charge['id']}/verify", json={"otp": "123456"})
    assert verified.json()["state"] == "submitted"
    assert fake.verifies == [(CORRELATOR, "123456", MASKED)]

    assert notify(as_parent, row.external_trx_id).json() == {
        "statusCode": "S1000",
        "statusDetail": "Success",
    }
    final = as_parent.get(f"/api/v1/payments/{charge['id']}").json()
    assert final["state"] == "charged"
    assert final["settled_at"] is not None
    assert charge_row(db, charge["id"]).paid_amount == Decimal("5.00")
    event = db.scalar(select(AppLinkEvent))
    assert event is not None and event.kind == AppLinkEventKind.charging_notification


def test_the_amount_must_be_the_one_shown(fake: FakeCaas, as_parent: TestClient) -> None:
    response = start(as_parent, amount="2.00")
    assert response.status_code == 409
    assert response.json()["error"]["detail"] == {"amount": "5.00"}
    assert fake.debits == []


def test_an_unknown_product_sends_nothing(fake: FakeCaas, as_parent: TestClient) -> None:
    response = as_parent.post(START, json={"product": "nope", "amount": "5.00"})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "caas_product_unknown"
    assert fake.debits == []


def test_only_banglalink_numbers_can_be_charged(
    fake: FakeCaas, make_user: MakeUser, login: Callable[[str], TestClient]
) -> None:
    make_user(Role.parent, email="gp@test.bd", phone="+8801712345678")
    response = start(login("gp@test.bd"))
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "caas_operator_unsupported"
    assert fake.debits == []


def test_insufficient_balance_fails_the_row(
    fake: FakeCaas, as_parent: TestClient, db: Session
) -> None:
    fake.debit_error = applink.AppLinkStatusError("E1326")
    response = start(as_parent)
    assert response.status_code == 402
    assert response.json()["error"]["code"] == "caas_insufficient_balance"
    row = db.scalar(select(CaasCharge))
    assert row is not None and row.state is CaasChargeState.failed


def test_a_debit_timeout_is_unknown_and_settled_by_the_notification(
    fake: FakeCaas, as_parent: TestClient, db: Session
) -> None:
    fake.debit_error = applink.AppLinkError("timeout")
    charge = start(as_parent).json()
    assert charge["state"] == "unknown"
    assert len(fake.debits) == 1

    notify(as_parent, charge_row(db, charge["id"]).external_trx_id)

    assert charge_row(db, charge["id"]).state is CaasChargeState.charged


def test_a_charge_without_an_otp_is_submitted_and_settled_by_the_notification(
    fake: FakeCaas, as_parent: TestClient, db: Session
) -> None:
    fake.charge_at_once = True
    charge = start(as_parent).json()
    assert charge["state"] == "submitted"
    # There is no code to send: verifying is refused rather than reaching AppLink.
    verify = as_parent.post(f"/api/v1/payments/{charge['id']}/verify", json={"otp": "123456"})
    assert verify.status_code == 409
    assert fake.verifies == []

    notify(as_parent, charge_row(db, charge["id"]).external_trx_id)

    assert charge_row(db, charge["id"]).state is CaasChargeState.charged


def test_a_wrong_code_can_be_retried_on_the_same_charge(
    fake: FakeCaas, as_parent: TestClient
) -> None:
    charge = start(as_parent).json()
    fake.verify_errors = [applink.AppLinkStatusError("E1850")]
    url = f"/api/v1/payments/{charge['id']}/verify"

    wrong = as_parent.post(url, json={"otp": "111111"})
    assert wrong.status_code == 400
    assert wrong.json()["error"]["code"] == "otp_invalid"

    right = as_parent.post(url, json={"otp": "123456"})
    assert right.json()["state"] == "submitted"
    # Never a second debit, which would text and charge the parent again.
    assert len(fake.debits) == 1


def test_attempts_are_capped(
    fake: FakeCaas, as_parent: TestClient, monkeypatch: pytest.MonkeyPatch, db: Session
) -> None:
    monkeypatch.setattr(get_settings(), "otp_verify_attempts", 2)
    charge = start(as_parent).json()
    fake.verify_errors = [applink.AppLinkStatusError("E1850")] * 2
    url = f"/api/v1/payments/{charge['id']}/verify"
    as_parent.post(url, json={"otp": "111111"})
    as_parent.post(url, json={"otp": "222222"})

    response = as_parent.post(url, json={"otp": "333333"})

    assert response.status_code == 429
    assert charge_row(db, charge["id"]).state is CaasChargeState.expired
    assert len(fake.verifies) == 2


def test_an_expired_code_ends_the_charge(
    fake: FakeCaas, as_parent: TestClient, db: Session
) -> None:
    charge = start(as_parent).json()
    fake.verify_errors = [applink.AppLinkStatusError("E1851")]
    response = as_parent.post(f"/api/v1/payments/{charge['id']}/verify", json={"otp": "123456"})
    assert response.status_code == 410
    assert charge_row(db, charge["id"]).state is CaasChargeState.expired


def test_a_notification_cannot_settle_a_charge_nobody_entered_a_code_for(
    fake: FakeCaas, as_parent: TestClient, db: Session
) -> None:
    """A forged notification, even with the secret, can't mark a fresh charge paid."""
    charge = start(as_parent).json()

    notify(as_parent, charge_row(db, charge["id"]).external_trx_id)

    assert charge_row(db, charge["id"]).state is CaasChargeState.otp_sent


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({"paidAmount": "2.00", "balanceDue": "3.00", "statusCode": "P1004"}, "partial"),
        ({"paidAmount": "2.00", "balanceDue": "3.00"}, "partial"),
        ({"paidAmount": "0", "statusCode": "E1308"}, "failed"),
        ({"paidAmount": "not money"}, "failed"),
    ],
)
def test_anything_short_of_the_full_amount_is_not_charged(
    fake: FakeCaas, as_parent: TestClient, db: Session, overrides: dict[str, str], expected: str
) -> None:
    charge = start(as_parent).json()
    as_parent.post(f"/api/v1/payments/{charge['id']}/verify", json={"otp": "123456"})

    notify(as_parent, charge_row(db, charge["id"]).external_trx_id, **overrides)

    assert charge_row(db, charge["id"]).state.value == expected


def test_a_repeated_notification_changes_nothing(
    fake: FakeCaas, as_parent: TestClient, db: Session
) -> None:
    charge = start(as_parent).json()
    as_parent.post(f"/api/v1/payments/{charge['id']}/verify", json={"otp": "123456"})
    external = charge_row(db, charge["id"]).external_trx_id
    notify(as_parent, external)
    settled_at = charge_row(db, charge["id"]).settled_at

    notify(as_parent, external, statusCode="E1308", paidAmount="0")

    row = charge_row(db, charge["id"])
    assert row.state is CaasChargeState.charged
    assert row.settled_at == settled_at


def test_the_notification_needs_the_secret(client: TestClient, configured: None) -> None:
    assert client.post(NOTIFY, json={}).status_code == 404
    assert client.post(f"{NOTIFY}?k=guess", json={}).status_code == 404


def test_a_notification_for_nothing_of_ours_is_kept_and_acknowledged(
    client: TestClient, configured: None, db: Session
) -> None:
    response = notify(client, "NOT-OURS")
    assert response.status_code == 200
    assert db.scalar(select(AppLinkEvent)) is not None


def test_someone_elses_charge_is_a_404(
    fake: FakeCaas,
    as_parent: TestClient,
    make_user: MakeUser,
    client_for: Callable[[str], TestClient],
) -> None:
    charge = start(as_parent).json()
    make_user(Role.parent, email="other@test.bd", phone="+8801412345678")
    other = client_for("other@test.bd")

    assert other.get(f"/api/v1/payments/{charge['id']}").status_code == 404
    response = other.post(f"/api/v1/payments/{charge['id']}/verify", json={"otp": "123456"})
    assert response.status_code == 404
