"""The parent's side of the games' videos (SCREENING_SPEC §4.10): the optional yes, and the
two-step upload. The doctor's side is `GET /reviews/{id}/clips` in routers/reviews.py.

The bytes never pass through the API. The browser announces a clip, gets a presigned PUT for
exactly that size and type, sends it straight to the bucket, and then asks the API to confirm
it arrived. Only a confirmed clip is ever shown to a doctor.
"""

from fastapi import APIRouter, status

from app.core import clips
from app.core.clips import ClipTask
from app.core.config import get_settings
from app.core.deps import DbSession
from app.core.errors import ApiError
from app.core.screenings import CURRENT_CONSENT_VERSION, ScreeningWriter, require_editable
from app.models import Screening, ScreeningClip
from app.models.base import utcnow
from app.schemas.screenings import ClipUploadOut, ClipUploadRequest, VideoConsentRequest
from app.schemas.users import OkResponse
from app.storage import client as storage
from app.storage.client import ObjectStore, StorageError

router = APIRouter(tags=["screenings"])


@router.put("/screenings/{screening_id}/video-consent", operation_id="setVideoConsent")
def set_video_consent(
    body: VideoConsentRequest, writer: ScreeningWriter, db: DbSession
) -> OkResponse:
    """Yes is asked for separately from the main consent, before the games, and is never a
    default. No — at any point before sending — deletes every clip already uploaded."""
    screening = writer.screening
    require_editable(screening)
    if not body.allow:
        clips.delete_clips(db, screening)
        screening.video_consent_version = None
        screening.video_consent_at = None
        db.commit()
        return OkResponse()
    _store()
    # The version-3 consent told this parent picture and sound are never sent. They have to
    # see the version-4 text, which says they may choose to, before they can choose to.
    if screening.consent_version != CURRENT_CONSENT_VERSION:
        raise ApiError(409, "consent_outdated", detail={"version": CURRENT_CONSENT_VERSION})
    if body.version != clips.VIDEO_CONSENT_VERSION:
        raise ApiError(
            409, "video_consent_outdated", detail={"version": clips.VIDEO_CONSENT_VERSION}
        )
    if screening.video_consent_version != body.version:
        screening.video_consent_version = body.version
        screening.video_consent_at = utcnow()
        db.commit()
    return OkResponse()


@router.post(
    "/screenings/{screening_id}/tasks/{task}/clip",
    operation_id="startClipUpload",
    status_code=status.HTTP_201_CREATED,
)
def start_clip_upload(
    task: ClipTask, body: ClipUploadRequest, writer: ScreeningWriter, db: DbSession
) -> ClipUploadOut:
    """Step 1: announce the video of a game whose measurements were just uploaded. Any earlier
    video of that game is deleted first: one clip per game."""
    screening = writer.screening
    require_editable(screening)
    store = _store()
    if not clips.has_video_consent(screening):
        raise ApiError(409, "video_consent_required")
    row = next((t for t in screening.tasks if t.task == task), None)
    if row is None or row.payload_json is None:
        # The video goes with a game's measurements, never instead of them.
        raise ApiError(409, "task_not_uploaded")
    settings = get_settings()
    if body.size_bytes > settings.clip_max_bytes:
        raise ApiError(413, "clip_too_large", detail={"max_bytes": settings.clip_max_bytes})
    if body.duration_ms > settings.clip_max_seconds * 1000:
        raise ApiError(413, "clip_too_long", detail={"max_seconds": settings.clip_max_seconds})

    clips.delete_clips(db, screening, [task])
    db.flush()
    clip = ScreeningClip(
        task=task,
        object_key=clips.object_key(screening, task, body.content_type),
        content_type=body.content_type,
        size_bytes=body.size_bytes,
        duration_ms=body.duration_ms,
        offset_ms=body.offset_ms,
    )
    screening.clips.append(clip)
    db.commit()
    url, headers = store.upload_url(
        clip.object_key,
        content_type=clip.content_type,
        size=clip.size_bytes,
        expires=clips.UPLOAD_URL_SECONDS,
    )
    return ClipUploadOut(
        clip_id=clip.id, upload_url=url, headers=headers, expires_in=clips.UPLOAD_URL_SECONDS
    )


@router.post(
    "/screenings/{screening_id}/clips/{clip_id}/complete", operation_id="completeClipUpload"
)
def complete_clip_upload(clip_id: int, writer: ScreeningWriter, db: DbSession) -> OkResponse:
    """Step 2: the browser says the PUT succeeded; the API checks the bucket agrees."""
    screening = writer.screening
    require_editable(screening)
    store = _store()
    clip = _clip(screening, clip_id)
    if clip.uploaded_at is not None:
        return OkResponse()
    try:
        size = store.size(clip.object_key)
    except StorageError as error:
        raise ApiError(503, "storage_unavailable") from error
    if size is None:
        raise ApiError(409, "clip_not_uploaded")
    if size != clip.size_bytes:
        # The signed Content-Length makes this unreachable through the bucket; if it happens
        # anyway, the file is not the one that was announced and must not reach a doctor.
        clips.delete_clip(db, screening, clip)
        db.commit()
        raise ApiError(409, "clip_size_mismatch")
    clip.uploaded_at = utcnow()
    db.commit()
    return OkResponse()


def _store() -> ObjectStore:
    store = storage.get_store()
    if store is None:
        raise ApiError(409, "video_unavailable")
    return store


def _clip(screening: Screening, clip_id: int) -> ScreeningClip:
    clip = next((c for c in screening.clips if c.id == clip_id), None)
    if clip is None:
        raise ApiError(404, "not_found")
    return clip
