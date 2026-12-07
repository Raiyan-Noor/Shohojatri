from typing import Literal

from pydantic import BaseModel


class AppLinkAck(BaseModel):
    """What AppLink's callbacks expect back. Anything else and it retries.

    The shape every AppLink callback contract publishes (hSenid's Applink skill, 07-callbacks).
    """

    statusCode: Literal["S1000"] = "S1000"  # noqa: N815 - AppLink's own field name
    statusDetail: Literal["Success"] = "Success"  # noqa: N815


class ClientConfig(BaseModel):
    # Base of share links and QR codes; null → the web app uses its own origin (development).
    public_web_url: str | None
    # Whether AppLink is configured. False → the login screen keeps the "contact the team"
    # help text instead of offering a reset by SMS, and campaigns are delivered in-app only.
    otp_available: bool = False
    sms_available: bool = False
    # Whether mobile-balance payments (CaaS) are switched on (COMPANION_SPEC §18).
    caas_available: bool = False
    # Whether counselling sessions are offered (COUNSELLING_SPEC §7.1): LiveKit configured.
    counselling_available: bool = False
    # Where call audio and video travel, named on the consent screen (OPEN_QUESTIONS #36).
    counselling_region: str | None = None
