"""The review state machine (SCREENING_SPEC §8).

in_progress ──submit──▶ submitted ──claim──▶ in_review ──approve+sign──▶ approved
                            ▲                    │
                            └──release/expire────┤
                                                 └──request retake──▶ retake_requested
                                                                           │
                            in_progress ◀──parent starts retake───────────┘
"""

from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Child,
    Notification,
    NotificationKind,
    Role,
    Screening,
    ScreeningReview,
    ScreeningStatus,
    User,
)
from app.models.base import utcnow
from tests.conftest import MakeChild, MakeUser
from tests.review_flow import (
    NARRATIVE,
    NEXT_STEPS,
    approve,
    claim,
    open_review_id,
    panel_doctor,
    queue,
    submit,
)
from tests.test_screening_results import part_one, replay
from tests.test_screenings import CONSENT_V1, SCREENINGS, dob_months_ago, start

REVIEWS = "/api/v1/reviews"
ClientFor = Callable[[str], TestClient]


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
def doctor(db: Session, make_user: MakeUser) -> User:
    return panel_doctor(db, make_user)


@pytest.fixture
def as_doctor(doctor: User, client_for: ClientFor) -> TestClient:
    return client_for("panel@test.bd")


@pytest.fixture
def submitted(as_parent: TestClient, child: Child) -> int:
    screening_id = part_one(as_parent, child.id)["id"]
    replay(as_parent, screening_id, "rtn", "elevated")
    return int(submit(as_parent, screening_id)["id"])


def status_of(db: Session, screening_id: int) -> ScreeningStatus:
    db.expire_all()
    screening = db.get(Screening, screening_id)
    assert screening is not None
    return screening.status


# --- submit -----------------------------------------------------------------------------------


def test_submitting_under_the_old_consent_is_refused(as_parent: TestClient, child: Child) -> None:
    """You cannot upload video, or send a screening to a doctor, under a consent text that
    promised nothing would leave the device. Enforced server-side, not in copy."""
    screening = start(as_parent, child.id, consent=False)
    accepted = as_parent.post(
        f"{SCREENINGS}/{screening['id']}/consent", json={"version": CONSENT_V1}
    )
    assert accepted.status_code == 200
    from tests.test_screening_results import calm

    for item in screening["items"]:
        as_parent.put(
            f"{SCREENINGS}/{screening['id']}/answers/{item['id']}", json={"option": calm(item)}
        )
    as_parent.post(f"{SCREENINGS}/{screening['id']}/questionnaire", json={})
    refused = as_parent.post(
        f"{SCREENINGS}/{screening['id']}/submit", json={"review_consent": True}
    )
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "consent_outdated"
    assert refused.json()["error"]["detail"] == {"version": "screening-consent-4"}


def test_submit_snapshots_the_draft_and_notifies_the_panel(
    # `doctor` first: they have to be on the panel *before* the screening is submitted to be
    # notified, which is the same ordering a real deployment has.
    doctor: User,
    submitted: int,
    db: Session,
) -> None:
    review = db.scalar(select(ScreeningReview).where(ScreeningReview.screening_id == submitted))
    screening = db.get(Screening, submitted)
    assert review is not None and screening is not None and screening.result_json is not None
    assert review.attempt == 1 and review.reviewer_id is None
    # Snapshotted, so doctor-vs-AI agreement can be measured later even if the engine changes.
    assert review.ai_score == screening.result_json["score"]
    assert review.ai_class == screening.result_json["risk_class"]
    assert review.ai_scoring_version == screening.scoring_version

    notes = db.scalars(select(Notification).where(Notification.user_id == doctor.id)).all()
    assert [n.kind for n in notes] == [NotificationKind.screening_in_queue]
    # No child name in a queue notification: an unclaimed screening is metadata only.
    assert set(notes[0].payload_json) == {"review_id", "age_months"}


# --- claim ------------------------------------------------------------------------------------


