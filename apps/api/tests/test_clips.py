"""Videos of the games for the panel doctor (SCREENING_SPEC §4.10).

The bucket is an in-memory fake: what matters here is the contract around it — consent first,
one clip per game, only confirmed uploads reach a doctor, only the claiming doctor, and every
path that throws measurements away throws the video away too.
"""

from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clips
from app.models import Child, Role, Screening, ScreeningClip, User
from app.models.base import utcnow
from app.storage import client as storage
from tests.conftest import MakeChild, MakeUser
from tests.review_flow import approve, claim, open_review_id, panel_doctor, submit
from tests.test_screening_results import part_one, replay
from tests.test_screenings import CONSENT, CONSENT_V3, SCREENINGS, dob_months_ago, start

REVIEWS = "/api/v1/reviews"
VIDEO = {"allow": True, "version": clips.VIDEO_CONSENT_VERSION}
ClientFor = Callable[[str], TestClient]


class FakeStore:
    """Stands in for ObjectStore. `objects` is the bucket."""

    def __init__(self) -> None:
        self.objects: dict[str, int] = {}

    def upload_url(
        self, key: str, *, content_type: str, size: int, expires: int
    ) -> tuple[str, dict[str, str]]:
        return f"https://bucket.test/{key}?put&size={size}", {"Content-Type": content_type}

    def download_url(self, key: str, *, expires: int) -> str:
        return f"https://bucket.test/{key}?get"

    def size(self, key: str) -> int | None:
        return self.objects.get(key)

    def delete(self, key: str) -> None:
        self.objects.pop(key, None)

    def put(self, upload: dict[str, Any], size: int) -> None:
        """What the browser's PUT does."""
        key = upload["upload_url"].removeprefix("https://bucket.test/").split("?")[0]
        self.objects[key] = size


@pytest.fixture
def bucket(monkeypatch: pytest.MonkeyPatch) -> FakeStore:
    fake = FakeStore()
    monkeypatch.setattr(storage, "get_store", lambda: fake)
    return fake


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
def screening_id(as_parent: TestClient, child: Child) -> int:
    """Part 1 done and the name game's measurements uploaded."""
    screening_id = int(part_one(as_parent, child.id)["id"])
    assert replay(as_parent, screening_id, "rtn", "elevated").status_code == 200
    return screening_id


def allow_video(client: TestClient, screening_id: int) -> None:
    response = client.put(f"{SCREENINGS}/{screening_id}/video-consent", json=VIDEO)
    assert response.status_code == 200, response.text


def announce(client: TestClient, screening_id: int, task: str = "rtn", **body: Any) -> Any:
    payload = {
        "content_type": "video/webm",
        "size_bytes": 4000,
        "duration_ms": 60_000,
        "offset_ms": 120,
        **body,
    }
    return client.post(f"{SCREENINGS}/{screening_id}/tasks/{task}/clip", json=payload)


def send_clip(
    client: TestClient, bucket: FakeStore, screening_id: int, task: str = "rtn"
) -> dict[str, Any]:
    announced = announce(client, screening_id, task)
    assert announced.status_code == 201, announced.text
    upload = announced.json()
    bucket.put(upload, 4000)
    done = client.post(f"{SCREENINGS}/{screening_id}/clips/{upload['clip_id']}/complete")
    assert done.status_code == 200, done.text
    return upload


def task_out(client: TestClient, screening_id: int, task: str) -> dict[str, Any]:
    screening = client.get(f"{SCREENINGS}/{screening_id}").json()
    return next(t for t in screening["tasks"] if t["task"] == task)


# --- consent ----------------------------------------------------------------------------------


def test_without_a_bucket_there_is_no_video_to_offer(
    as_parent: TestClient, screening_id: int
) -> None:
    screening = as_parent.get(f"{SCREENINGS}/{screening_id}").json()
    assert screening["video_available"] is False
    assert screening["video_consent"] is False
    refused = as_parent.put(f"{SCREENINGS}/{screening_id}/video-consent", json=VIDEO)
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "video_unavailable"


def test_video_is_never_a_default(
    bucket: FakeStore, as_parent: TestClient, screening_id: int
) -> None:
    screening = as_parent.get(f"{SCREENINGS}/{screening_id}").json()
    assert screening["video_available"] is True
    assert screening["video_consent"] is False
    refused = announce(as_parent, screening_id)
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "video_consent_required"


