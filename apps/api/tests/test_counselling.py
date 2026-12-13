"""Counselling: the panel, availability, booking, the ৳10 charge and credits
(COUNSELLING_SPEC §2-§5, §8; PROMPTS.md C1-C2)."""

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.applink import client as applink
from app.core import caas
from app.core import counselling as core
from app.core.config import get_settings
from app.core.dates import BD_TZ
from app.models import (
    BookingCredit,
    BookingState,
    CaasCharge,
    Child,
    CounsellingBooking,
    CreditState,
    Notification,
    NotificationKind,
    Role,
    User,
)
from app.models.base import utcnow
from tests.conftest import MakeChild, MakeUser
from tests.counselling_flow import (
    BOOKINGS,
    COUNSELLING,
    ClientFor,
    book,
    booked,
    booking_row,
    livekit,
    make_counsellor,
    slots,
    starting_in,
)

__all__ = ["livekit"]

PHONE = "+8801912345678"
SECRET = "hook-secret"
CORRELATOR = "8801442233146169943053700500040"


@pytest.fixture
def parent(make_user: MakeUser) -> User:
    return make_user(Role.parent, email="parent@test.bd", name="Farhana")


@pytest.fixture
def child(parent: User, make_child: MakeChild) -> Child:
    return make_child(parent, name="Rafi")


@pytest.fixture
def counsellor(livekit: None, db: Session, make_user: MakeUser) -> User:
    return make_counsellor(db, make_user)


@pytest.fixture
def as_parent(parent: User, client_for: ClientFor) -> TestClient:
    return client_for("parent@test.bd")


@pytest.fixture
def as_counsellor(counsellor: User, client_for: ClientFor) -> TestClient:
    return client_for("counsellor@test.bd")


# --- hidden without LiveKit -------------------------------------------------------------------


PARENT_ROUTES = [
    ("GET", "/counsellors"),
    ("GET", "/counsellors/1/slots"),
    ("GET", "/counsellors/1/terms"),
    ("GET", "/credits"),
    ("POST", "/bookings"),
]
COUNSELLOR_ROUTES = [
    ("GET", "/me/profile"),
    ("PUT", "/me/profile"),
    ("GET", "/me/availability"),
    ("PUT", "/me/availability"),
    ("GET", "/me/time-off"),
    ("PUT", "/me/time-off"),
]
BOOKING_ROUTES = [
    ("GET", ""),
    ("POST", "/cancel"),
    ("POST", "/join"),
    ("POST", "/report-problem"),
    ("POST", "/correct"),
    ("GET", "/brief"),
    ("PUT", "/note"),
    ("POST", "/note/add-to-timeline"),
]


def test_every_route_404s_without_livekit(
    db: Session, make_user: MakeUser, parent: User, client_for: ClientFor
) -> None:
    """A session that can't be joined would only waste the parent's money (§7.1)."""
    make_counsellor(db, make_user)
    for email in ("parent@test.bd", "counsellor@test.bd"):
        caller = client_for(email)
        routes = [*PARENT_ROUTES, *COUNSELLOR_ROUTES, ("GET", "/bookings")] + [
            (m, f"/bookings/1{p}") for m, p in BOOKING_ROUTES
        ]
        for method, path in routes:
            response = caller.request(method, f"{COUNSELLING}{path}", json={})
            assert response.status_code == 404, (email, method, path, response.text)
        assert caller.get("/api/v1/client-config").json()["counselling_available"] is False
    assert client_for("parent@test.bd").post("/api/v1/calls/webhook").status_code == 404


def test_client_config_says_when_counselling_is_on(livekit: None, client: TestClient) -> None:
    assert client.get("/api/v1/client-config").json()["counselling_available"] is True


# --- who may reach which route ----------------------------------------------------------------


@pytest.fixture
def others(make_user: MakeUser) -> None:
    make_user(Role.teacher, email="teacher@test.bd")
    make_user(Role.specialist, email="specialist@test.bd", registration_no="X-1")
    make_user(Role.admin, email="admin@test.bd")


@pytest.mark.parametrize("email", ["teacher@test.bd", "specialist@test.bd", "admin@test.bd"])
def test_only_a_parent_books(
    counsellor: User, others: None, client_for: ClientFor, email: str
) -> None:
    caller = client_for(email)
    for method, path in PARENT_ROUTES:
        path = path.replace("/1/", f"/{counsellor.id}/")
        response = caller.request(method, f"{COUNSELLING}{path}", json={})
        assert response.status_code == 403, (email, method, path, response.text)