def test_the_queue_shows_metadata_only_until_it_is_claimed(
    submitted: int, as_doctor: TestClient
) -> None:
    [row] = queue(as_doctor)
    assert set(row) == {
        "id",
        "screening_id",
        "attempt",
        "submitted_at",
        "waiting_days",
        "age_months",
        "locale",
        "is_demo",
        "tasks",
        "claimed",
    }
    assert row["age_months"] == 36 and row["tasks"] == 1 and not row["claimed"]

    draft = claim(as_doctor, row["id"])
    # Only now: the name, DOB and sex, because an assessment from video is meaningless without
    # them. And nothing else about the child.
    assert draft["child"] == {"name": "Rafi", "dob": draft["child"]["dob"], "sex": None}
    assert draft["ai_class"] and draft["report"]["result"]["score"] is not None


def test_claiming_a_claimed_review_is_a_conflict(
    submitted: int,
    as_doctor: TestClient,
    db: Session,
    make_user: MakeUser,
    client_for: ClientFor,
) -> None:
    review_id = open_review_id(db, submitted)
    claim(as_doctor, review_id)
    panel_doctor(db, make_user, "panel2@test.bd")
    other = client_for("panel2@test.bd")

    refused = other.post(f"{REVIEWS}/{review_id}/claim")
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "review_already_claimed"
    # And it is gone from their queue, so they aren't invited to try.
    assert queue(other) == []
    # Reading it tells them someone has it, rather than pretending it doesn't exist.
    peek = other.get(f"{REVIEWS}/{review_id}")
    assert peek.status_code == 409
    assert peek.json()["error"]["code"] == "review_claimed_by_other"


def test_two_claims_race_to_exactly_one_winner(
    submitted: int,
    db: Session,
    make_user: MakeUser,
    client_for: ClientFor,
    doctor: User,
) -> None:
    """Exercises the `rowcount == 0` path in `core/reviews.claim`. WEB_CONCURRENCY is 2 with no
    shared state, so an in-process lock would be wrong."""
    panel_doctor(db, make_user, "panel2@test.bd")
    first, second = client_for("panel@test.bd"), client_for("panel2@test.bd")
    review_id = open_review_id(db, submitted)
    codes = [c.post(f"{REVIEWS}/{review_id}/claim").status_code for c in (first, second)]
    assert sorted(codes) == [200, 409]


def test_an_expired_claim_is_stolen_and_the_old_draft_kept(
    submitted: int,
    as_doctor: TestClient,
    db: Session,
    make_user: MakeUser,
    client_for: ClientFor,
) -> None:
    """Without this, a reviewer who claims and vanishes blocks a parent forever."""
    review_id = open_review_id(db, submitted)
    claim(as_doctor, review_id)
    as_doctor.put(f"{REVIEWS}/{review_id}/draft", json={"narrative": "half written"})

    stale = db.get(ScreeningReview, review_id)
    stale.claimed_at = utcnow() - timedelta(hours=25)
    db.commit()

    panel_doctor(db, make_user, "panel2@test.bd")
    other = client_for("panel2@test.bd")
    assert [r["id"] for r in queue(other)] == [review_id]
    fresh = claim(other, review_id)
    assert fresh["id"] != review_id and fresh["attempt"] == 2
    assert fresh["narrative"] is None

    db.expire_all()
    old = db.get(ScreeningReview, review_id)
    assert old.released_at is not None and old.narrative == "half written"
    # The first reviewer loses the workspace immediately.
    assert as_doctor.get(f"{REVIEWS}/{review_id}").status_code == 409


def test_release_opens_a_new_attempt(submitted: int, as_doctor: TestClient, db: Session) -> None:
    review_id = open_review_id(db, submitted)
    claim(as_doctor, review_id)
    assert status_of(db, submitted) is ScreeningStatus.in_review
    assert as_doctor.post(f"{REVIEWS}/{review_id}/release").status_code == 200
    assert status_of(db, submitted) is ScreeningStatus.submitted
    assert open_review_id(db, submitted) != review_id
    assert as_doctor.get(f"{REVIEWS}/{review_id}").status_code == 409


