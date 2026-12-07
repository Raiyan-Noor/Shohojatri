"""The only place that deals with LiveKit (COUNSELLING_SPEC §7.1).

There is no LiveKit SDK here: a join token is an HS256 JWT signed with the API secret, and a
webhook is checked by verifying the JWT LiveKit sends with it and the body hash it carries.
Both are a few lines of PyJWT, and they work the same against LiveKit Cloud and a self-hosted
server (phase C6) — only the three `LIVEKIT_*` settings change.
"""

import base64
import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import jwt

from app.core.config import get_settings
from app.models import CallSide

# What a participant may do: talk, show their camera, hear and see the other side. No screen
# share, no data channel, no recording or egress (§7.2).
_SOURCES = ["camera", "microphone"]
# Clock skew between LiveKit's servers and ours.
_LEEWAY_SECONDS = 60


class WebhookRejectedError(Exception):
    """Unsigned, forged, stale or tampered: refused without reading the body."""


@dataclass(frozen=True)
class JoinGrant:
    url: str
    token: str
    expires_at: datetime


def configured() -> bool:
    return get_settings().livekit_configured


def identity(side: CallSide) -> str:
    """Opaque inside a room that is itself random per booking: no user or child id (§7.2).
    LiveKit allows one participant per identity, so a room never holds more than the two."""
    return side.value


def join_token(
    room: str, side: CallSide, display_name: str, *, not_before: datetime, expires_at: datetime
) -> JoinGrant:
    settings = get_settings()
    claims = {
        "iss": settings.livekit_api_key,
        "sub": identity(side),
        "name": display_name,
        "nbf": int(not_before.timestamp()),
        "exp": int(expires_at.timestamp()),
        "video": {
            "room": room,
            "roomJoin": True,
            "canPublish": True,
            "canSubscribe": True,
            "canPublishData": False,
            "canPublishSources": _SOURCES,
            "canUpdateOwnMetadata": False,
        },
    }
    token = jwt.encode(claims, settings.livekit_api_secret, algorithm="HS256")
    return JoinGrant(url=settings.livekit_url, token=token, expires_at=expires_at)


def verify_webhook(body: bytes, authorization: str | None) -> dict[str, Any]:
    """The webhook's event, if LiveKit signed it for exactly this body. Raises otherwise."""
    if not authorization:
        raise WebhookRejectedError("no token")
    token = authorization.removeprefix("Bearer ").strip()
    settings = get_settings()
    try:
        claims = jwt.decode(
            token,
            settings.livekit_api_secret,
            algorithms=["HS256"],
            issuer=settings.livekit_api_key,
            leeway=_LEEWAY_SECONDS,
            options={"require": ["exp", "iss", "sha256"]},
        )
    except jwt.PyJWTError as exc:
        raise WebhookRejectedError(str(exc)) from exc
    expected = base64.b64encode(hashlib.sha256(body).digest()).decode()
    if not hmac.compare_digest(str(claims["sha256"]), expected):
        raise WebhookRejectedError("body hash mismatch")
    try:
        event = json.loads(body)
    except ValueError as exc:
        raise WebhookRejectedError("not JSON") from exc
    if not isinstance(event, dict):
        raise WebhookRejectedError("not an object")
    return event
