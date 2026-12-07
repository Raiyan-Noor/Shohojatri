"""Public settings the web app needs at runtime."""

from fastapi import APIRouter

from app.applink.client import caas_configured
from app.core import districts
from app.core.config import get_settings
from app.schemas.meta import ClientConfig

router = APIRouter(tags=["meta"])


@router.get("/districts", operation_id="listDistricts")
def list_districts() -> dict[str, list[str]]:
    """The 64 district codes by division, for the Settings picker and the campaign audience.

    Static reference data, so it needs no auth. The names are in the message catalogue under
    `districts.*` in both languages (CLAUDE.md §6).
    """
    return {division: list(codes) for division, codes in districts.BY_DIVISION.items()}


@router.get("/client-config", operation_id="getClientConfig")
def client_config() -> ClientConfig:
    settings = get_settings()
    # Both come from the same credentials today; they are separate fields because the two
    # features can be withdrawn independently (e.g. promotional SMS pending OPEN_QUESTIONS #23).
    configured = settings.applink_configured
    return ClientConfig(
        public_web_url=settings.public_web_url or None,
        otp_available=configured,
        sms_available=configured,
        caas_available=caas_configured(),
        counselling_available=settings.livekit_configured,
        counselling_region=settings.livekit_region or None,
    )
