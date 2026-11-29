"""The only module that calls Banglalink AppLink (CLAUDE.md §5).

Three operations: request an OTP, verify one, send an SMS. Every call is a POST carrying
`applicationId` and the API key in the JSON body — AppLink uses no tokens and no Authorization
header, so these credentials must never reach the web app.

Without credentials the app still runs: callers get AppLinkNotConfiguredError and fall back,
exactly as `ai/llm.py` does without an OpenAI key.

Two rules that cost money if broken:

* **Failures arrive in the body, not the HTTP status.** A 200 can carry `E1850`. We read
  `statusCode` and ignore the HTTP status entirely.
* **Nothing is ever retried.** A retried `/otp/request` or `/sms/send` sends a second message,
  and on this app registration the *subscriber* is charged for it. A failed call raises and the
  caller decides.
"""

import logging
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import httpx

from app.applink import status
from app.core.config import get_settings

logger = logging.getLogger(__name__)


class AppLinkNotConfiguredError(Exception):
    """No AppLink credentials configured."""


class AppLinkError(Exception):
    """The call failed, timed out, or returned something unusable."""


class AppLinkStatusError(AppLinkError):
    """AppLink answered with a non-success `statusCode`."""

    def __init__(self, status_code: str, status_detail: str = "") -> None:
        super().__init__(status_code)
        self.status_code = status_code
        self.status_detail = status_detail


@dataclass(frozen=True)
class OtpRequest:
    reference_no: str


@dataclass(frozen=True)
class OtpVerify:
    # "INITIAL" or "REGISTERED". REGISTERED means the verification enrolled the subscriber in
    # AppLink's DCB subscription, which is how the OTP is charged (OPEN_QUESTIONS #22).
    subscription_status: str


@dataclass(frozen=True)
class SmsSend:
    reference_no: str


def is_configured() -> bool:
    settings = get_settings()
    return bool(settings.applink_application_id and settings.applink_password)


@lru_cache
def _client(base_url: str, timeout: float, proxy: str) -> httpx.Client:
    """One pooled client per configuration, so calls reuse connections.

    `proxy` routes outbound calls through a fixed IP, which AppLink's allowlist requires
    (docs/DEPLOY.md). Empty means direct.
    """
    return httpx.Client(
        base_url=base_url,
        timeout=timeout,
        proxy=proxy or None,
        headers={"Content-Type": "application/json;charset=utf-8"},
    )


def _post(path: str, operation: str, **payload: Any) -> dict[str, Any]:
    """POSTs with our credentials and returns the parsed body, or raises.

    Raises AppLinkNotConfiguredError, AppLinkError (transport or unusable body) or
    AppLinkStatusError (a real AppLink failure code).
    """
    settings = get_settings()
    if not is_configured():
        raise AppLinkNotConfiguredError
    body = {
        "applicationId": settings.applink_application_id,
        "password": settings.applink_password,
        **payload,
    }
    client = _client(
        settings.applink_base_url, settings.applink_timeout_seconds, settings.applink_proxy_url
    )
    try:
        response = client.post(path, json=body)
    except httpx.HTTPError as exc:
        # No retry: see the module docstring.
        logger.warning("AppLink %s unreachable: %s", operation, type(exc).__name__)
        raise AppLinkError(f"{operation}: {type(exc).__name__}") from exc

    try:
        parsed = response.json()
    except ValueError as exc:
        # The HTTP status is deliberately not trusted, so an unparseable body is all we have.
        logger.error(
            "AppLink %s returned a non-JSON body (HTTP %s)", operation, response.status_code
        )
        raise AppLinkError(f"{operation}: body was not JSON") from exc
    if not isinstance(parsed, dict):
        raise AppLinkError(f"{operation}: body was not an object")

    status_code = parsed.get("statusCode")
    if not isinstance(status_code, str) or not status_code:
        logger.error("AppLink %s returned no statusCode (HTTP %s)", operation, response.status_code)
        raise AppLinkError(f"{operation}: no statusCode in body")
    if not status.is_success(status_code):
        status.log(status_code, operation, reference_no=parsed.get("referenceNo"))
        raise AppLinkStatusError(status_code, str(parsed.get("statusDetail") or ""))
    return parsed


def _reference_no(parsed: dict[str, Any], operation: str) -> str:
    reference_no = parsed.get("referenceNo")
    if reference_no is None or not str(reference_no).strip():
        raise AppLinkError(f"{operation}: success without a referenceNo")
    return str(reference_no)


def request_otp(subscriber_id: str) -> OtpRequest:
    """Sends an OTP to `subscriber_id` (`tel:8801XXXXXXXXX`); the code lives 5 minutes.

    The returned referenceNo is what `verify_otp` needs. It is a capability, so it stays
    server-side: the browser only ever sees our own challenge token.
    """
    settings = get_settings()
    payload: dict[str, Any] = {"subscriberId": subscriber_id}
    if settings.applink_application_hash:
        # Lets Android's SMS Retriever autofill the code without SMS-read permission.
        payload["applicationHash"] = settings.applink_application_hash
    parsed = _post("/otp/request", "otp/request", **payload)
    return OtpRequest(reference_no=_reference_no(parsed, "otp/request"))


def verify_otp(reference_no: str, otp: str) -> OtpVerify:
    """Checks one code. A wrong code raises AppLinkStatusError("E1850"), an expired one E1851."""
    parsed = _post("/otp/verify", "otp/verify", referenceNo=reference_no, otp=otp)
    return OtpVerify(subscription_status=str(parsed.get("subscriptionStatus") or ""))


def send_sms(subscriber_id: str, message: str) -> SmsSend:
    """Sends one MT SMS. Caller checks consent and paces the sending; this just sends."""
    parsed = _post("/sms/send", "sms/send", subscriberId=subscriber_id, message=message)
    return SmsSend(reference_no=_reference_no(parsed, "sms/send"))
