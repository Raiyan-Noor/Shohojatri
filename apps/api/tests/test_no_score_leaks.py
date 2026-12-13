"""The 0-100 score must never reach a parent (SCREENING_SPEC §6.6).

This is the highest-value test in the whole change. The score used to be on nine distinct
parent-reachable paths, one of them an LLM prompt, and "we removed it from the response model"
is not the same claim as "it is nowhere in the bytes". So this walks every parent-reachable
surface for an approved screening and scans it *recursively*, by key **and** by value — the
value scan is what catches a score that reappears under an innocent name.
"""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.ai import counsellor_brief, results_chat
from app.core.config import get_settings
from app.models import Child, CounsellingBooking, Role, Screening, User
from tests.conftest import MakeChild, MakeUser
from tests.review_flow import review_and_sign, submit
from tests.test_screening_results import part_one, replay, worried_option
from tests.test_screenings import SCREENINGS, dob_months_ago

ClientFor = Callable[[str], TestClient]

# Field names that only ever belong to the AI draft.
FORBIDDEN_KEYS = {
    "score",
    "risk_class",
    "score_class",
    "floors",
    "components",
    "confidence",
    "top_concerns",
    "excluded_tasks",
    "score_bands",
    "weights",
    "early_signs_score",
    "score_parts",
    "red_flags",
    "concern",
    "ai_score",
    "ai_class",
    "clinical_note",
}


@pytest.fixture
def parent(make_user: MakeUser) -> User:
    return make_user(Role.parent)


@pytest.fixture
def child(parent: User, make_child: MakeChild) -> Child:
    return make_child(parent, name="Rafi", dob=dob_months_ago(36))


@pytest.fixture
def as_parent(parent: User, client_for: ClientFor) -> TestClient:
    return client_for("parent@test.bd")


@pytest.fixture
def approved(
    as_parent: TestClient, child: Child, db: Session, make_user: MakeUser, client_for: ClientFor
) -> int:
    """A worried screening with real activity data, so the draft score is well clear of zero —
    a leak of `0` would be indistinguishable from a missing field."""
    screening_id = part_one(as_parent, child.id, worried_option)["id"]
    for task in ("calibration", "rtn", "joint_attention", "imitation"):
        replay(as_parent, screening_id, task, "elevated")
    submit(as_parent, screening_id)
    review_and_sign(db, make_user, client_for, screening_id, confirmed_class="elevated")
    return screening_id


def ai_score(db: Session, screening_id: int) -> int:
    screening = db.get(Screening, screening_id)
    assert screening is not None and screening.result_json is not None
    score = screening.result_json["score"]
    assert isinstance(score, int) and score > 0, "the fixture must produce a non-zero score"
    return score


def offending_keys(payload: Any, path: str = "") -> list[str]:
    found: list[str] = []
    if isinstance(payload, dict):
        for key, value in payload.items():
            where = f"{path}.{key}" if path else str(key)
            if key in FORBIDDEN_KEYS:
                found.append(where)
            found += offending_keys(value, where)
    elif isinstance(payload, list):
        for index, value in enumerate(payload):
            found += offending_keys(value, f"{path}[{index}]")
    return found


def numbers_in(payload: Any) -> list[float]:
    if isinstance(payload, bool):
        return []
    if isinstance(payload, int | float):
        return [float(payload)]
    if isinstance(payload, dict):
        return [n for value in payload.values() for n in numbers_in(value)]
    if isinstance(payload, list):
        return [n for value in payload for n in numbers_in(value)]
    return []


def assert_clean(label: str, payload: Any, score: int) -> None:
    leaked = offending_keys(payload)
    assert not leaked, f"{label} carries draft fields: {leaked}"
    # The value scan: the same number could arrive under any name at all.
    assert score not in numbers_in(payload), f"{label} carries the literal score {score}"


