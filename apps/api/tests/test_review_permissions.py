"""Who may touch a review, and what a panel reviewer still cannot reach (SCREENING_SPEC §8,
CLAUDE.md §2.5, §9).

Hand-transcribed from the design, like `test_permissions.py`, so a wrong table in the code
fails *here* rather than passing because both sides were generated from the same mistake.

The negative set is the important half. A panel reviewer has no `AccessGrant`, so
`resolve_access` returns None for them and every `/children/{child_id}` route 404s with no code
change at all — that is asserted directly at the bottom, as well as through HTTP.
"""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.permissions import Holder, Need, resolve_access
from app.models import AccessGrant, AuditLog, Child, GrantScope, Role, User
from app.models.base import utcnow
from tests.conftest import MakeChild, MakeUser
from tests.review_flow import claim, open_review_id, panel_doctor, submit
from tests.test_screening_results import part_one, replay
from tests.test_screenings import SCREENINGS, dob_months_ago

REVIEWS = "/api/v1/reviews"
ClientFor = Callable[[str], TestClient]


@pytest.fixture
def parent(make_user: MakeUser) -> User:
    return make_user(Role.parent)


@pytest.fixture
def child(parent: User, make_child: MakeChild) -> Child:
    return make_child(parent, name="Rafi", dob=dob_months_ago(36))


@pytest.fixture
def people(db: Session, make_user: MakeUser, child: Child) -> dict[str, User]:
    """One of every relationship to the child, plus two edge cases that must not work."""
    others: dict[str, User] = {
        "parent-other": make_user(Role.parent, email="parent-other@test.bd"),
        "teacher-approved": make_user(Role.teacher, email="teacher@test.bd"),
        "specialist-care-team": make_user(Role.specialist, email="careteam@test.bd"),
        "admin": make_user(Role.admin, email="admin@test.bd"),
    }
    db.add(
        AccessGrant(
            child_id=child.id, user_id=others["teacher-approved"].id, scope=GrantScope.education
        )
    )
    db.add(
        AccessGrant(
            child_id=child.id, user_id=others["specialist-care-team"].id, scope=GrantScope.clinical
        )
    )
    db.commit()
    others["specialist-panel"] = panel_doctor(db, make_user, "panel@test.bd")
    others["specialist-panel-other"] = panel_doctor(db, make_user, "panel-other@test.bd")
    # On the panel, but the account is switched off.
    inactive = panel_doctor(db, make_user, "panel-inactive@test.bd")
    inactive.is_active = False
    # On the panel yesterday, taken off today.
    depanelled = panel_doctor(db, make_user, "panel-ex@test.bd")
    depanelled.panel_reviewer_since = None
    db.commit()
    others["specialist-panel-inactive"] = inactive
    others["specialist-panel-depanelled"] = depanelled
    return others


@pytest.fixture
def submitted(parent: User, child: Child, client_for: ClientFor) -> int:
    as_parent = client_for("parent@test.bd")
    screening_id = part_one(as_parent, child.id)["id"]
    replay(as_parent, screening_id, "rtn", "elevated")
    return int(submit(as_parent, screening_id)["id"])


# --- the review endpoints ---------------------------------------------------------------------

# Everyone who is not the claiming reviewer. `None` means "not logged in at all".
# `claim` is tested separately, because success changes the world.
REVIEW_ROUTES: list[tuple[str, str]] = [
    ("GET", "{id}"),
    ("PUT", "{id}/draft"),
    ("POST", "{id}/approve"),
    ("POST", "{id}/retake"),
    ("POST", "{id}/release"),
    ("GET", "{id}/clips"),
]

# A panel reviewer who has not claimed this review, and anyone who is not a panel reviewer at
# all, both get 404: a non-reviewer must not learn that review 42 exists.
# `specialist-panel-inactive` is absent on purpose: a deactivated account cannot log in at
# all, which `test_a_deactivated_reviewer_cannot_even_log_in` asserts.
OUTSIDERS = [
    "parent-owner",
    "parent-other",
    "teacher-approved",
    "specialist-care-team",
    "specialist-panel-other",
    "specialist-panel-depanelled",
    "admin",
    None,
]