# --- approve ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("label", "changes"),
    [
        ("a 20-character narrative", {"narrative": "অনেক ছোট মন্তব্য"}),
        ("no class", {"confirmed_class": None}),
        ("no locale", {"narrative_locale": None}),
        ("no next steps", {"next_steps": []}),
        ("no confirmation tick", {"confirm": False}),
    ],
)
def test_approve_refuses_an_incomplete_verdict(
    submitted: int, as_doctor: TestClient, db: Session, label: str, changes: dict[str, Any]
) -> None:
    review_id = open_review_id(db, submitted)
    claim(as_doctor, review_id)
    body: dict[str, Any] = {
        "confirmed_class": "elevated",
        "narrative": NARRATIVE,
        "narrative_locale": "bn",
        "next_steps": NEXT_STEPS,
        "confirm": True,
        **changes,
    }
    response = as_doctor.post(f"{REVIEWS}/{review_id}/approve", json=body)
    assert response.status_code == 422, label
    assert status_of(db, submitted) is ScreeningStatus.in_review


def test_approving_signs_and_notifies_the_parent(
    submitted: int,
    as_doctor: TestClient,
    as_parent: TestClient,
    db: Session,
    child: Child,
    parent: User,
) -> None:
    review_id = open_review_id(db, submitted)
    claim(as_doctor, review_id)
    signed = approve(as_doctor, review_id, confirmed_class="moderate")
    assert signed["decision"] == "approved" and signed["decided_at"]
    assert signed["signed_by"]["signer_name"] == "Dr. Panel Reviewer"
    assert status_of(db, submitted) is ScreeningStatus.approved

    notes = db.scalars(select(Notification).where(Notification.user_id == parent.id)).all()
    kinds = [n.kind for n in notes]
    assert NotificationKind.screening_approved in kinds
    approval = next(n for n in notes if n.kind == NotificationKind.screening_approved)
    assert approval.payload_json["doctor_name"] == "Dr. Panel Reviewer"
    assert approval.payload_json["child_name"] == "Rafi"
    # And through the API: the text needs every one of these, or the bell shows the raw key.
    listed = as_parent.get("/api/v1/notifications").json()["items"]
    payload = next(n["payload"] for n in listed if n["kind"] == "screening_approved")
    assert payload["doctor_name"] == "Dr. Panel Reviewer"
    assert payload["child_name"] == "Rafi"
    assert payload["screening_id"] == submitted


def test_a_signed_review_is_immutable(submitted: int, as_doctor: TestClient, db: Session) -> None:
    review_id = open_review_id(db, submitted)
    claim(as_doctor, review_id)
    approve(as_doctor, review_id)
    for method, path, body in [
        ("PUT", "draft", {"narrative": "changed my mind"}),
        ("POST", "retake", {"tasks": ["rtn"], "reason": "please do it again clearly"}),
    ]:
        response = as_doctor.request(method, f"{REVIEWS}/{review_id}/{path}", json=body)
        assert response.status_code == 409, path
        assert response.json()["error"]["code"] == "review_decided"
    second = as_doctor.post(
        f"{REVIEWS}/{review_id}/approve",
        json={
            "confirmed_class": "low",
            "narrative": NARRATIVE,
            "narrative_locale": "bn",
            "next_steps": NEXT_STEPS,
            "confirm": True,
        },
    )
    assert second.status_code == 409 and second.json()["error"]["code"] == "review_decided"


def test_the_draft_autosaves(submitted: int, as_doctor: TestClient, db: Session) -> None:
    review_id = open_review_id(db, submitted)
    claim(as_doctor, review_id)
    saved = as_doctor.put(
        f"{REVIEWS}/{review_id}/draft",
        json={"confirmed_class": "moderate", "clinical_note": "needs hearing review"},
    ).json()
    assert saved["confirmed_class"] == "moderate" and saved["draft_saved_at"]
    # Only the fields sent are changed.
    again = as_doctor.put(f"{REVIEWS}/{review_id}/draft", json={"narrative": "partial"}).json()
    assert again["confirmed_class"] == "moderate" and again["narrative"] == "partial"
    assert again["clinical_note"] == "needs hearing review"


# --- retake -----------------------------------------------------------------------------------


