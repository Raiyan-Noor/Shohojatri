"""Helpers for counselling tests: LiveKit switched on, a counsellor who is free all week, and
shortcuts for booking, moving a booking in time and sending signed webhooks."""

import base64
import hashlib
import json
from collections.abc import Callable
from datetime import datetime, time, timedelta
from typing import Any

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import (
    CounsellingBooking,
    CounsellorAvailability,
    CounsellorProfile,
    Role,
    User,
)
from app.models.base import utcnow
from tests.conftest import MakeUser

COUNSELLING = "/api/v1/counselling"
BOOKINGS = f"{COUNSELLING}/bookings"
WEBHOOK = "/api/v1/calls/webhook"
LK_KEY = "APItestkey"
LK_SECRET = "livekit-test-secret-not-for-production"
LK_URL = "wss://test.livekit.cloud"

ClientFor = Callable[[str], TestClient]


@pytest.fixture
def livekit(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "livekit_url", LK_URL)
    monkeypatch.setattr(settings, "livekit_api_key", LK_KEY)
    monkeypatch.setattr(settings, "livekit_api_secret", LK_SECRET)
    monkeypatch.setattr(settings, "livekit_region", "Singapore")


def make_counsellor(
    db: Session,
    make_user: MakeUser,
    email: str = "counsellor@test.bd",
    *,
    fee: int = 500,
    minutes: int = 20,
    name: str = "Dr. Counsellor",
) -> User:
    """On the counselling panel, free every day 00:00-23:40 Dhaka time."""
    user = make_user(
        Role.specialist,
        email=email,
        name=name,
        registration_no="TEST-7001",
        specialty="Child psychiatry",
        organisation="Test Clinic",
        verified=True,
        counsellor_since=utcnow(),
    )
    db.add(
        CounsellorProfile(
            user_id=user.id, fee_bdt=fee, session_minutes=minutes, languages=["bn", "en"]
        )
    )
    for weekday in range(7):
        db.add(
            CounsellorAvailability(
                counsellor_id=user.id,
                weekday=weekday,
                start_local=time(0, 0),
                end_local=time(23, 40),
            )
        )
    db.commit()
    return user


def slots(client: TestClient, counsellor_id: int) -> list[str]:
    response = client.get(f"{COUNSELLING}/counsellors/{counsellor_id}/slots")
    assert response.status_code == 200, response.text
    return list(response.json()["slots"])


def book(
    client: TestClient,
    counsellor_id: int,
    child_id: int,
    *,
    starts_at: str | None = None,
    amount: str = "0.00",
    fee: int = 500,
    **extra: Any,
) -> Any:
    """POST /counselling/bookings, at the first free slot unless one is given."""
    body = {
        "counsellor_id": counsellor_id,
        "child_id": child_id,
        "starts_at": starts_at or slots(client, counsellor_id)[0],
        "fee_shown": fee,
        "amount_shown": amount,
        "consent": True,
        **extra,
    }
    return client.post(BOOKINGS, json=body)


def booked(client: TestClient, counsellor_id: int, child_id: int, **kwargs: Any) -> dict[str, Any]:
    response = book(client, counsellor_id, child_id, **kwargs)
    assert response.status_code == 201, response.text
    return dict(response.json()["booking"])


def move(db: Session, booking_id: int, starts_at: datetime) -> CounsellingBooking:
    """Moves a booking in time, keeping its length, so windows can be tested from now."""
    db.expire_all()
    booking = db.get(CounsellingBooking, booking_id)
    assert booking is not None
    length = booking.ends_at - booking.starts_at
    booking.starts_at = starts_at
    booking.ends_at = starts_at + length
    db.commit()
    return booking


def starting_in(db: Session, booking_id: int, delta: timedelta) -> CounsellingBooking:
    return move(db, booking_id, utcnow() + delta)


def signed_webhook(
    client: TestClient,
    event: dict[str, Any],
    *,
    secret: str = LK_SECRET,
    key: str = LK_KEY,
    tamper: bool = False,
    expires_in: timedelta = timedelta(minutes=5),
) -> Any:
    """Posts `event` the way LiveKit does: a JWT in Authorization carrying the body's hash."""
    body = json.dumps(event).encode()
    digest = base64.b64encode(hashlib.sha256(body).digest()).decode()
    now = utcnow()
    token = jwt.encode(
        {
            "iss": key,
            "sha256": digest,
            "nbf": int(now.timestamp()),
            "exp": int((now + expires_in).timestamp()),
        },
        secret,
        algorithm="HS256",
    )
    if tamper:
        body = body.replace(b"participant_joined", b"participant_left")
    return client.post(
        WEBHOOK,
        content=body,
        headers={"Authorization": token, "Content-Type": "application/webhook+json"},
    )


def presence(room: str, identity: str, kind: str, at: datetime, event_id: str) -> dict[str, Any]:
    return {
        "event": f"participant_{kind}",
        "id": event_id,
        "createdAt": str(int(at.timestamp())),
        "room": {"name": room, "sid": "RM_test"},
        "participant": {"identity": identity, "sid": f"PA_{identity}"},
    }


def booking_row(db: Session, booking_id: int) -> CounsellingBooking:
    db.expire_all()
    row = db.get(CounsellingBooking, booking_id)
    assert row is not None
    return row