@pytest.mark.parametrize(
    "email", ["parent@test.bd", "teacher@test.bd", "specialist@test.bd", "admin@test.bd"]
)
def test_only_a_counsellor_has_settings(
    counsellor: User, parent: User, others: None, client_for: ClientFor, email: str
) -> None:
    caller = client_for(email)
    for method, path in COUNSELLOR_ROUTES:
        response = caller.request(method, f"{COUNSELLING}{path}", json={})
        assert response.status_code == 404, (email, method, path)


def test_logged_out_is_401(counsellor: User, client: TestClient) -> None:
    for method, path in [*PARENT_ROUTES, *COUNSELLOR_ROUTES]:
        assert client.request(method, f"{COUNSELLING}{path}", json={}).status_code == 401


def test_someone_elses_booking_is_404(
    counsellor: User,
    child: Child,
    as_parent: TestClient,
    others: None,
    db: Session,
    make_user: MakeUser,
    client_for: ClientFor,
) -> None:
    booking = booked(as_parent, counsellor.id, child.id)
    make_user(Role.parent, email="other@test.bd")
    make_counsellor(db, make_user, "counsellor2@test.bd")
    outsiders = [
        "other@test.bd",
        "teacher@test.bd",
        "specialist@test.bd",
        "admin@test.bd",
        "counsellor2@test.bd",
    ]
    for email in outsiders:
        caller = client_for(email)
        for method, path in BOOKING_ROUTES:
            url = f"{BOOKINGS}/{booking['id']}{path}"
            response = caller.request(method, url, json={})
            assert response.status_code == 404, (email, method, path, response.text)


# --- the panel (admin) ------------------------------------------------------------------------


@pytest.fixture
def as_admin(make_user: MakeUser, client_for: ClientFor) -> TestClient:
    make_user(Role.admin, email="admin@test.bd")
    return client_for("admin@test.bd")


def test_admin_puts_a_specialist_on_the_panel(
    livekit: None, as_admin: TestClient, make_user: MakeUser, client_for: ClientFor, db: Session
) -> None:
    doctor = make_user(Role.specialist, email="doc@test.bd", name="Dr. New")
    url = f"/api/v1/admin/users/{doctor.id}/counsellor"

    response = as_admin.put(url, json={"on": True, "fee_bdt": 500})
    assert response.json()["error"]["code"] == "registration_no_required"

    doctor.registration_no = "BMDC-1"
    db.commit()
    assert as_admin.put(url, json={"on": True}).json()["error"]["code"] == "fee_required"
    assert as_admin.put(url, json={"on": True, "fee_bdt": 5}).json()["error"]["code"] == (
        "counsellor_fee_too_low"
    )
    out = as_admin.put(url, json={"on": True, "fee_bdt": 400}).json()
    assert out["fee_bdt"] == 400 and out["counsellor_since"]
    assert client_for("doc@test.bd").get("/api/v1/me").json()["counsellor_since"]
    listed = as_admin.get("/api/v1/admin/counselling/counsellors").json()
    assert [row["name"] for row in listed] == ["Dr. New"]


def test_only_an_admin_sets_the_panel(
    counsellor: User, as_parent: TestClient, as_counsellor: TestClient, parent: User
) -> None:
    url = f"/api/v1/admin/users/{counsellor.id}/counsellor"
    for caller in (as_parent, as_counsellor):
        assert caller.put(url, json={"on": False}).status_code == 403
        assert caller.get("/api/v1/admin/counselling/statement").status_code == 403
        assert caller.get("/api/v1/admin/payments").status_code == 403


def test_a_parent_cannot_be_put_on_the_panel(as_admin: TestClient, parent: User) -> None:
    response = as_admin.put(f"/api/v1/admin/users/{parent.id}/counsellor", json={"on": True})
    assert response.status_code == 404