@pytest.mark.parametrize("who", OUTSIDERS)
@pytest.mark.parametrize(("method", "path"), REVIEW_ROUTES)
def test_only_the_claiming_reviewer_reaches_a_review(
    submitted: int,
    people: dict[str, User],
    db: Session,
    client: TestClient,
    client_for: ClientFor,
    who: str | None,
    method: str,
    path: str,
) -> None:
    review_id = open_review_id(db, submitted)
    emails = {
        "parent-owner": "parent@test.bd",
        "parent-other": "parent-other@test.bd",
        "teacher-approved": "teacher@test.bd",
        "specialist-care-team": "careteam@test.bd",
        "specialist-panel-other": "panel-other@test.bd",
        "specialist-panel-depanelled": "panel-ex@test.bd",
        "admin": "admin@test.bd",
    }
    if who is None:
        caller: TestClient = client
        expected = {401}
    else:
        caller = client_for(emails[who])
        expected = {404}
    response = caller.request(method, f"{REVIEWS}/{path.format(id=review_id)}", json={})
    assert response.status_code in expected, (who, method, path, response.text)


@pytest.mark.parametrize(
    "who",
    [
        "parent-owner",
        "parent-other",
        "teacher-approved",
        "specialist-care-team",
        "specialist-panel-depanelled",
        None,
    ],
)
def test_only_a_panel_reviewer_sees_the_queue(
    people: dict[str, User], client: TestClient, client_for: ClientFor, who: str | None
) -> None:
    emails = {
        "parent-owner": "parent@test.bd",
        "parent-other": "parent-other@test.bd",
        "teacher-approved": "teacher@test.bd",
        "specialist-care-team": "careteam@test.bd",
        "specialist-panel-depanelled": "panel-ex@test.bd",
    }
    caller = client if who is None else client_for(emails[who])
    for path in ("queue", "mine"):
        response = caller.get(f"{REVIEWS}/{path}")
        assert response.status_code == (401 if who is None else 404), (who, path)


