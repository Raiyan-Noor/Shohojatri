"""Helpers for driving the AI-draft → doctor-review → signed-report flow in tests.

Shared, because almost every screening test now needs a signed report before it can look at
anything the parent sees.
"""

from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Role, ScreeningReview, User
from app.models.base import utcnow
from tests.conftest import MakeUser

SCREENINGS = "/api/v1/screenings"
REVIEWS = "/api/v1/reviews"

# A plausible verdict: long enough for the 50-character floor, cautious, and never a diagnosis.
NARRATIVE = (
    "ভিডিওগুলো দেখেছি। নাম ধরে ডাকলে সাড়া দিতে দেরি হয়েছে এবং চোখে চোখ রাখা কম। "
    "একজন বিশেষজ্ঞের সরাসরি মূল্যায়ন প্রয়োজন। এটি কোনো রোগনির্ণয় নয়।"
)
NEXT_STEPS = [{"key": "recommendations.class.elevated"}, {"text": "শ্রবণ পরীক্ষা করান"}]


def submit(client: TestClient, screening_id: int, **body: Any) -> dict[str, Any]:
    """Scores the AI draft and puts the screening in the panel's queue."""
    payload = {"review_consent": True, **body}
    response = client.post(f"{SCREENINGS}/{screening_id}/submit", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def panel_doctor(db: Session, make_user: MakeUser, email: str = "panel@test.bd") -> User:
    """A specialist on the review panel. The report will carry their name."""
    doctor = make_user(
        Role.specialist,
        email=email,
        name="Dr. Panel Reviewer",
        registration_no="TEST-9001",
        specialty="Child neurodevelopment",
        organisation="Test Centre",
        verified=True,
        panel_reviewer_since=utcnow(),
    )
    return doctor


def queue(client: TestClient) -> list[dict[str, Any]]:
    response = client.get(f"{REVIEWS}/queue")
    assert response.status_code == 200, response.text
    return response.json()


def claim(client: TestClient, review_id: int) -> dict[str, Any]:
    response = client.post(f"{REVIEWS}/{review_id}/claim")
    assert response.status_code == 200, response.text
    return response.json()


def approve(client: TestClient, review_id: int, **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "confirmed_class": "elevated",
        "narrative": NARRATIVE,
        "narrative_locale": "bn",
        "next_steps": NEXT_STEPS,
        "strengths_text": "খেলনায় আগ্রহ আছে।",
        "confirm": True,
        **overrides,
    }
    response = client.post(f"{REVIEWS}/{review_id}/approve", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def open_review_id(db: Session, screening_id: int) -> int:
    """The live review attempt for this screening, straight from the database — the queue
    deliberately doesn't carry a screening id."""
    row = db.scalar(
        select(ScreeningReview)
        .where(ScreeningReview.screening_id == screening_id, ScreeningReview.decided_at.is_(None))
        .order_by(ScreeningReview.attempt.desc())
    )
    assert row is not None, f"no open review for screening {screening_id}"
    return row.id


def review_and_sign(
    db: Session,
    make_user: MakeUser,
    client_for: Callable[[str], TestClient],
    screening_id: int,
    *,
    email: str = "panel@test.bd",
    **overrides: Any,
) -> dict[str, Any]:
    """Claim → approve + sign, for an already-submitted screening. Returns the signed review."""
    panel_doctor(db, make_user, email)
    as_doctor = client_for(email)
    review_id = open_review_id(db, screening_id)
    claim(as_doctor, review_id)
    signed = approve(as_doctor, review_id, **overrides)
    db.expire_all()
    return signed