def test_a_version_3_screening_cannot_say_yes_to_video(
    bucket: FakeStore, as_parent: TestClient, child: Child
) -> None:
    """Version 3 told the parent picture and sound are never sent. They must see the version-4
    text before they can choose otherwise."""
    screening = start(as_parent, child.id, consent=False)
    url = f"{SCREENINGS}/{screening['id']}"
    assert as_parent.post(f"{url}/consent", json={"version": CONSENT_V3}).status_code == 200
    refused = as_parent.put(f"{url}/video-consent", json=VIDEO)
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "consent_outdated"

    # Reading the current text again (the video card links to it) is what unlocks the choice,
    # and it is recorded as a new acceptance.
    before = as_parent.get(url).json()["consent_at"]
    reread = as_parent.post(f"{url}/consent", json={"version": CONSENT})
    assert reread.status_code == 200
    assert reread.json()["consent_version"] == CONSENT
    assert reread.json()["consent_at"] >= before
    assert as_parent.put(f"{url}/video-consent", json=VIDEO).status_code == 200


def test_a_version_3_screening_can_still_be_sent(
    as_parent: TestClient, child: Child, db: Session
) -> None:
    """Its promise — no video — is kept by never filming it, so the parent need not agree
    again before sending."""
    from tests.test_screening_results import calm
    from tests.test_screenings import answer

    screening = start(as_parent, child.id, consent=False)
    url = f"{SCREENINGS}/{screening['id']}"
    as_parent.post(f"{url}/consent", json={"version": CONSENT_V3})
    for item in screening["items"]:
        answer(as_parent, screening["id"], item["id"], calm(item))
    as_parent.post(f"{url}/questionnaire", json={})
    assert submit(as_parent, screening["id"])["status"] == "submitted"
    row = db.get(Screening, screening["id"])
    assert row is not None and row.review_consent_version == CONSENT_V3


def test_an_unknown_video_consent_text_is_refused(
    bucket: FakeStore, as_parent: TestClient, screening_id: int
) -> None:
    refused = as_parent.put(
        f"{SCREENINGS}/{screening_id}/video-consent",
        json={"allow": True, "version": "video-consent-0"},
    )
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "video_consent_outdated"


def test_saying_no_later_deletes_every_clip(
    bucket: FakeStore, as_parent: TestClient, screening_id: int, db: Session
) -> None:
    allow_video(as_parent, screening_id)
    send_clip(as_parent, bucket, screening_id)
    assert len(bucket.objects) == 1
    response = as_parent.put(f"{SCREENINGS}/{screening_id}/video-consent", json={"allow": False})
    assert response.status_code == 200
    assert bucket.objects == {}
    assert db.scalars(select(ScreeningClip)).all() == []
    assert as_parent.get(f"{SCREENINGS}/{screening_id}").json()["video_consent"] is False


# --- upload -----------------------------------------------------------------------------------


def test_a_clip_reaches_the_screening_once_the_bucket_has_it(
    bucket: FakeStore, as_parent: TestClient, screening_id: int
) -> None:
    allow_video(as_parent, screening_id)
    announced = announce(as_parent, screening_id)
    assert announced.status_code == 201
    upload = announced.json()
    assert upload["headers"] == {"Content-Type": "video/webm"}
    assert upload["upload_url"].startswith("https://bucket.test/screenings/")
    assert task_out(as_parent, screening_id, "rtn")["clip"] is False

    early = as_parent.post(f"{SCREENINGS}/{screening_id}/clips/{upload['clip_id']}/complete")
    assert early.status_code == 409
    assert early.json()["error"]["code"] == "clip_not_uploaded"

    bucket.put(upload, 4000)
    done = as_parent.post(f"{SCREENINGS}/{screening_id}/clips/{upload['clip_id']}/complete")
    assert done.status_code == 200
    assert task_out(as_parent, screening_id, "rtn")["clip"] is True


def test_a_file_of_the_wrong_size_is_deleted_not_kept(
    bucket: FakeStore, as_parent: TestClient, screening_id: int
) -> None:
    allow_video(as_parent, screening_id)
    upload = announce(as_parent, screening_id).json()
    bucket.put(upload, 999_999)
    refused = as_parent.post(f"{SCREENINGS}/{screening_id}/clips/{upload['clip_id']}/complete")
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "clip_size_mismatch"
    assert bucket.objects == {}