def test_a_deactivated_reviewer_cannot_even_log_in(
    people: dict[str, User], client: TestClient
) -> None:
    """`is_panel_reviewer` also requires `is_active`, but it never gets that far: a switched-off
    account is refused at login, so there is no session to revoke."""
    response = client.post(
        "/api/v1/auth/login", json={"identifier": "panel-inactive@test.bd", "password": "demo1234"}
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "account_inactive"
    assert people["specialist-panel-inactive"].is_panel_reviewer is False


def test_depanelling_takes_effect_immediately(
    submitted: int, people: dict[str, User], db: Session, client_for: ClientFor
) -> None:
    """The user row is reloaded on every request, so there is no window where a removed
    reviewer still has the workspace open and working."""
    as_doctor = client_for("panel@test.bd")
    review_id = open_review_id(db, submitted)
    claim(as_doctor, review_id)
    assert as_doctor.get(f"{REVIEWS}/{review_id}").status_code == 200

    people["specialist-panel"].panel_reviewer_since = None
    db.commit()
    assert as_doctor.get(f"{REVIEWS}/{review_id}").status_code == 404
    assert as_doctor.get(f"{REVIEWS}/queue").status_code == 404


# --- the negative set: everything about the child a reviewer must not reach -------------------

# Every one of these 404s because `resolve_access` returns None for a panel reviewer. They are
# listed by hand so that adding a child route without thinking about reviewers shows up as a
# gap in this list, not as a quiet hole in production.
CHILD_ROUTES: list[tuple[str, str]] = [
    ("GET", ""),
    ("GET", "/profile"),
    ("PUT", "/profile"),
    ("GET", "/characteristics"),
    ("GET", "/grants"),
    ("GET", "/access-requests"),
    ("GET", "/activity"),
    ("POST", "/regenerate-code"),
    ("GET", "/diagnosis"),
    ("GET", "/care-plan"),
    ("GET", "/goals"),
    ("GET", "/medications"),
    ("GET", "/documents"),
    ("GET", "/logs"),
    ("POST", "/logs"),
    ("GET", "/screenings"),
    ("GET", "/chat"),
    ("DELETE", ""),
]


@pytest.mark.parametrize(("method", "path"), CHILD_ROUTES)
def test_a_panel_reviewer_cannot_reach_the_child_record(
    submitted: int,
    people: dict[str, User],
    child: Child,
    db: Session,
    client_for: ClientFor,
    method: str,
    path: str,
) -> None:
    as_doctor = client_for("panel@test.bd")
    claim(as_doctor, open_review_id(db, submitted))
    response = as_doctor.request(method, f"/api/v1/children/{child.id}{path}", json={})
    # 404 (no relationship) or 405 (the route doesn't take this method) — never 200 or 403,
    # both of which would mean the reviewer is inside the child's record.
    assert response.status_code in {404, 405, 422}, (method, path, response.status_code)


@pytest.mark.parametrize(("method", "path"), CHILD_ROUTES)
def test_a_counsellor_cannot_reach_the_child_record(
    people: dict[str, User],
    child: Child,
    db: Session,
    make_user: MakeUser,
    client_for: ClientFor,
    monkeypatch: pytest.MonkeyPatch,
    method: str,
    path: str,
) -> None:
    """COUNSELLING_SPEC §6: a booked counsellor — even one shown the session brief — has no
    `AccessGrant`, so every child route 404s for them exactly as for a panel reviewer."""
    from app.core.config import get_settings
    from tests.counselling_flow import LK_KEY, LK_SECRET, LK_URL, booked, make_counsellor

    settings = get_settings()
    monkeypatch.setattr(settings, "livekit_url", LK_URL)
    monkeypatch.setattr(settings, "livekit_api_key", LK_KEY)
    monkeypatch.setattr(settings, "livekit_api_secret", LK_SECRET)
    counsellor = make_counsellor(db, make_user)
    booking = booked(client_for("parent@test.bd"), counsellor.id, child.id, share_brief=True)
    as_counsellor = client_for("counsellor@test.bd")
    assert (
        as_counsellor.get(f"/api/v1/counselling/bookings/{booking['id']}/brief").status_code == 200
    )

    response = as_counsellor.request(method, f"/api/v1/children/{child.id}{path}", json={})
    assert response.status_code in {404, 405, 422}, (method, path, response.status_code)
    assert resolve_access(db, counsellor, child.id) is None


def test_the_child_never_appears_in_a_reviewers_own_list(
    submitted: int, people: dict[str, User], db: Session, client_for: ClientFor
) -> None:
    as_doctor = client_for("panel@test.bd")
    claim(as_doctor, open_review_id(db, submitted))
    assert as_doctor.get("/api/v1/children").json() == []
    assert as_doctor.get("/api/v1/access-requests").json() == []


def test_a_reviewer_cannot_reach_the_reports_or_make_a_share_link(
    submitted: int, people: dict[str, User], db: Session, client_for: ClientFor
) -> None:
    as_doctor = client_for("panel@test.bd")
    claim(as_doctor, open_review_id(db, submitted))
    for method, path in [
        ("GET", "report"),
        ("GET", "referral"),
        ("GET", "clinical-report"),
        ("GET", "shares"),
        ("POST", "shares"),
        ("GET", "chat"),
        ("POST", "submit"),
        ("DELETE", ""),
    ]:
        url = f"{SCREENINGS}/{submitted}/{path}".rstrip("/")
        response = as_doctor.request(method, url, json={})
        assert response.status_code == 404, (method, path, response.status_code)


def test_resolve_access_still_returns_none_for_a_panel_reviewer(
    people: dict[str, User], child: Child, db: Session
) -> None:
    """The structural guarantee, asserted directly rather than inferred from 404s."""
    reviewer = people["specialist-panel"]
    assert resolve_access(db, reviewer, child.id) is None
    # And the two review needs are in the table and false for every holder, so a stray
    # `authorize()` call 403s instead of raising KeyError.
    from app.core.permissions import PERMISSIONS

    for need in (Need.read_screening_review, Need.write_screening_review):
        assert PERMISSIONS[need] == {
            Holder.parent: False,
            Holder.education: False,
            Holder.clinical: False,
        }


# --- audit ------------------------------------------------------------------------------------


def audit_rows(db: Session, actor_id: int) -> list[tuple[str, str]]:
    db.expire_all()
    rows = db.scalars(
        select(AuditLog).where(AuditLog.actor_id == actor_id).order_by(AuditLog.id)
    ).all()
    return [(r.action, r.resource) for r in rows]


def test_every_reviewer_action_is_audited_against_the_child(
    submitted: int, people: dict[str, User], child: Child, db: Session, client_for: ClientFor
) -> None:
    """CLAUDE.md §9: audit isn't lost by skipping `authorize()` — it is written in one new
    function instead of inherited from one existing one."""
    reviewer = people["specialist-panel"]
    as_doctor = client_for("panel@test.bd")
    review_id = open_review_id(db, submitted)
    claim(as_doctor, review_id)
    as_doctor.get(f"{REVIEWS}/{review_id}")
    as_doctor.put(f"{REVIEWS}/{review_id}/draft", json={"confirmed_class": "low"})

    rows = audit_rows(db, reviewer.id)
    assert rows, "a reviewer's access must be audited"
    assert all(resource == f"screening_review:{review_id}" for _, resource in rows), rows
    assert {action for action, _ in rows} == {"read", "write", "claim"}
    # Against the child, so it shows in the parent's own activity feed.
    logged = db.scalars(select(AuditLog).where(AuditLog.actor_id == reviewer.id)).all()
    assert {row.child_id for row in logged} == {child.id}
    # And the resource is never a filename, a URL or anything containing child data.
    assert all(":" in row.resource and row.resource.split(":")[1].isdigit() for row in logged)


def test_the_parent_sees_the_review_in_their_activity_feed(
    submitted: int, people: dict[str, User], child: Child, db: Session, client_for: ClientFor
) -> None:
    claim(client_for("panel@test.bd"), open_review_id(db, submitted))
    feed = client_for("parent@test.bd").get(f"/api/v1/children/{child.id}/activity").json()
    entries: list[dict[str, Any]] = feed["items"] if isinstance(feed, dict) else feed
    # The feed shows the resource *kind*; the row's id stays server-side.
    resources = {entry["resource"] for entry in entries}
    assert "screening_review" in resources, resources
    actors = {entry["actor"]["name"] for entry in entries if "actor" in entry}
    assert "Dr. Panel Reviewer" in actors


def test_a_refused_request_writes_no_audit_row(
    submitted: int, people: dict[str, User], db: Session, client_for: ClientFor
) -> None:
    """A refused request must not leave a trace that says the child's data was touched."""
    reviewer = people["specialist-panel-other"]
    review_id = open_review_id(db, submitted)
    other = client_for("panel-other@test.bd")
    claim(client_for("panel@test.bd"), review_id)
    assert other.get(f"{REVIEWS}/{review_id}").status_code == 409
    assert audit_rows(db, reviewer.id) == []


def test_claim_expiry_is_read_from_settings(db: Session) -> None:
    from datetime import timedelta

    from app.core.reviews import claim_expired
    from app.models import ScreeningReview

    review = ScreeningReview(screening_id=1, attempt=1, submitted_at=utcnow())
    assert claim_expired(review) is False  # never claimed
    review.claimed_at = utcnow() - timedelta(hours=23)
    assert claim_expired(review) is False
    review.claimed_at = utcnow() - timedelta(hours=25)
    assert claim_expired(review) is True
    review.decided_at = utcnow()
    assert claim_expired(review) is False  # a decided review is never reclaimed
