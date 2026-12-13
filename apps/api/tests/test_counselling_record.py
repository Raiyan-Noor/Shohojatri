"""What a counsellor may read, and what reaches the child's record (COUNSELLING_SPEC §6, §9;
PROMPTS.md C4)."""

from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.snapshot import build_child_snapshot
from app.core.config import get_settings
from app.core.permissions import resolve_access
from app.models import (
    AccessGrant,
    AuditLog,
    Characteristics,
    ChatMessage,
    Child,
    Conversation,
    GrantScope,
    Notification,
    NotificationKind,
    Role,
    User,
)
from tests.conftest import MakeChild, MakeUser
from tests.counselling_flow import (
    BOOKINGS,
    ClientFor,
    booked,
    booking_row,
    livekit,
    make_counsellor,
    starting_in,
)
from tests.test_results_chat import FakeLLM, events, fake_llm

__all__ = ["fake_llm", "livekit"]

NOTE = "রাফির ঘুমের রুটিন নিয়ে কথা হলো। রাতে স্ক্রিন বন্ধ রাখার পরামর্শ দিয়েছি।"


@pytest.fixture
def parent(make_user: MakeUser) -> User:
    return make_user(Role.parent, email="parent@test.bd")


@pytest.fixture
def child(parent: User, make_child: MakeChild, db: Session) -> Child:
    child = make_child(parent, name="Rafi")
    child.diagnosis_json = {"kind": "autism", "diagnosed_on": "2026-09-01"}
    db.add(
        Characteristics(
            child_id=child.id,
            version=1,
            answers_json={"sections": {"social_play": {"favourite_play": "পানি নিয়ে খেলা"}}},
            created_by=parent.id,
        )
    )
    db.commit()
    return child


@pytest.fixture
def counsellor(livekit: None, db: Session, make_user: MakeUser) -> User:
    return make_counsellor(db, make_user)


@pytest.fixture
def as_parent(parent: User, client_for: ClientFor) -> TestClient:
    return client_for("parent@test.bd")


@pytest.fixture
def as_counsellor(counsellor: User, client_for: ClientFor) -> TestClient:
    return client_for("counsellor@test.bd")


def brief_url(booking: dict[str, Any]) -> str:
    return f"{BOOKINGS}/{booking['id']}/brief"


# --- the brief (§6) ---------------------------------------------------------------------------


def test_no_brief_unless_the_parent_shared_one(
    counsellor: User, child: Child, as_parent: TestClient, as_counsellor: TestClient
) -> None:
    booking = booked(as_parent, counsellor.id, child.id)
    assert as_counsellor.get(brief_url(booking)).status_code == 404


def test_the_shared_brief(
    counsellor: User,
    child: Child,
    as_parent: TestClient,
    as_counsellor: TestClient,
    db: Session,
) -> None:
    booking = booked(as_parent, counsellor.id, child.id, share_brief=True)
    response = as_counsellor.get(brief_url(booking))
    assert response.status_code == 200, response.text
    brief = response.json()
    assert brief["child"]["name"] == "Rafi"
    assert brief["diagnosis"].startswith("autism")
    assert brief["characteristics"][0]["id"] == "social_play"
    assert any("পানি নিয়ে খেলা" in line for line in brief["characteristics"][0]["answers"])
    assert brief["screening"] is None  # nothing signed yet

    # Audited against the child, and shown to the parent.
    rows = db.scalars(select(AuditLog).where(AuditLog.actor_id == counsellor.id)).all()
    assert ("read", f"session_brief:{booking['id']}") in {(r.action, r.resource) for r in rows}
    feed = as_parent.get(f"/api/v1/children/{child.id}/activity").json()
    assert any(e["resource"] == "session_brief" for e in feed)


def test_the_brief_is_a_snapshot_from_confirmation(
    counsellor: User, child: Child, as_parent: TestClient, as_counsellor: TestClient, db: Session
) -> None:
    booking = booked(as_parent, counsellor.id, child.id, share_brief=True)
    child.name = "Renamed"
    db.commit()
    assert as_counsellor.get(brief_url(booking)).json()["child"]["name"] == "Rafi"