def test_taking_a_counsellor_off_cancels_their_sessions_and_returns_credits(
    counsellor: User, child: Child, as_parent: TestClient, as_admin: TestClient, db: Session
) -> None:
    credit = BookingCredit(
        parent_id=child.parent_id, amount=Decimal("10.00"), state=CreditState.available
    )
    db.add(credit)
    db.commit()
    booking = booked(as_parent, counsellor.id, child.id)
    assert booking["payment"] == "credit"

    as_admin.put(f"/api/v1/admin/users/{counsellor.id}/counsellor", json={"on": False})

    assert booking_row(db, booking["id"]).state is BookingState.cancelled_by_counsellor
    assert db.get(BookingCredit, credit.id).state is CreditState.available
    assert as_parent.get(f"{COUNSELLING}/counsellors").json() == []


# --- the counsellor's own settings ------------------------------------------------------------


def test_profile_and_fee_rules(as_counsellor: TestClient) -> None:
    profile = {
        "fee_bdt": 600,
        "session_minutes": 30,
        "languages": ["en", "bn", "en"],
        "active": True,
    }
    out = as_counsellor.put(f"{COUNSELLING}/me/profile", json=profile).json()
    assert out["fee_bdt"] == 600 and out["session_minutes"] == 30
    assert out["languages"] == ["en", "bn"]
    bad_minutes = {**profile, "session_minutes": 25}
    assert as_counsellor.put(f"{COUNSELLING}/me/profile", json=bad_minutes).status_code == 422
    low = {**profile, "fee_bdt": 9}
    response = as_counsellor.put(f"{COUNSELLING}/me/profile", json=low)
    assert response.json()["error"]["code"] == "counsellor_fee_too_low"
    free = {**profile, "fee_bdt": 0}
    assert as_counsellor.put(f"{COUNSELLING}/me/profile", json=free).status_code == 200


def test_availability_is_replaced_and_validated(as_counsellor: TestClient) -> None:
    url = f"{COUNSELLING}/me/availability"
    good = [
        {"weekday": 0, "start": "18:00", "end": "20:00"},
        {"weekday": 2, "start": "09:00", "end": "10:00"},
    ]
    assert len(as_counsellor.put(url, json=good).json()) == 2
    assert len(as_counsellor.get(url).json()) == 2
    overlapping = [*good, {"weekday": 0, "start": "19:00", "end": "21:00"}]
    response = as_counsellor.put(url, json=overlapping)
    assert response.json()["error"]["detail"]["problems"] == ["block_overlap"]
    backwards = [{"weekday": 1, "start": "20:00", "end": "18:00"}]
    assert as_counsellor.put(url, json=backwards).status_code == 422
    assert len(as_counsellor.get(url).json()) == 2  # a refused save changes nothing


def test_time_off_removes_slots(
    as_counsellor: TestClient, counsellor: User, as_parent: TestClient
) -> None:
    before = slots(as_parent, counsellor.id)
    first = before[0]
    response = as_counsellor.put(
        f"{COUNSELLING}/me/time-off",
        json=[{"starts_at": first, "ends_at": before[3]}],
    )
    assert response.status_code == 200, response.text
    after = slots(as_parent, counsellor.id)
    assert after[0] == before[3]
    backwards = [{"starts_at": before[3], "ends_at": first}]
    assert as_counsellor.put(f"{COUNSELLING}/me/time-off", json=backwards).status_code == 422


def test_a_paused_counsellor_is_not_listed(
    as_counsellor: TestClient, counsellor: User, as_parent: TestClient
) -> None:
    assert [c["id"] for c in as_parent.get(f"{COUNSELLING}/counsellors").json()] == [counsellor.id]
    as_counsellor.put(
        f"{COUNSELLING}/me/profile",
        json={"fee_bdt": 500, "session_minutes": 20, "languages": ["bn"], "active": False},
    )
    assert as_parent.get(f"{COUNSELLING}/counsellors").json() == []


# --- booking, waived (CaaS off, as in every demo) ---------------------------------------------