def test_a_video_goes_with_measurements_never_instead_of_them(
    bucket: FakeStore, as_parent: TestClient, screening_id: int
) -> None:
    allow_video(as_parent, screening_id)
    refused = announce(as_parent, screening_id, task="imitation")
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "task_not_uploaded"


def test_the_calibration_is_never_filmed(
    bucket: FakeStore, as_parent: TestClient, screening_id: int
) -> None:
    allow_video(as_parent, screening_id)
    assert announce(as_parent, screening_id, task="calibration").status_code == 422


@pytest.mark.parametrize(
    ("body", "code"),
    [({"size_bytes": 50_000_000}, "clip_too_large"), ({"duration_ms": 999_000}, "clip_too_long")],
)
def test_oversized_clips_are_refused_before_any_upload(
    bucket: FakeStore, as_parent: TestClient, screening_id: int, body: dict[str, int], code: str
) -> None:
    allow_video(as_parent, screening_id)
    refused = announce(as_parent, screening_id, **body)
    assert refused.status_code == 413
    assert refused.json()["error"]["code"] == code


def test_one_clip_per_game(bucket: FakeStore, as_parent: TestClient, screening_id: int) -> None:
    allow_video(as_parent, screening_id)
    first = send_clip(as_parent, bucket, screening_id)
    second = send_clip(as_parent, bucket, screening_id)
    # A fresh key each time (SQLite may reuse the row id), and only the newer one is kept.
    assert first["upload_url"] != second["upload_url"]
    assert list(bucket.objects) == [second["upload_url"].split("?")[0].split(".test/")[1]]


def test_playing_a_game_again_or_skipping_it_deletes_its_video(
    bucket: FakeStore, as_parent: TestClient, screening_id: int
) -> None:
    allow_video(as_parent, screening_id)
    send_clip(as_parent, bucket, screening_id)
    assert replay(as_parent, screening_id, "rtn", "typical").status_code == 200
    assert bucket.objects == {}
    assert task_out(as_parent, screening_id, "rtn")["clip"] is False

    send_clip(as_parent, bucket, screening_id)
    assert as_parent.post(f"{SCREENINGS}/{screening_id}/tasks/rtn/skip").status_code == 200
    assert bucket.objects == {}


def test_deleting_the_screening_deletes_its_videos(
    bucket: FakeStore, as_parent: TestClient, screening_id: int
) -> None:
    allow_video(as_parent, screening_id)
    send_clip(as_parent, bucket, screening_id)
    assert as_parent.delete(f"{SCREENINGS}/{screening_id}").status_code == 200
    assert bucket.objects == {}


def test_an_unfinished_upload_never_reaches_the_doctor(
    bucket: FakeStore, as_parent: TestClient, screening_id: int, db: Session
) -> None:
    allow_video(as_parent, screening_id)
    upload = announce(as_parent, screening_id).json()
    bucket.put(upload, 4000)  # the PUT landed, but the tab closed before "complete"
    submit(as_parent, screening_id)
    assert bucket.objects == {}
    assert db.scalars(select(ScreeningClip)).all() == []


def test_nothing_can_be_added_after_sending(
    bucket: FakeStore, as_parent: TestClient, screening_id: int
) -> None:
    allow_video(as_parent, screening_id)
    submit(as_parent, screening_id)
    assert announce(as_parent, screening_id).status_code == 409


def test_another_parent_cannot_upload_to_this_screening(
    bucket: FakeStore,
    as_parent: TestClient,
    screening_id: int,
    make_user: MakeUser,
    client_for: ClientFor,
) -> None:
    allow_video(as_parent, screening_id)
    make_user(Role.parent, email="other@test.bd")
    other = client_for("other@test.bd")
    assert announce(other, screening_id).status_code == 404
    assert other.put(f"{SCREENINGS}/{screening_id}/video-consent", json=VIDEO).status_code == 404


# --- the doctor -------------------------------------------------------------------------------


@pytest.fixture
def as_doctor(db: Session, make_user: MakeUser, client_for: ClientFor) -> TestClient:
    panel_doctor(db, make_user)
    return client_for("panel@test.bd")


