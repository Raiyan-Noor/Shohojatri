"""The call: join tokens, LiveKit's webhooks and the outcome table (COUNSELLING_SPEC §7;
PROMPTS.md C3)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.call_outcomes import Presence, decide, housekeeping
from app.models import (
    BookingCredit,
    BookingState,
    CallEvent,
    CallEventKind,
    CallSide,
    Child,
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
    LK_KEY,
    LK_SECRET,
    LK_URL,
    ClientFor,
    booked,
    booking_row,
    livekit,
    make_counsellor,
    presence,
    signed_webhook,
    starting_in,
)

__all__ = ["livekit"]


@pytest.fixture
def counsellor(livekit: None, db: Session, make_user: MakeUser) -> User:
    return make_counsellor(db, make_user)


@pytest.fixture
def child(make_user: MakeUser, make_child: MakeChild) -> Child:
    return make_child(make_user(Role.parent, email="parent@test.bd"), name="Rafi")


@pytest.fixture
def as_parent(child: Child, client_for: ClientFor) -> TestClient:
    return client_for("parent@test.bd")


@pytest.fixture
def as_counsellor(counsellor: User, client_for: ClientFor) -> TestClient:
    return client_for("counsellor@test.bd")


@pytest.fixture
def booking(counsellor: User, child: Child, as_parent: TestClient, db: Session) -> dict[str, Any]:
    """Confirmed, paid with a credit, so outcomes move something."""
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


# --- joining ----------------------------------------------------------------------------------


def test_join_token_claims(
    booking: dict[str, Any], as_parent: TestClient, as_counsellor: TestClient, db: Session
) -> None:
    row = starting_in(db, booking["id"], timedelta(minutes=5))
    response = as_parent.post(f"{BOOKINGS}/{booking['id']}/join")
    assert response.status_code == 200, response.text
    out = response.json()
    assert out["url"] == LK_URL
    claims = jwt.decode(
        out["token"], LK_SECRET, algorithms=["HS256"], options={"verify_nbf": False}
    )
    assert claims["iss"] == LK_KEY
    assert claims["sub"] == "parent"
    # Talk and show a camera; no data channel, no screen share, no recording.
    assert claims["video"] == {
        "room": row.room_name,
        "roomJoin": True,
        "canPublish": True,
        "canSubscribe": True,
        "canPublishData": False,
        "canPublishSources": ["camera", "microphone"],
        "canUpdateOwnMetadata": False,
    }
    # The token expires when the window does: 15 minutes after the end.
    assert claims["exp"] == int((row.ends_at + timedelta(minutes=15)).timestamp())
    assert claims["nbf"] == int((row.starts_at - timedelta(minutes=10)).timestamp())
    # The identity and the room are opaque: a side name, and a random token.
    assert claims["sub"] in {"parent", "counsellor"}
    assert len(row.room_name) >= 24 and str(booking["id"]) != row.room_name

    doctor = jwt.decode(
        as_counsellor.post(f"{BOOKINGS}/{booking['id']}/join").json()["token"],
        LK_SECRET,
        algorithms=["HS256"],
        options={"verify_nbf": False},
    )
    assert doctor["sub"] == "counsellor" and doctor["name"] == "Dr. Counsellor"


@pytest.mark.parametrize(
    ("starts_in", "open_"),
    [
        (timedelta(minutes=11), False),
        (timedelta(minutes=9), True),
        (timedelta(minutes=-30), True),  # 20-minute session: ended 10 min ago, window to +15
        (timedelta(minutes=-36), False),
    ],
)
def test_join_only_inside_the_window(
    booking: dict[str, Any],
    as_parent: TestClient,
    db: Session,
    starts_in: timedelta,
    open_: bool,
) -> None:
    starting_in(db, booking["id"], starts_in)
    response = as_parent.post(f"{BOOKINGS}/{booking['id']}/join")
    if open_:
        assert response.status_code == 200, response.text
    else:
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "call_not_open"
        assert "opens_at" in response.json()["error"]["detail"]


def test_a_cancelled_booking_cannot_be_joined(
    booking: dict[str, Any], as_parent: TestClient, db: Session
) -> None:
    as_parent.post(f"{BOOKINGS}/{booking['id']}/cancel")
    starting_in(db, booking["id"], timedelta(minutes=1))
    assert as_parent.post(f"{BOOKINGS}/{booking['id']}/join").status_code == 409


def test_someone_elses_booking_cannot_be_joined(
    booking: dict[str, Any],
    db: Session,
    make_user: MakeUser,
    client_for: ClientFor,
) -> None:
    starting_in(db, booking["id"], timedelta(minutes=1))
    make_user(Role.parent, email="other@test.bd")
    make_counsellor(db, make_user, "counsellor2@test.bd")
    for email in ("other@test.bd", "counsellor2@test.bd"):
        response = client_for(email).post(f"{BOOKINGS}/{booking['id']}/join")
        assert response.status_code == 404


# --- webhooks ---------------------------------------------------------------------------------


def joined(db: Session, booking_id: int, side: str, at: datetime, event_id: str) -> dict[str, Any]:
    return presence(booking_row(db, booking_id).room_name, side, "joined", at, event_id)


def test_a_signed_webhook_is_recorded_once(
    booking: dict[str, Any], client: TestClient, db: Session
) -> None:
    event = joined(db, booking["id"], "parent", utcnow(), "EV_1")
    assert signed_webhook(client, event).status_code == 200
    assert signed_webhook(client, event).status_code == 200  # replayed
    rows = db.scalars(select(CallEvent)).all()
    assert [(r.kind, r.participant) for r in rows] == [(CallEventKind.joined, CallSide.parent)]


@pytest.mark.parametrize(
    "forgery",
    [
        {"secret": "a-different-secret-of-a-decent-length"},
        {"key": "APIother"},
        {"tamper": True},
        {"expires_in": timedelta(minutes=-5)},
    ],
)
def test_forged_or_tampered_webhooks_are_refused(
    booking: dict[str, Any], client: TestClient, db: Session, forgery: dict[str, Any]
) -> None:
    event = joined(db, booking["id"], "parent", utcnow(), "EV_forged")
    response = signed_webhook(client, event, **forgery)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "webhook_rejected"
    assert db.scalar(select(CallEvent.id)) is None


def test_an_unsigned_webhook_is_refused(booking: dict[str, Any], client: TestClient) -> None:
    response = client.post("/api/v1/calls/webhook", json={"event": "participant_joined"})
    assert response.status_code == 401


def test_events_for_other_rooms_or_identities_are_ignored(
    booking: dict[str, Any], client: TestClient, db: Session
) -> None:
    signed_webhook(client, presence("someone-elses-room", "parent", "joined", utcnow(), "EV_a"))
    signed_webhook(client, joined(db, booking["id"], "eavesdropper", utcnow(), "EV_b"))
    room_event = {"event": "room_started", "id": "EV_c", "room": {"name": "x"}}
    assert signed_webhook(client, room_event).status_code == 200
    assert db.scalar(select(CallEvent.id)) is None


# --- the outcome table (§7.4) -----------------------------------------------------------------

T0 = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
CLOSE = T0 + timedelta(minutes=35)


def at(minutes: float) -> datetime:
    return T0 + timedelta(minutes=minutes)


def p(kind: str, side: str, minutes: float) -> Presence:
    return Presence(CallEventKind(kind), CallSide(side), at(minutes))


@pytest.mark.parametrize(
    ("events", "outcome"),
    [
        # Both, together for 15 minutes.
        (
            [
                p("joined", "parent", 0),
                p("joined", "counsellor", 1),
                p("left", "parent", 16),
                p("left", "counsellor", 16),
            ],
            BookingState.completed,
        ),
        # Both, but only 4 minutes together.
        (
            [p("joined", "parent", 0), p("joined", "counsellor", 1), p("left", "parent", 5)],
            BookingState.interrupted,
        ),
        # Both, never at the same time.
        (
            [p("joined", "parent", 0), p("left", "parent", 3), p("joined", "counsellor", 4)],
            BookingState.interrupted,
        ),
        # Exactly five minutes is enough.
        (
            [p("joined", "parent", 0), p("joined", "counsellor", 0), p("left", "counsellor", 5)],
            BookingState.completed,
        ),
        # Two short stretches that add up to five.
        (
            [
                p("joined", "parent", 0),
                p("joined", "counsellor", 0),
                p("left", "counsellor", 3),
                p("joined", "counsellor", 10),
                p("left", "parent", 12),
            ],
            BookingState.completed,
        ),
        # A join with no leave lasts until the window closes.
        ([p("joined", "parent", 0), p("joined", "counsellor", 30)], BookingState.completed),
        ([p("joined", "counsellor", 0), p("left", "counsellor", 20)], BookingState.no_show_parent),
        ([p("joined", "parent", 0), p("left", "parent", 20)], BookingState.no_show_counsellor),
        ([], BookingState.no_show_counsellor),
    ],
)
def test_every_row_of_the_outcome_table(events: list[Presence], outcome: BookingState) -> None:
    assert decide(events, CLOSE) is outcome


def finish(db: Session, booking_id: int, *joins: tuple[str, float, float]) -> None:
    """Puts the call in the past with the given (side, joined-after, left-after) minutes, then
    runs the job."""
    row = starting_in(db, booking_id, timedelta(minutes=-60))
    for n, (side, start, end) in enumerate(joins):
        for kind, minutes in (("joined", start), ("left", end)):
            db.add(
                CallEvent(
                    booking_id=booking_id,
                    event_id=f"EV_{booking_id}_{n}_{kind}",
                    kind=CallEventKind(kind),
                    participant=CallSide(side),
                    at=row.starts_at + timedelta(minutes=minutes),
                )
            )
    db.commit()
    housekeeping(db)


@pytest.mark.parametrize(
    ("joins", "outcome", "credit"),
    [
        ([("parent", 0, 20), ("counsellor", 1, 20)], BookingState.completed, CreditState.applied),
        ([("parent", 0, 3), ("counsellor", 1, 3)], BookingState.interrupted, CreditState.available),
        ([("counsellor", 0, 20)], BookingState.no_show_parent, CreditState.forfeited),
        ([("parent", 0, 20)], BookingState.no_show_counsellor, CreditState.available),
        ([], BookingState.no_show_counsellor, CreditState.available),
    ],
)
def test_the_job_settles_the_outcome_and_moves_the_credit(
    booking: dict[str, Any],
    db: Session,
    joins: list[tuple[str, float, float]],
    outcome: BookingState,
    credit: CreditState,
) -> None:
    finish(db, booking["id"], *joins)
    assert booking_row(db, booking["id"]).state is outcome
    assert credit_state(db, booking["id"]) is credit


def test_nothing_is_settled_while_the_window_is_open(booking: dict[str, Any], db: Session) -> None:
    starting_in(db, booking["id"], timedelta(minutes=-30))  # window closes at +35
    housekeeping(db)
    assert booking_row(db, booking["id"]).state is BookingState.confirmed


def test_an_applied_credit_is_applied_once(
    booking: dict[str, Any], as_counsellor: TestClient, db: Session
) -> None:
    finish(db, booking["id"], ("parent", 0, 20), ("counsellor", 0, 20))
    housekeeping(db)
    assert credit_state(db, booking["id"]) is CreditState.applied
    # Completed is not correctable, so nothing can move the credit again.
    response = as_counsellor.post(
        f"{BOOKINGS}/{booking['id']}/correct", json={"outcome": "interrupted"}
    )
    assert response.json()["error"]["code"] == "outcome_not_correctable"
    assert credit_state(db, booking["id"]) is CreditState.applied


# --- corrections and problems (§7.4) ----------------------------------------------------------


def test_the_counsellor_corrects_an_interrupted_call_to_completed(
    booking: dict[str, Any], as_counsellor: TestClient, db: Session
) -> None:
    finish(db, booking["id"], ("parent", 0, 3), ("counsellor", 0, 3))
    out = as_counsellor.post(f"{BOOKINGS}/{booking['id']}/correct", json={"outcome": "completed"})
    assert out.json()["state"] == "completed"
    assert credit_state(db, booking["id"]) is CreditState.applied


def test_a_no_show_can_become_technical_trouble(
    booking: dict[str, Any], as_counsellor: TestClient, db: Session
) -> None:
    finish(db, booking["id"], ("counsellor", 0, 20))
    out = as_counsellor.post(f"{BOOKINGS}/{booking['id']}/correct", json={"outcome": "interrupted"})
    assert out.json()["state"] == "interrupted"
    assert credit_state(db, booking["id"]) is CreditState.available


def test_corrections_close_after_24_hours(
    booking: dict[str, Any], as_counsellor: TestClient, db: Session
) -> None:
    finish(db, booking["id"], ("parent", 0, 3), ("counsellor", 0, 3))
    row = booking_row(db, booking["id"])
    assert row.outcome_at is not None
    row.outcome_at -= timedelta(hours=25)
    db.commit()
    response = as_counsellor.post(
        f"{BOOKINGS}/{booking['id']}/correct", json={"outcome": "completed"}
    )
    assert response.json()["error"]["code"] == "correction_window_closed"


def test_only_the_counsellor_corrects(
    booking: dict[str, Any], as_parent: TestClient, db: Session
) -> None:
    finish(db, booking["id"], ("parent", 0, 3), ("counsellor", 0, 3))
    response = as_parent.post(f"{BOOKINGS}/{booking['id']}/correct", json={"outcome": "completed"})
    assert response.status_code == 403


def test_a_parents_report_changes_nothing_on_its_own(
    booking: dict[str, Any], as_parent: TestClient, db: Session
) -> None:
    finish(db, booking["id"], ("parent", 0, 20))
    out = as_parent.post(
        f"{BOOKINGS}/{booking['id']}/report-problem", json={"text": "ডাক্তার আসেননি"}
    ).json()
    assert out["state"] == "no_show_counsellor"
    assert [p["text"] for p in out["problems"]] == ["ডাক্তার আসেননি"]


def test_no_report_before_the_call(booking: dict[str, Any], as_parent: TestClient) -> None:
    response = as_parent.post(f"{BOOKINGS}/{booking['id']}/report-problem", json={"text": "x"})
    assert response.json()["error"]["code"] == "correction_window_closed"


# --- reminders (§3.2) -------------------------------------------------------------------------


def reminders(db: Session) -> list[int]:
    db.expire_all()
    rows = db.scalars(
        select(Notification).where(Notification.kind == NotificationKind.counselling_reminder)
    )
    return [n.payload_json["minutes"] for n in rows]


def test_reminders_an_hour_and_fifteen_minutes_before(booking: dict[str, Any], db: Session) -> None:
    starting_in(db, booking["id"], timedelta(minutes=90))
    housekeeping(db)
    assert reminders(db) == []
    starting_in(db, booking["id"], timedelta(minutes=59))
    housekeeping(db)
    housekeeping(db)
    assert reminders(db) == [60]
    starting_in(db, booking["id"], timedelta(minutes=14))
    housekeeping(db)
    assert reminders(db) == [60, 15]


def test_a_late_job_sends_only_the_nearer_reminder(booking: dict[str, Any], db: Session) -> None:
    starting_in(db, booking["id"], timedelta(minutes=10))
    housekeeping(db)
    assert reminders(db) == [15]
