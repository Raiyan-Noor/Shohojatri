import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.dates import age_in_months, today_bd
from app.models import Child, User
from app.seed.children import RAFI_CODE, seed_children
from app.seed.users import DEMO_PASSWORD, seed_users

DEMO_LOGINS = {
    "admin@demo.bd": "admin",
    "parent@demo.bd": "parent",
    "teacher@demo.bd": "teacher",
    "teacher2@demo.bd": "teacher",
    "doctor@demo.bd": "specialist",
}


def test_seed_is_idempotent(db: Session) -> None:
    assert seed_users(db) == 5
    assert seed_users(db) == 0
    assert db.scalar(select(func.count()).select_from(User)) == 5


def test_every_demo_account_logs_in_with_demo_password(db: Session, client: TestClient) -> None:
    seed_users(db)
    for email, role in DEMO_LOGINS.items():
        response = client.post(
            "/api/v1/auth/login", json={"identifier": email, "password": DEMO_PASSWORD}
        )
        assert response.status_code == 200, email
        user = response.json()
        assert user["role"] == role
        # The demo goes straight in; the forced change is shown with a newly created specialist.
        assert user["must_change_password"] is False


def test_demo_specialist_is_verified_and_teachers_have_schools(db: Session) -> None:
    seed_users(db)
    doctor = db.scalar(select(User).where(User.email == "doctor@demo.bd"))
    assert doctor is not None and doctor.verified and doctor.registration_no
    for email in ("teacher@demo.bd", "teacher2@demo.bd"):
        teacher = db.scalar(select(User).where(User.email == email))
        assert teacher is not None and teacher.organisation


def test_demo_children_and_rafis_care_team(db: Session, client: TestClient) -> None:
    seed_users(db)
    assert seed_children(db) == 3
    assert seed_children(db) == 0

    rafi = db.scalar(select(Child).where(Child.code == RAFI_CODE))
    assert rafi is not None and rafi.name == "Rafi"
    assert age_in_months(rafi.dob, today_bd()) == 38

    def login_as(email: str) -> None:
        client.post("/api/v1/auth/login", json={"identifier": email, "password": DEMO_PASSWORD})

    login_as("parent@demo.bd")
    cards = {c["name"]: c for c in client.get("/api/v1/children").json()}
    assert set(cards) == {"Rafi", "Nuha", "Ayaan"}
    assert cards["Rafi"]["pending_requests"] == 1
    [pending] = client.get(f"/api/v1/children/{rafi.id}/access-requests").json()
    assert pending["requester"]["name"] == "Rumana Islam"  # teacher2
    members = client.get(f"/api/v1/children/{rafi.id}/grants").json()
    assert {(m["member"]["role"], m["scope"]) for m in members} == {
        ("teacher", "education"),
        ("specialist", "clinical"),
    }
    assert client.get("/api/v1/notifications").json()["unread"] == 1

    for email in ("teacher@demo.bd", "doctor@demo.bd"):
        login_as(email)
        assert [c["name"] for c in client.get("/api/v1/children").json()] == ["Rafi"]
    login_as("teacher2@demo.bd")
    assert client.get("/api/v1/children").json() == []
    assert [r["status"] for r in client.get("/api/v1/access-requests").json()] == ["pending"]


def test_ayaan_shows_the_high_concern_path(db: Session, client: TestClient) -> None:
    """A signed High result, reached through the real scoring: the AI drafts High and the
    doctor agrees. The parent sees the doctor's class and words, never the draft."""
    from app.models import Screening, ScreeningStatus
    from app.seed.children import AYAAN_CODE
    from app.seed.screenings import seed_screenings

    seed_users(db)
    seed_children(db)
    assert seed_screenings(db) == 5
    assert seed_screenings(db) == 0

    ayaan = db.scalar(select(Child).where(Child.code == AYAAN_CODE))
    assert ayaan is not None and age_in_months(ayaan.dob, today_bd()) == 26
    [screening] = db.scalars(select(Screening).where(Screening.child_id == ayaan.id))
    assert screening.status == ScreeningStatus.approved and screening.is_demo
    assert (screening.result_json or {})["risk_class"] == "high"

    client.post(
        "/api/v1/auth/login", json={"identifier": "parent@demo.bd", "password": DEMO_PASSWORD}
    )
    report = client.get(f"/api/v1/screenings/{screening.id}/report")
    assert report.status_code == 200
    body = report.json()
    assert body["verdict"]["confirmed_class"] == "high"
    assert body["signed_by"]["signer_name"] == "Dr. Tanvir Ahmed"
    assert body["signed_by"]["signer_registration_no"] == "SAMPLE-0001"
    assert "score" not in report.text


