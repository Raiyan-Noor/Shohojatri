from typing import Literal

from pydantic import BaseModel


class AppLinkAck(BaseModel):
    """What AppLink's callbacks expect back. Anything else and it retries.

    The exact shape is confirmed against dev.applink.com.bd/docs/sms when the app is approved;
    S1000 is their success code everywhere else in the API.
    """

    statusCode: Literal["S1000"] = "S1000"  # noqa: N815 - AppLink's own field name


class ClientConfig(BaseModel):
    # Base of share links and QR codes; null → the web app uses its own origin (development).
    public_web_url: str | None
    # Whether AppLink is configured. False → the login screen keeps the "contact the team"
    # help text instead of offering a reset by SMS, and campaigns are delivered in-app only.
    otp_available: bool = False
    sms_available: bool = False