def test_a_waived_booking_confirms_at_once(
    counsellor: User, child: Child, as_parent: TestClient, as_counsellor: TestClient, db: Session
) -> None:
    card = as_parent.get(f"{COUNSELLING}/counsellors").json()[0]
    assert card["fee_bdt"] == 500 and card["registration_no"] == "TEST-7001"
    assert len(card["next_slots"]) == 3
    terms = as_parent.get(f"{COUNSELLING}/counsellors/{counsellor.id}/terms").json()
    assert terms["payment"] == "waived" and terms["waived_reason"] == "caas_off"
    assert terms["amount"] == "0.00" and terms["left_to_pay"] == 500
    assert terms["call_region"] == "Singapore"

    booking = booked(as_parent, counsellor.id, child.id, reason="ঘুমের সমস্যা")
    assert booking["state"] == "confirmed"
    assert booking["fee"] == {"fee_bdt": 500, "paid_at_booking": 0, "left_to_pay": 500}
    assert booking["child"]["id"] == child.id

    # The counsellor sees it, with the parent's words but without the child's id.
    seen = as_counsellor.get(f"{BOOKINGS}/{booking['id']}").json()
    assert seen["viewer"] == "counsellor" and seen["child"] == {
        "id": None,
        "name": "Rafi",
        "age_months": booking["child"]["age_months"],
    }
    assert seen["reason"] == "ঘুমের সমস্যা" and seen["charge"] is None
    kinds = {
        (n.user_id, n.kind)
        for n in db.scalars(
            select(Notification).where(Notification.kind == NotificationKind.counselling_confirmed)
        )
    }
    assert kinds == {
        (child.parent_id, NotificationKind.counselling_confirmed),
        (counsellor.id, NotificationKind.counselling_confirmed),
    }
    # The slot is gone for everyone else.
    assert booking["starts_at"].replace("+00:00", "Z") not in [
        s.replace("+00:00", "Z") for s in slots(as_parent, counsellor.id)
    ]


def test_the_amount_and_fee_must_be_the_ones_shown(
    counsellor: User, child: Child, as_parent: TestClient, db: Session
) -> None:
    response = book(as_parent, counsellor.id, child.id, amount="10.00")
    assert response.status_code == 409
    assert response.json()["error"] == {
        "code": "caas_amount_changed",
        "message_key": "errors.caas_amount_changed",
        "detail": {"amount": "0.00"},
    }
    response = book(as_parent, counsellor.id, child.id, fee=450)
    assert response.json()["error"]["code"] == "counselling_fee_changed"
    assert db.scalar(select(CounsellingBooking.id)) is None


def test_consent_is_required(counsellor: User, child: Child, as_parent: TestClient) -> None:
    assert book(as_parent, counsellor.id, child.id, consent=False).status_code == 422


def test_only_an_offered_slot_can_be_booked(
    counsellor: User, child: Child, as_parent: TestClient
) -> None:
    too_soon = (utcnow() + timedelta(minutes=30)).isoformat()
    response = book(as_parent, counsellor.id, child.id, starts_at=too_soon)
    assert response.json()["error"]["code"] == "slot_unavailable"


def test_only_your_own_child(
    counsellor: User, as_parent: TestClient, make_user: MakeUser, make_child: MakeChild
) -> None:
    stranger = make_child(make_user(Role.parent, email="other@test.bd"))
    assert book(as_parent, counsellor.id, stranger.id).status_code == 404


def test_two_parents_racing_for_one_slot(
    counsellor: User,
    child: Child,
    as_parent: TestClient,
    make_user: MakeUser,
    make_child: MakeChild,
    client_for: ClientFor,
) -> None:
    other_child = make_child(make_user(Role.parent, email="other@test.bd"))
    as_other = client_for("other@test.bd")
    slot = slots(as_parent, counsellor.id)[0]
    assert book(as_parent, counsellor.id, child.id, starts_at=slot).status_code == 201
    response = book(as_other, counsellor.id, other_child.id, starts_at=slot)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "slot_unavailable"