def test_the_claiming_doctor_gets_playable_clips_with_chapters(
    bucket: FakeStore,
    as_parent: TestClient,
    as_doctor: TestClient,
    screening_id: int,
    db: Session,
) -> None:
    allow_video(as_parent, screening_id)
    send_clip(as_parent, bucket, screening_id)
    submit(as_parent, screening_id)
    review_id = open_review_id(db, screening_id)
    claim(as_doctor, review_id)

    out = as_doctor.get(f"{REVIEWS}/{review_id}/clips").json()
    assert out["video_consent"] is True and out["expires_at"]
    [clip] = out["clips"]
    assert clip["task"] == "rtn"
    assert clip["url"].endswith("?get")
    # The name game's calls, on the video's clock: marker time minus the 120 ms offset.
    screening = db.get(Screening, screening_id)
    assert screening is not None
    markers = next(t for t in screening.tasks if t.task == "rtn").payload_json["markers"]  # type: ignore[index]
    prompts = [m for m in markers if m["type"] == "prompt"]
    calls = [c for c in clip["chapters"] if c["type"] == "prompt"]
    assert len(calls) == len(prompts) > 0
    assert calls[0]["at"] == round(max(0, prompts[0]["t"] - 120) / 1000, 1)
    assert calls[0]["trial"] == prompts[0]["trial"]


def test_measurements_only_says_so(
    bucket: FakeStore,
    as_parent: TestClient,
    as_doctor: TestClient,
    screening_id: int,
    db: Session,
) -> None:
    submit(as_parent, screening_id)
    review_id = open_review_id(db, screening_id)
    claim(as_doctor, review_id)
    out = as_doctor.get(f"{REVIEWS}/{review_id}/clips").json()
    assert out == {"video_consent": False, "expires_at": None, "clips": []}


def test_a_retake_deletes_only_the_flagged_games_videos(
    bucket: FakeStore,
    as_parent: TestClient,
    as_doctor: TestClient,
    screening_id: int,
    db: Session,
) -> None:
    assert replay(as_parent, screening_id, "imitation", "typical").status_code == 200
    allow_video(as_parent, screening_id)
    send_clip(as_parent, bucket, screening_id, "rtn")
    send_clip(as_parent, bucket, screening_id, "imitation")
    submit(as_parent, screening_id)
    review_id = open_review_id(db, screening_id)
    claim(as_doctor, review_id)
    retake = as_doctor.post(
        f"{REVIEWS}/{review_id}/retake",
        json={"tasks": ["rtn"], "reason": "The child was out of the picture for every call."},
    )
    assert retake.status_code == 200, retake.text
    assert as_parent.post(f"{SCREENINGS}/{screening_id}/retake").status_code == 200
    assert [key.split("/")[-1].split("-")[0] for key in bucket.objects] == ["imitation"]


# --- purge ------------------------------------------------------------------------------------


def test_purge_keeps_what_is_still_needed_and_deletes_the_rest(
    bucket: FakeStore,
    as_parent: TestClient,
    as_doctor: TestClient,
    screening_id: int,
    db: Session,
) -> None:
    allow_video(as_parent, screening_id)
    send_clip(as_parent, bucket, screening_id)
    submit(as_parent, screening_id)
    review_id = open_review_id(db, screening_id)
    claim(as_doctor, review_id)
    approve(as_doctor, review_id)
    db.expire_all()

    # Signed today: kept for the retention window.
    assert clips.purge(db) == 0
    assert len(bucket.objects) == 1
    # Thirty-one days later: gone.
    assert clips.purge(db, now=utcnow() + timedelta(days=31)) == 1
    assert bucket.objects == {}


def test_purge_sweeps_abandoned_uploads_and_anything_past_the_hard_cap(
    bucket: FakeStore, as_parent: TestClient, screening_id: int, db: Session
) -> None:
    allow_video(as_parent, screening_id)
    announce(as_parent, screening_id)  # never completed
    db.expire_all()
    assert clips.purge(db) == 0
    assert clips.purge(db, now=utcnow() + timedelta(days=2)) == 1

    send_clip(as_parent, bucket, screening_id)
    db.expire_all()
    # Never reviewed, but nothing outlives the bucket's 90-day lifecycle rule.
    assert clips.purge(db, now=utcnow() + timedelta(days=89)) == 0
    assert clips.purge(db, now=utcnow() + timedelta(days=91)) == 1
    assert bucket.objects == {}