def test_rafis_companion_record(db: Session, client: TestClient) -> None:
    from app.core.characteristics import load_characteristics, validate_section
    from app.seed.companion import CHARACTERISTICS, seed_companion

    seed_users(db)
    seed_children(db)
    created = seed_companion(db)
    assert created > 30
    assert seed_companion(db) == 0

    # The demo answers pass the same validation a parent's would, unchanged.
    for section in load_characteristics().sections:
        assert validate_section(section, CHARACTERISTICS[section.id]) == CHARACTERISTICS[section.id]

    def login_as(email: str) -> None:
        client.post("/api/v1/auth/login", json={"identifier": email, "password": DEMO_PASSWORD})

    login_as("parent@demo.bd")
    [rafi] = [c for c in client.get("/api/v1/children").json() if c["name"] == "Rafi"]
    assert rafi["diagnosis"]["kind"] == "autism"
    assert rafi["characteristics_done"] == rafi["characteristics_total"] == 10
    parent_view = client.get(f"/api/v1/children/{rafi['id']}/logs", params={"limit": 50}).json()
    assert len(parent_view["items"]) == created
    # The two newest professional entries, plus teacher2's pending join request.
    assert client.get("/api/v1/notifications").json()["unread"] == 3
    assert len(client.get(f"/api/v1/children/{rafi['id']}/goals").json()) == 3

    login_as("teacher@demo.bd")
    [card] = client.get("/api/v1/children").json()
    assert card["new_logs"] > 0
    teacher_view = client.get(f"/api/v1/children/{rafi['id']}/logs", params={"limit": 50}).json()
    # The doctor's clinical notes stay out of the teacher's timeline.
    assert 0 < len(teacher_view["items"]) < created
    assert all(item["visibility"] == "care_team" for item in teacher_view["items"])


def test_the_counselling_demo(
    db: Session, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """COUNSELLING_SPEC, PROMPTS.md C5: the doctor on the panel, a completed session whose note
    is in Rafi's timeline, an upcoming one with the brief shared, and a ৳10 credit to book
    with — all made by the real booking, charge, outcome and note code."""
    from app.core.config import get_settings
    from app.seed.companion import seed_companion
    from app.seed.counselling import seed_counselling
    from app.seed.screenings import seed_screenings
    from tests.counselling_flow import LK_KEY, LK_SECRET, LK_URL

    settings = get_settings()
    monkeypatch.setattr(settings, "livekit_url", LK_URL)
    monkeypatch.setattr(settings, "livekit_api_key", LK_KEY)
    monkeypatch.setattr(settings, "livekit_api_secret", LK_SECRET)
    seed_users(db)
    seed_children(db)
    seed_screenings(db)
    seed_companion(db)
    assert seed_counselling(db) == 3
    assert seed_counselling(db) == 0

    def login_as(email: str) -> None:
        client.post("/api/v1/auth/login", json={"identifier": email, "password": DEMO_PASSWORD})

    login_as("parent@demo.bd")
    bookings = client.get("/api/v1/counselling/bookings").json()
    assert sorted(b["state"] for b in bookings) == [
        "cancelled_by_parent",
        "completed",
        "confirmed",
    ]
    completed = next(b for b in bookings if b["state"] == "completed")
    assert completed["credit_state"] == "applied"
    assert completed["fee"] == {"fee_bdt": 500, "paid_at_booking": 10, "left_to_pay": 490}
    assert completed["note"]["timeline_log_id"] is not None
    assert [c["state"] for c in client.get("/api/v1/counselling/credits").json()].count(
        "available"
    ) == 1
    [doctor] = client.get("/api/v1/counselling/counsellors").json()
    assert doctor["fee_bdt"] == 500 and doctor["next_slots"]
    rafi = db.scalar(select(Child).where(Child.code == RAFI_CODE))
    assert rafi is not None
    logs = client.get(f"/api/v1/children/{rafi.id}/logs", params={"type": "counselling_note"})
    assert len(logs.json()["items"]) == 1

    # A booking at a pitch uses the credit: no charge, no OTP.
    terms = client.get(f"/api/v1/counselling/counsellors/{doctor['id']}/terms").json()
    assert terms["payment"] == "credit"

    login_as("doctor@demo.bd")
    upcoming = next(
        b for b in client.get("/api/v1/counselling/bookings").json() if b["state"] == "confirmed"
    )
    assert upcoming["fee"]["left_to_pay"] == 490
    brief = client.get(f"/api/v1/counselling/bookings/{upcoming['id']}/brief").json()
    assert brief["screening"]["confirmed_class"] == "elevated"
