"""Videos of the games for the panel doctor (SCREENING_SPEC §4.10): which games are filmed, the
consent that allows it, and every way a clip is deleted.

The rule this module exists to keep: **a clip lives only while the parent's consent and the
review need it.** The object in the bucket is always deleted before its row, so a row is never
gone while its video is still there. If the bucket can't be reached the row goes anyway and the
failure is logged: the bucket's 90-day lifecycle rule (docs/DEPLOY.md) is the backstop, and a
parent's delete must never fail because of storage.
"""

import logging
import secrets
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Literal, get_args

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Screening, ScreeningClip, ScreeningStatus
from app.models.base import utcnow
from app.storage import client as storage
from app.storage.client import StorageError

logger = logging.getLogger(__name__)

# The games a doctor can usefully watch. The calibration and the setup check are not filmed:
# six seconds of a star, and a light/noise check, tell a clinician nothing.
ClipTask = Literal["rtn", "joint_attention", "imitation", "gaze_preference", "free_play"]
CLIP_TASKS: frozenset[str] = frozenset(get_args(ClipTask))

# The text of the video question lives in apps/web/messages (screening.video); its version is
# `VIDEO_CONSENT_VERSION` in lib/screening/rules.ts. A text change means a new version in both.
VIDEO_CONSENT_VERSION = "video-consent-1"

# What MediaRecorder produces: WebM on Chrome/Android/Firefox, MP4 on Safari.
CONTENT_TYPES = {"video/webm": "webm", "video/mp4": "mp4"}

# Upload and playback URLs are short-lived. A doctor who keeps the workspace open past this
# refetches the list (the web app does it before the URLs expire).
UPLOAD_URL_SECONDS = 15 * 60
PLAY_URL_SECONDS = 30 * 60
# A clip the browser announced but never finished uploading.
STALE_UPLOAD = timedelta(days=1)
# Matches the bucket's lifecycle rule: nothing is kept longer than this, reviewed or not.
MAX_AGE = timedelta(days=90)


def video_available() -> bool:
    return storage.get_store() is not None


def has_video_consent(screening: Screening) -> bool:
    return screening.video_consent_version is not None


def object_key(screening: Screening, task: str, content_type: str) -> str:
    """Unguessable, and carries no name: `screenings/42/rtn-9f86d081884c7d65.webm`."""
    extension = CONTENT_TYPES[content_type]
    return f"screenings/{screening.id}/{task}-{secrets.token_hex(8)}.{extension}"


def _delete_object(key: str) -> None:
    store = storage.get_store()
    if store is None:
        logger.warning("video storage is not configured; clip %s is left to the lifecycle", key)
        return
    try:
        store.delete(key)
    except StorageError as error:
        logger.error("could not delete clip %s (%s); the bucket's lifecycle rule will", key, error)


def delete_clip(db: Session, screening: Screening, clip: ScreeningClip) -> None:
    _delete_object(clip.object_key)
    screening.clips.remove(clip)
    db.delete(clip)


def delete_clips(db: Session, screening: Screening, tasks: Iterable[str] | None = None) -> None:
    """Every clip of this screening, or only those of `tasks`."""
    wanted = None if tasks is None else set(tasks)
    for clip in list(screening.clips):
        if wanted is None or clip.task in wanted:
            delete_clip(db, screening, clip)


def clip_for(screening: Screening, task: str) -> ScreeningClip | None:
    return next((c for c in screening.clips if c.task == task), None)


def uploaded_tasks(screening: Screening) -> set[str]:
    return {c.task for c in screening.clips if c.uploaded_at is not None}


def purge(db: Session, *, now: datetime | None = None) -> int:
    """Deletes every clip that is no longer allowed to exist. Run nightly (deploy/droplet)."""
    now = now or utcnow()
    retention = timedelta(days=get_settings().clip_retention_days)
    rows = db.scalars(
        select(ScreeningClip)
        .join(Screening, Screening.id == ScreeningClip.screening_id)
        .where(
            or_(
                # Announced and never finished.
                (ScreeningClip.uploaded_at.is_(None))
                & (ScreeningClip.created_at <= now - STALE_UPLOAD),
                # The doctor signed long enough ago.
                (Screening.status == ScreeningStatus.approved)
                & (Screening.approved_at <= now - retention),
                # Nothing outlives the bucket's own lifecycle rule.
                ScreeningClip.created_at <= now - MAX_AGE,
            )
        )
    ).all()
    for clip in rows:
        delete_clip(db, clip.screening, clip)
    db.commit()
    return len(rows)