def test_the_database_decides_a_true_race(
    counsellor: User,
    child: Child,
    as_parent: TestClient,
    make_user: MakeUser,
    make_child: MakeChild,
    client_for: ClientFor,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Both requests pass the slot check before either inserts: the partial unique index lets
    one through and the other gets the same clean error, not a 500."""
    slot = slots(as_parent, counsellor.id)[0]
    other_child = make_child(make_user(Role.parent, email="other@test.bd"))
    as_other = client_for("other@test.bd")
    assert book(as_parent, counsellor.id, child.id, starts_at=slot).status_code == 201
    from datetime import datetime

    monkeypatch.setattr(
        core, "slots_for", lambda *_a, **_k: [datetime.fromisoformat(slot.replace("Z", "+00:00"))]
    )
    response = book(as_other, counsellor.id, other_child.id, starts_at=slot)
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "slot_unavailable"


def test_the_index_allows_rebooking_a_freed_slot(
    counsellor: User, child: Child, db: Session
) -> None:
    start = utcnow() + timedelta(days=1)

    def row(state: BookingState) -> CounsellingBooking:
        return CounsellingBooking(
            parent_id=child.parent_id,
            child_id=child.id,
            counsellor_id=counsellor.id,
            starts_at=start,
            ends_at=start + timedelta(minutes=20),
            state=state,
            fee_snapshot=500,
            payment="waived",
            room_name=f"room-{state.value}",
            consent_at=utcnow(),
            problems_json=[],
        )

    db.add_all(
        [
            row(BookingState.expired),
            row(BookingState.cancelled_by_parent),
            row(BookingState.confirmed),
        ]
    )
    db.commit()
    db.add(row(BookingState.held))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


# --- limits (§3.1) ----------------------------------------------------------------------------


def test_one_waived_booking_at_a_time(
    counsellor: User, child: Child, as_parent: TestClient
) -> None:
    booked(as_parent, counsellor.id, child.id)
    response = book(
        as_parent, counsellor.id, child.id, starts_at=slots(as_parent, counsellor.id)[0]
    )
    assert response.status_code == 409
    assert response.json()["error"] == {
        "code": "booking_limit_reached",
        "message_key": "errors.booking_limit_reached",
        "detail": {"limit": 1},
    }


def test_three_upcoming_paid_bookings_at_most(
    counsellor: User, child: Child, as_parent: TestClient, db: Session
) -> None:
    for _ in range(4):
        db.add(
            BookingCredit(
                parent_id=child.parent_id, amount=Decimal("10.00"), state=CreditState.available
            )
        )
    db.commit()
    for _ in range(3):
        assert booked(as_parent, counsellor.id, child.id)["payment"] == "credit"
    response = book(as_parent, counsellor.id, child.id)
    assert response.json()["error"]["detail"] == {"limit": 3}


def test_a_free_counsellor_is_waived_and_keeps_the_credit(
    livekit: None, child: Child, as_parent: TestClient, db: Session, make_user: MakeUser
) -> None:
    free = make_counsellor(db, make_user, "free@test.bd", fee=0)
    credit = BookingCredit(
        parent_id=child.parent_id, amount=Decimal("10.00"), state=CreditState.available
    )
    db.add(credit)
    db.commit()
    booking = booked(as_parent, free.id, child.id, fee=0)
    assert booking["payment"] == "waived" and booking["waived_reason"] == "free_session"
    assert db.get(BookingCredit, credit.id).state is CreditState.available


# --- the ৳10 charge (CaaS on, AppLink faked) --------------------------------------------------


@dataclass
class FakeCaas:
    debits: list[str] = field(default_factory=list)
    charge_at_once: bool = False

    def caas_debit(self, external_trx_id: str, subscriber_id: str, amount: str) -> Any:
        self.debits.append(amount)
        correlator = None if self.charge_at_once else CORRELATOR
        return applink.CaasDebit(request_correlator=correlator, internal_trx_id="INT1")

    def caas_verify(self, correlator: str, otp: str, subscriber_id: str) -> None:
        return None


@pytest.fixture
def caas_on(monkeypatch: pytest.MonkeyPatch, parent: User, db: Session) -> Iterator[FakeCaas]:
    settings = get_settings()
    monkeypatch.setattr(settings, "applink_application_id", "APP_000375")
    monkeypatch.setattr(settings, "applink_password", "test-api-key")
    monkeypatch.setattr(settings, "applink_caas_enabled", True)
    monkeypatch.setattr(settings, "applink_webhook_secret", SECRET)
    fake = FakeCaas()
    monkeypatch.setattr(caas.applink, "caas_debit", fake.caas_debit)
    monkeypatch.setattr(caas.applink, "caas_verify", fake.caas_verify)
    parent.phone = PHONE
    # Connected to AppLink: the charge goes to this id (core/subscribers.py).
    parent.applink_subscriber_id = "tel:9f3c1e5a7b2d4c6e8a0b"
    db.commit()
    yield fake


def notify_charged(client: TestClient, db: Session, charge_id: int, **overrides: str) -> None:
    db.expire_all()
    charge = db.get(CaasCharge, charge_id)
    assert charge is not None
    payload = {
        "externalTrxId": charge.external_trx_id,
        "statusCode": "S1000",
        "paidAmount": "10.00",
        "balanceDue": "0",
        "currency": "BDT",
        **overrides,
    }
    response = client.post(f"/api/v1/caas/charging-notification?k={SECRET}", json=payload)
    assert response.status_code == 200, response.text


def paid_booking(as_parent: TestClient, counsellor: User, child: Child) -> dict[str, Any]:
    response = book(as_parent, counsellor.id, child.id, amount="10.00")
    assert response.status_code == 201, response.text
    created = response.json()
    assert created["booking"]["state"] == "held"
    assert created["charge"]["state"] == "otp_sent"
    verify = as_parent.post(
        f"/api/v1/payments/{created['charge']['id']}/verify", json={"otp": "123456"}
    )
    assert verify.json()["state"] == "submitted"
    return dict(created)


def test_a_paid_booking_confirms_when_the_charge_settles(
    counsellor: User,
    child: Child,
    as_parent: TestClient,
    caas_on: FakeCaas,
    client: TestClient,
    db: Session,
) -> None:
    terms = as_parent.get(f"{COUNSELLING}/counsellors/{counsellor.id}/terms").json()
    assert terms["payment"] == "charge" and terms["amount"] == "10.00"
    assert terms["paid_at_booking"] == 10 and terms["left_to_pay"] == 490

    created = paid_booking(as_parent, counsellor, child)
    assert caas_on.debits == ["10.00"]
    # Not confirmed by the OTP: only the notification is the truth.
    assert booking_row(db, created["booking"]["id"]).state is BookingState.held

    notify_charged(client, db, created["charge"]["id"])
    booking = as_parent.get(f"{BOOKINGS}/{created['booking']['id']}").json()
    assert booking["state"] == "confirmed" and booking["credit_state"] == "held"
    assert booking["fee"] == {"fee_bdt": 500, "paid_at_booking": 10, "left_to_pay": 490}


def test_a_booking_charged_without_an_otp_waits_for_the_notification(
    counsellor: User,
    child: Child,
    as_parent: TestClient,
    caas_on: FakeCaas,
    client: TestClient,
    db: Session,
) -> None:
    # A subscriber of ours is charged at once (seen live): no code step, same settling.
    caas_on.charge_at_once = True
    created = book(as_parent, counsellor.id, child.id, amount="10.00").json()
    assert created["charge"]["state"] == "submitted"
    assert booking_row(db, created["booking"]["id"]).state is BookingState.held

    notify_charged(client, db, created["charge"]["id"])
    assert booking_row(db, created["booking"]["id"]).state is BookingState.confirmed


def test_the_booking_charge_cannot_be_bought_on_its_own(
    caas_on: FakeCaas, as_parent: TestClient
) -> None:
    assert as_parent.get("/api/v1/payments/products").json() == []
    response = as_parent.post(
        "/api/v1/payments/mobile", json={"product": "counselling_booking", "amount": "10.00"}
    )
    assert response.json()["error"]["code"] == "caas_product_unknown"
    assert caas_on.debits == []


def test_a_charge_makes_at_most_one_credit(
    counsellor: User,
    child: Child,
    as_parent: TestClient,
    caas_on: FakeCaas,
    client: TestClient,
    db: Session,
) -> None:
    created = paid_booking(as_parent, counsellor, child)
    notify_charged(client, db, created["charge"]["id"])
    notify_charged(client, db, created["charge"]["id"])
    charge = db.get(CaasCharge, created["charge"]["id"])
    core.settle_booking_charge(db, charge)  # even called again directly
    db.commit()
    credits = db.scalars(select(BookingCredit).where(BookingCredit.charge_id == charge.id)).all()
    assert len(credits) == 1


def test_a_failed_charge_frees_the_slot(
    counsellor: User,
    child: Child,
    as_parent: TestClient,
    caas_on: FakeCaas,
    client: TestClient,
    db: Session,
) -> None:
    created = paid_booking(as_parent, counsellor, child)
    notify_charged(client, db, created["charge"]["id"], statusCode="E1326", paidAmount="0")
    assert as_parent.get(f"{BOOKINGS}/{created['booking']['id']}").json()["state"] == "expired"
    assert db.scalar(select(BookingCredit.id)) is None
    assert created["booking"]["starts_at"] in slots(as_parent, counsellor.id)


def test_insufficient_balance_releases_the_hold_at_once(
    counsellor: User,
    child: Child,
    as_parent: TestClient,
    caas_on: FakeCaas,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broke(*_args: Any) -> Any:
        raise applink.AppLinkStatusError("E1326")

    monkeypatch.setattr(caas.applink, "caas_debit", broke)
    response = book(as_parent, counsellor.id, child.id, amount="10.00")
    assert response.json()["error"]["code"] == "caas_insufficient_balance"
    assert db.scalar(select(CounsellingBooking.state)) is BookingState.expired


def age_hold(db: Session, booking_id: int, minutes: int) -> None:
    row = booking_row(db, booking_id)
    row.created_at -= timedelta(minutes=minutes)
    assert row.hold_expires_at is not None
    row.hold_expires_at -= timedelta(minutes=minutes)
    db.commit()


def test_the_hold_lapses_after_15_minutes_without_an_otp(
    counsellor: User, child: Child, as_parent: TestClient, caas_on: FakeCaas, db: Session
) -> None:
    created = book(as_parent, counsellor.id, child.id, amount="10.00").json()
    # One held booking at a time.
    second = book(as_parent, counsellor.id, child.id, amount="10.00")
    assert second.json()["error"]["code"] == "booking_hold_exists"
    age_hold(db, created["booking"]["id"], 16)
    assert as_parent.get(f"{BOOKINGS}/{created['booking']['id']}").json()["state"] == "expired"


def test_a_hold_waits_for_applink_then_a_late_charge_becomes_a_credit(
    counsellor: User,
    child: Child,
    as_parent: TestClient,
    caas_on: FakeCaas,
    client: TestClient,
    db: Session,
) -> None:
    created = paid_booking(as_parent, counsellor, child)
    booking_id = created["booking"]["id"]
    age_hold(db, booking_id, 20)
    # Submitted: still waiting for AppLink's word, so the hold is extended…
    assert as_parent.get(f"{BOOKINGS}/{booking_id}").json()["state"] == "held"
    # …but never past 30 minutes.
    age_hold(db, booking_id, 11)
    assert as_parent.get(f"{BOOKINGS}/{booking_id}").json()["state"] == "expired"

    notify_charged(client, db, created["charge"]["id"])
    assert booking_row(db, booking_id).state is BookingState.expired
    credits = as_parent.get(f"{COUNSELLING}/credits").json()
    assert [c["state"] for c in credits] == ["available"]
    told = db.scalar(
        select(Notification).where(
            Notification.kind == NotificationKind.counselling_credit_returned
        )
    )
    assert told is not None and told.user_id == child.parent_id

    # Rebooking uses the credit: no second charge, no OTP.
    terms = as_parent.get(f"{COUNSELLING}/counsellors/{counsellor.id}/terms").json()
    assert terms["payment"] == "credit" and terms["amount"] == "0.00"
    again = booked(as_parent, counsellor.id, child.id)
    assert again["state"] == "confirmed" and again["payment"] == "credit"
    assert again["fee"]["paid_at_booking"] == 10
    assert caas_on.debits == ["10.00"]


def test_a_parent_not_connected_to_applink_is_refused_before_a_slot_is_held(
    counsellor: User,
    child: Child,
    as_parent: TestClient,
    caas_on: FakeCaas,
    parent: User,
    db: Session,
) -> None:
    """ShohoBD charges only the id AppLink gave us; the screen offers connecting first."""
    parent.applink_subscriber_id = None
    db.commit()
    terms = as_parent.get(f"{COUNSELLING}/counsellors/{counsellor.id}/terms").json()
    assert terms["payment"] == "charge"

    response = book(as_parent, counsellor.id, child.id, amount="10.00")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "sms_not_connected"
    assert caas_on.debits == []
    assert db.scalar(select(CounsellingBooking.id)) is None


def test_a_non_banglalink_number_books_free(
    counsellor: User,
    child: Child,
    as_parent: TestClient,
    caas_on: FakeCaas,
    parent: User,
    db: Session,
) -> None:
    parent.phone = "+8801712345678"
    db.commit()
    terms = as_parent.get(f"{COUNSELLING}/counsellors/{counsellor.id}/terms").json()
    assert (terms["payment"], terms["waived_reason"]) == ("waived", "operator")
    parent.phone = None
    db.commit()
    terms = as_parent.get(f"{COUNSELLING}/counsellors/{counsellor.id}/terms").json()
    assert terms["waived_reason"] == "no_phone"
    assert booked(as_parent, counsellor.id, child.id)["state"] == "confirmed"
    assert caas_on.debits == []


# --- cancelling and the credit (§5) -----------------------------------------------------------


@pytest.fixture
def credited(counsellor: User, child: Child, as_parent: TestClient, db: Session) -> dict[str, Any]:
    """A confirmed booking paid with a credit, so §5's credit moves can be checked."""
    db.add(
        BookingCredit(
            parent_id=child.parent_id, amount=Decimal("10.00"), state=CreditState.available
        )
    )
    db.commit()
    return booked(as_parent, counsellor.id, child.id)


def credit_state(db: Session, booking_id: int) -> CreditState:
    db.expire_all()
    credit = db.scalar(select(BookingCredit).where(BookingCredit.booking_id == booking_id))
    assert credit is not None
    return credit.state


def test_cancelling_six_hours_ahead_keeps_the_credit(
    credited: dict[str, Any], as_parent: TestClient, as_counsellor: TestClient, db: Session
) -> None:
    starting_in(db, credited["id"], timedelta(hours=7))
    out = as_parent.post(f"{BOOKINGS}/{credited['id']}/cancel").json()
    assert out["state"] == "cancelled_by_parent"
    assert credit_state(db, credited["id"]) is CreditState.available
    told = db.scalar(
        select(Notification).where(Notification.kind == NotificationKind.counselling_cancelled)
    )
    assert told is not None and told.payload_json["by"] == "parent"


def test_cancelling_late_forfeits_it(
    credited: dict[str, Any], as_parent: TestClient, db: Session
) -> None:
    starting_in(db, credited["id"], timedelta(hours=5))
    as_parent.post(f"{BOOKINGS}/{credited['id']}/cancel")
    assert credit_state(db, credited["id"]) is CreditState.forfeited


def test_the_counsellor_cancelling_returns_it(
    credited: dict[str, Any], as_counsellor: TestClient, db: Session
) -> None:
    starting_in(db, credited["id"], timedelta(hours=1))
    assert as_counsellor.post(f"{BOOKINGS}/{credited['id']}/cancel").json()["state"] == (
        "cancelled_by_counsellor"
    )
    assert credit_state(db, credited["id"]) is CreditState.available


def test_no_cancelling_after_the_start(
    credited: dict[str, Any], as_parent: TestClient, db: Session
) -> None:
    starting_in(db, credited["id"], timedelta(minutes=-1))
    response = as_parent.post(f"{BOOKINGS}/{credited['id']}/cancel")
    assert response.json()["error"]["code"] == "booking_not_cancellable"


def test_admin_restores_a_forfeited_credit(
    credited: dict[str, Any], as_parent: TestClient, as_admin: TestClient, db: Session, child: Child
) -> None:
    starting_in(db, credited["id"], timedelta(hours=1))
    as_parent.post(f"{BOOKINGS}/{credited['id']}/cancel")
    credit = db.scalar(select(BookingCredit).where(BookingCredit.booking_id == credited["id"]))
    assert credit is not None
    url = f"/api/v1/admin/counselling/credits/{credit.id}/restore"
    assert as_admin.post(url).json()["state"] == "available"
    assert as_admin.post(url).json()["error"]["code"] == "credit_not_forfeited"
    feed = as_parent.get(f"/api/v1/children/{child.id}/activity").json()
    assert any(e["resource"] == "booking_credit" and e["action"] == "restore" for e in feed)


def test_the_statement_and_charges_list(
    credited: dict[str, Any], as_admin: TestClient, db: Session, counsellor: User
) -> None:
    month = booking_row(db, credited["id"]).starts_at.astimezone(BD_TZ).strftime("%Y-%m")
    statement = as_admin.get(f"/api/v1/admin/counselling/statement?month={month}").json()
    assert statement["bookings"][0]["id"] == credited["id"]
    assert statement["rows"][0]["name"] == counsellor.name
    assert as_admin.get("/api/v1/admin/counselling/statement?month=2026-13").status_code == 422
    assert as_admin.get("/api/v1/admin/payments").json() == []


def test_parents_and_counsellors_list_their_own(
    credited: dict[str, Any], as_parent: TestClient, as_counsellor: TestClient
) -> None:
    assert [b["id"] for b in as_parent.get(BOOKINGS).json()] == [credited["id"]]
    assert [b["viewer"] for b in as_counsellor.get(BOOKINGS).json()] == ["counsellor"]