def test_the_brief_closes_a_day_after_the_session(
    counsellor: User, child: Child, as_parent: TestClient, as_counsellor: TestClient, db: Session
) -> None:
    booking = booked(as_parent, counsellor.id, child.id, share_brief=True)
    starting_in(db, booking["id"], timedelta(hours=-23))
    assert as_counsellor.get(brief_url(booking)).status_code == 200
    starting_in(db, booking["id"], timedelta(hours=-25))
    assert as_counsellor.get(brief_url(booking)).status_code == 404


def test_the_brief_closes_when_the_booking_is_cancelled(
    counsellor: User, child: Child, as_parent: TestClient, as_counsellor: TestClient
) -> None:
    booking = booked(as_parent, counsellor.id, child.id, share_brief=True)
    as_parent.post(f"{BOOKINGS}/{booking['id']}/cancel")
    assert as_counsellor.get(brief_url(booking)).status_code == 404


def test_nobody_else_reads_the_brief(
    counsellor: User,
    child: Child,
    as_parent: TestClient,
    db: Session,
    make_user: MakeUser,
    client_for: ClientFor,
) -> None:
    booking = booked(as_parent, counsellor.id, child.id, share_brief=True)
    make_counsellor(db, make_user, "counsellor2@test.bd")
    teacher = make_user(Role.teacher, email="teacher@test.bd")
    db.add(AccessGrant(child_id=child.id, user_id=teacher.id, scope=GrantScope.education))
    db.commit()
    for email in ("counsellor2@test.bd", "teacher@test.bd"):
        assert client_for(email).get(brief_url(booking)).status_code == 404
    # The parent reads the record itself, not the counsellor's brief.
    assert as_parent.get(brief_url(booking)).status_code == 404


def test_a_counsellor_has_no_grant_and_no_child_access(
    counsellor: User, child: Child, as_parent: TestClient, as_counsellor: TestClient, db: Session
) -> None:
    booked(as_parent, counsellor.id, child.id, share_brief=True)
    assert resolve_access(db, counsellor, child.id) is None
    assert db.scalar(select(AccessGrant.id).where(AccessGrant.user_id == counsellor.id)) is None
    assert as_counsellor.get("/api/v1/children").json() == []
    assert as_counsellor.get(f"/api/v1/children/{child.id}").status_code == 404
    assert as_counsellor.get(f"/api/v1/children/{child.id}/logs").status_code == 404
    # Never in the care team either.
    grants = as_parent.get(f"/api/v1/children/{child.id}/grants").json()
    assert grants == []


# --- Shohojatri AI over the brief (§6.1) ------------------------------------------------------


def chat_url(booking: dict[str, Any]) -> str:
    return f"{brief_url(booking)}/chat"


ASK = {"message": "What calms him?", "locale": "en"}


def test_the_ai_sees_the_shared_brief_and_nothing_is_kept(
    counsellor: User,
    child: Child,
    as_parent: TestClient,
    as_counsellor: TestClient,
    db: Session,
    fake_llm: FakeLLM,
) -> None:
    booking = booked(
        as_parent, counsellor.id, child.id, share_brief=True, reason="ঘুমের সমস্যা নিয়ে কথা বলতে চাই"
    )
    history = [
        {"role": "user", "content": "Summarise Rafi"},
        {"role": "assistant", "content": "Rafi enjoys water play."},
    ]
    response = as_counsellor.post(chat_url(booking), json={**ASK, "history": history})
    parsed = events(response)
    assert [name for name, _ in parsed][-1] == "done"
    assert "".join(d["text"] for n, d in parsed if n == "delta") == "".join(fake_llm.reply)

    call = fake_llm.calls[0]
    assert call["prompt"].name == "counsellor_brief"
    assert "পানি নিয়ে খেলা" in call["context"]  # the parent's answers
    assert "ঘুমের সমস্যা" in call["context"]  # the reason for booking
    assert [(t.role, t.content) for t in call["turns"]] == [
        ("user", "Summarise Rafi"),
        ("assistant", "Rafi enjoys water play."),
        ("user", "What calms him?"),
    ]
    # Audited as its own kind, so the parent can tell the AI was asked.
    rows = db.scalars(select(AuditLog).where(AuditLog.actor_id == counsellor.id)).all()
    assert ("use", f"session_brief_ai:{booking['id']}") in {(r.action, r.resource) for r in rows}
    # Nothing of the conversation is stored.
    assert db.scalar(select(func.count()).select_from(Conversation)) == 0
    assert db.scalar(select(func.count()).select_from(ChatMessage)) == 0