def test_no_parent_reachable_surface_carries_the_score(
    approved: int,
    as_parent: TestClient,
    client: TestClient,
    db: Session,
) -> None:
    score = ai_score(db, approved)
    child_id = db.get(Screening, approved).child_id

    surfaces: list[tuple[str, Any]] = [
        ("GET /screenings/{id}", as_parent.get(f"{SCREENINGS}/{approved}").json()),
        (
            "GET /children/{id}/screenings",
            as_parent.get(f"/api/v1/children/{child_id}/screenings").json(),
        ),
        ("GET /screenings/{id}/report", as_parent.get(f"{SCREENINGS}/{approved}/report").json()),
        (
            "GET /screenings/{id}/referral",
            as_parent.get(f"{SCREENINGS}/{approved}/referral").json(),
        ),
        ("GET /screenings/{id}/pending", as_parent.get(f"{SCREENINGS}/{approved}/pending").json()),
        ("GET /children/{id}", as_parent.get(f"/api/v1/children/{child_id}").json()),
        ("GET /children", as_parent.get("/api/v1/children").json()),
    ]

    share = as_parent.post(f"{SCREENINGS}/{approved}/shares", json={}).json()
    surfaces.append(("GET /share/{token}", client.get(f"/api/v1/share/{share['token']}").json()))

    for label, payload in surfaces:
        assert_clean(label, payload, score)


def test_the_llm_prompt_block_carries_no_score(approved: int, db: Session) -> None:
    """The ninth and least obvious surface: the parent is one question away from the model
    repeating anything in this dict."""
    screening = db.get(Screening, approved)
    assert screening is not None
    data = results_chat._screening_data(screening)
    assert_clean("results_chat prompt", data, ai_score(db, approved))
    # It must still be useful: the doctor's conclusion is what the model explains.
    assert data["doctors_conclusion"]["level"] == "elevated"
    assert data["doctors_conclusion"]["doctors_findings"]
    assert data["questionnaire"] and data["games"]


def test_the_prompt_text_tells_the_model_it_has_no_score() -> None:
    prompt = results_chat.prompt()
    assert "You do not have a score" in prompt.text
    # `with_safety` appends the safety prompt's own version.
    assert prompt.version.startswith("results_explainer-3")


def test_the_clinical_report_does_carry_the_score(
    approved: int, db: Session, child: Child, make_user: MakeUser, client_for: ClientFor
) -> None:
    """The mirror image, so this suite can't pass by the score having vanished entirely."""
    from app.models import AccessGrant, GrantScope

    doctor = make_user(Role.specialist, email="careteam@test.bd")
    db.add(AccessGrant(child_id=child.id, user_id=doctor.id, scope=GrantScope.clinical))
    db.commit()
    report = client_for("careteam@test.bd").get(f"{SCREENINGS}/{approved}/clinical-report").json()
    assert report["result"]["score"] == ai_score(db, approved)
    assert offending_keys(report), "the clinician report is supposed to carry the draft"


def test_the_counselling_brief_carries_no_score(
    approved: int,
    as_parent: TestClient,
    child: Child,
    db: Session,
    make_user: MakeUser,
    client_for: ClientFor,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A counsellor is not a panel reviewer: what the parent shares with them is the signed
    result, never the draft (COUNSELLING_SPEC §6)."""
    from tests.counselling_flow import LK_KEY, LK_SECRET, LK_URL, booked, make_counsellor

    settings = get_settings()
    monkeypatch.setattr(settings, "livekit_url", LK_URL)
    monkeypatch.setattr(settings, "livekit_api_key", LK_KEY)
    monkeypatch.setattr(settings, "livekit_api_secret", LK_SECRET)
    counsellor = make_counsellor(db, make_user)
    booking = booked(as_parent, counsellor.id, child.id, share_brief=True)
    as_counsellor = client_for("counsellor@test.bd")

    brief = as_counsellor.get(f"/api/v1/counselling/bookings/{booking['id']}/brief").json()
    assert_clean("GET /counselling/bookings/{id}/brief", brief, ai_score(db, approved))
    # It must still be useful: the doctor's class and words are there.
    assert brief["screening"]["confirmed_class"] == "elevated"
    assert brief["screening"]["narrative"]
    # Shohojatri AI over the brief (§6.1) is built from the stored snapshot, not the response.
    row = db.get(CounsellingBooking, booking["id"])
    assert row is not None and row.brief_json is not None
    data = counsellor_brief.brief_data(row.brief_json, row.reason_text)
    assert_clean("counsellor_brief prompt", data, ai_score(db, approved))
    assert data["signed_screening"]["level_confirmed_by_doctor"] == "elevated"
    for viewer in (as_parent, as_counsellor):
        listed = viewer.get(f"/api/v1/counselling/bookings/{booking['id']}").json()
        assert_clean("GET /counselling/bookings/{id}", listed, ai_score(db, approved))