def test_retake_round_trip_keeps_the_answers(
    submitted: int, as_doctor: TestClient, as_parent: TestClient, db: Session
) -> None:
    review_id = open_review_id(db, submitted)
    claim(as_doctor, review_id)
    asked = as_doctor.post(
        f"{REVIEWS}/{review_id}/retake",
        json={"tasks": ["rtn"], "reason": "The child was out of frame for most of the clip."},
    )
    assert asked.status_code == 200 and asked.json()["decision"] == "retake"
    assert status_of(db, submitted) is ScreeningStatus.retake_requested

    summary = as_parent.get(f"{SCREENINGS}/{submitted}").json()
    assert summary["retake_tasks"] == ["rtn"]
    pending = as_parent.get(f"{SCREENINGS}/{submitted}/pending").json()
    assert pending["retake_tasks"] == ["rtn"] and pending["retake_reason"]

    restarted = as_parent.post(f"{SCREENINGS}/{submitted}/retake")
    assert restarted.status_code == 200
    screening = restarted.json()
    assert screening["status"] == "in_progress"
    # Answers kept; only the flagged activity is gone.
    assert screening["answered"] == screening["total"] == 20
    assert [t["task"] for t in screening["tasks"]] == []
    assert screening["finalized_at"] is None

    replay(as_parent, submitted, "rtn", "typical")
    again = submit(as_parent, submitted)
    assert again["status"] == "submitted"
    db.expire_all()
    attempts = db.scalars(
        select(ScreeningReview).where(ScreeningReview.screening_id == submitted)
    ).all()
    assert sorted(r.attempt for r in attempts) == [1, 2]


def test_retake_without_a_request_is_refused(submitted: int, as_parent: TestClient) -> None:
    response = as_parent.post(f"{SCREENINGS}/{submitted}/retake")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "retake_not_requested"


# --- revocation and deletion -------------------------------------------------------------------


def test_withdrawing_a_report_puts_the_screening_back_in_review(
    submitted: int, as_doctor: TestClient, as_parent: TestClient, db: Session
) -> None:
    """A parent must see a withdrawal, never a silently changed report."""
    review_id = open_review_id(db, submitted)
    claim(as_doctor, review_id)
    approve(as_doctor, review_id)

    withdrawn = as_doctor.post(
        f"{REVIEWS}/{review_id}/withdraw",
        json={"reason": "Wrong child's screening was attached to this review."},
    )
    assert withdrawn.status_code == 200
    assert status_of(db, submitted) is ScreeningStatus.in_review
    # The report is gone from the parent's view, and the summary stops claiming a class.
    assert as_parent.get(f"{SCREENINGS}/{submitted}/report").status_code == 409
    summary = as_parent.get(f"{SCREENINGS}/{submitted}").json()
    assert summary["confirmed_class"] is None and summary["doctor_name"] is None
    db.expire_all()
    review = db.get(ScreeningReview, review_id)
    assert review.revoked_at is not None and "Wrong child" in review.revoked_reason
    # It is back in the shared queue as a fresh attempt, claimable by any panel doctor.
    queued = [r for r in as_doctor.get(f"{REVIEWS}/queue").json() if r["id"] != review_id]
    assert [r["screening_id"] for r in queued] == [submitted]
    # A second withdrawal is a no-op rather than an error the UI has to explain, and queues
    # nothing more.
    assert as_doctor.post(
        f"{REVIEWS}/{review_id}/withdraw", json={"reason": "x" * 20}
    ).status_code in (200, 404)
    db.expire_all()
    assert len(db.get(Screening, submitted).reviews) == 2


def test_a_parent_deleting_a_claimed_screening_ends_the_review(
    submitted: int, as_doctor: TestClient, as_parent: TestClient, db: Session
) -> None:
    review_id = open_review_id(db, submitted)
    claim(as_doctor, review_id)
    assert as_parent.delete(f"{SCREENINGS}/{submitted}").status_code == 200
    assert as_doctor.get(f"{REVIEWS}/{review_id}").status_code == 404
    assert queue(as_doctor) == []