def test_the_ai_closes_with_the_brief(
    counsellor: User,
    child: Child,
    as_parent: TestClient,
    as_counsellor: TestClient,
    db: Session,
    make_user: MakeUser,
    client_for: ClientFor,
    fake_llm: FakeLLM,
) -> None:
    unshared = booked(as_parent, counsellor.id, child.id)
    assert as_counsellor.post(chat_url(unshared), json=ASK).status_code == 404
    as_parent.post(f"{BOOKINGS}/{unshared['id']}/cancel")  # one free booking at a time (§3.1)

    booking = booked(as_parent, counsellor.id, child.id, share_brief=True)
    make_counsellor(db, make_user, "counsellor2@test.bd")
    for client in (as_parent, client_for("counsellor2@test.bd")):
        assert client.post(chat_url(booking), json=ASK).status_code == 404
    starting_in(db, booking["id"], timedelta(hours=-25))
    assert as_counsellor.post(chat_url(booking), json=ASK).status_code == 404
    assert fake_llm.calls == []


def test_the_brief_says_whether_ai_is_on(
    counsellor: User,
    child: Child,
    as_parent: TestClient,
    as_counsellor: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    booking = booked(as_parent, counsellor.id, child.id, share_brief=True)
    monkeypatch.setattr(get_settings(), "openai_api_key", "")
    assert as_counsellor.get(brief_url(booking)).json()["ai_available"] is False
    response = as_counsellor.post(chat_url(booking), json=ASK)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "ai_not_configured"
    monkeypatch.setattr(get_settings(), "openai_api_key", "sk-test")
    assert as_counsellor.get(brief_url(booking)).json()["ai_available"] is True


# --- the note (§9) ----------------------------------------------------------------------------


@pytest.fixture
def held_session(
    counsellor: User, child: Child, as_parent: TestClient, db: Session
) -> dict[str, Any]:
    booking = booked(as_parent, counsellor.id, child.id)
    starting_in(db, booking["id"], timedelta(minutes=-25))
    return booking


def write_note(client: TestClient, booking: dict[str, Any], text: str = NOTE) -> Any:
    return client.put(f"{BOOKINGS}/{booking['id']}/note", json={"text": text})


def test_no_note_before_the_session(
    counsellor: User, child: Child, as_parent: TestClient, as_counsellor: TestClient
) -> None:
    booking = booked(as_parent, counsellor.id, child.id)
    assert write_note(as_counsellor, booking).json()["error"]["code"] == "note_not_open"


def test_the_note_is_the_counsellors_and_reaches_the_parent(
    held_session: dict[str, Any],
    as_counsellor: TestClient,
    as_parent: TestClient,
    db: Session,
    child: Child,
) -> None:
    out = write_note(as_counsellor, held_session).json()
    assert out["note"]["text"] == NOTE
    assert out["note"]["author_registration_no"] == "TEST-7001"
    seen = as_parent.get(f"{BOOKINGS}/{held_session['id']}").json()["note"]
    assert seen["text"] == NOTE and seen["timeline_log_id"] is None
    told = db.scalar(
        select(Notification).where(Notification.kind == NotificationKind.counselling_note_ready)
    )
    assert told is not None and told.user_id == child.parent_id
    # Only the counsellor writes it.
    assert write_note(as_parent, held_session).status_code == 403


def test_the_note_is_not_in_the_record_until_the_parent_adds_it(
    held_session: dict[str, Any],
    as_counsellor: TestClient,
    as_parent: TestClient,
    db: Session,
    child: Child,
    parent: User,
) -> None:
    write_note(as_counsellor, held_session)

    def snapshot() -> str:
        db.expire_all()
        access = resolve_access(db, parent, child.id)
        assert access is not None
        return build_child_snapshot(db, access)[0]

    logs = as_parent.get(f"/api/v1/children/{child.id}/logs").json()["items"]
    assert logs == []
    # The companion chat's whole knowledge: no note in it yet.
    assert "স্ক্রিন বন্ধ" not in snapshot()

    url = f"{BOOKINGS}/{held_session['id']}/note/add-to-timeline"
    assert as_counsellor.post(url, json={"visibility": "care_team"}).status_code == 403
    added = as_parent.post(url, json={"visibility": "clinical"})
    assert added.status_code == 200, added.text
    log_id = added.json()["log_id"]

    logs = as_parent.get(f"/api/v1/children/{child.id}/logs").json()["items"]
    assert [(entry["id"], entry["type"], entry["visibility"]) for entry in logs] == [
        (log_id, "counselling_note", "clinical")
    ]
    assert logs[0]["author"]["name"] == "Dr. Counsellor"
    # Now the chat can use and cite it.
    assert f"[L{log_id}]" in snapshot() and "স্ক্রিন বন্ধ" in snapshot()

    # Once in the record it is append-only, and it is added once.
    assert as_parent.post(url, json={"visibility": "care_team"}).json()["error"]["code"] == (
        "note_in_record"
    )
    assert write_note(as_counsellor, held_session, "changed").json()["error"]["code"] == (
        "note_in_record"
    )


def test_the_parent_chooses_who_sees_it(
    held_session: dict[str, Any],
    as_counsellor: TestClient,
    as_parent: TestClient,
    db: Session,
    child: Child,
    make_user: MakeUser,
    client_for: ClientFor,
) -> None:
    teacher = make_user(Role.teacher, email="teacher@test.bd")
    db.add(AccessGrant(child_id=child.id, user_id=teacher.id, scope=GrantScope.education))
    db.commit()
    write_note(as_counsellor, held_session)
    as_parent.post(
        f"{BOOKINGS}/{held_session['id']}/note/add-to-timeline", json={"visibility": "clinical"}
    )
    teacher_logs = client_for("teacher@test.bd").get(f"/api/v1/children/{child.id}/logs")
    assert teacher_logs.json()["items"] == []


def test_the_note_is_editable_for_seven_days(
    held_session: dict[str, Any], as_counsellor: TestClient, db: Session
) -> None:
    write_note(as_counsellor, held_session)
    assert write_note(as_counsellor, held_session, "আরও কিছু").json()["note"]["text"] == "আরও কিছু"
    from app.models import CounsellingNote

    note = db.get(CounsellingNote, held_session["id"])
    assert note is not None
    note.created_at -= timedelta(days=8)
    db.commit()
    assert write_note(as_counsellor, held_session, "late").json()["error"]["code"] == "note_locked"


def test_nobody_can_type_a_counselling_note_into_the_timeline(
    child: Child, as_parent: TestClient
) -> None:
    response = as_parent.post(
        f"/api/v1/children/{child.id}/logs",
        json={
            "type": "counselling_note",
            "occurred_at": "2026-12-01T10:00:00Z",
            "text": "forged",
            "domains": [],
        },
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "log_type_not_allowed"


def test_the_counsellor_sees_the_note_state_on_the_booking(
    held_session: dict[str, Any], as_counsellor: TestClient, db: Session
) -> None:
    write_note(as_counsellor, held_session)
    seen = as_counsellor.get(f"{BOOKINGS}/{held_session['id']}").json()
    assert seen["note"]["editable_until"]
    assert booking_row(db, held_session["id"]).share_brief is False
