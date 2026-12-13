"""The only module that calls Banglalink AppLink (CLAUDE.md §5).

Five operations: request an OTP and verify it, send an SMS, and the two halves of a CaaS
mobile-account charge (debit, which only sends an OTP; verify, which moves the money).

AppLink's OTP is a *subscription* OTP: verifying it registers the number with the app (৳1.39 a
day on ShohoBD) and answers with the subscriber's AppLink id. ShohoBD is a masked-number
application, so that id is an opaque `tel:<id>`, and it is the only address SMS and CaaS accept
for the subscriber (a plain number gets E1951). `core/subscribers.py` keeps it per user.

Every call is a POST carrying `applicationId` and the API key in the JSON body — AppLink uses
no tokens and no Authorization header, so these credentials must never reach the web app.

Without credentials the app still runs: callers get AppLinkNotConfiguredError and fall back,
exactly as `ai/llm.py` does without an OpenAI key.

Two rules that cost money if broken:

* **Failures arrive in the body, not the HTTP status.** A 200 can carry `E1343`. We read
  `statusCode` and ignore the HTTP status entirely.
* **Nothing is ever retried.** A retried `/otp/request`, `/sms/send` or `/caas/direct/debit`
  sends a second message, and on this app registration the *subscriber* is charged for it. A
  failed call raises and the caller decides.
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
    # "REGISTERED" once the code enrolled the subscriber in the app's subscription.
    subscription_status: str
    # The subscriber's AppLink address: opaque on a masked-number application. Empty if
    # AppLink left it out, which the caller must treat as "not learnt", never as an address.
    subscriber_id: str


@dataclass(frozen=True)
class SmsSend:
    # AppLink's `requestId`: what support traces on and what the delivery report carries back.
    request_id: str


@dataclass(frozen=True)
class CaasDebit:
    # The `referenceNo` that `caas_verify` needs. A capability: it never leaves the server.
    # None when AppLink charged without an OTP (S1000 with no correlator, see caas_debit).
    request_correlator: str | None
    # AppLink's own transaction id, for support.
    internal_trx_id: str


def is_configured() -> bool:
    settings = get_settings()
    return bool(settings.applink_application_id and settings.applink_password)


def caas_configured() -> bool:
    """CaaS is provisioned per app: calling it unprovisioned is E1309, so it is switched on
    separately, and only on top of working credentials."""
    return is_configured() and get_settings().applink_caas_enabled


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


def _post(
    path: str, operation: str, accept: frozenset[str] = frozenset({status.SUCCESS}), **payload: Any
) -> dict[str, Any]:
    """POSTs with our credentials and returns the parsed body, or raises.

    `accept` is the set of codes that count as this call working: S1000 everywhere except CaaS
    OTP generation, whose expected answer is P1003 (pending).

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
    if status_code not in accept:
        status.log(
            status_code,
            operation,
            parsed.get("statusDetail"),
            reference_no=parsed.get("referenceNo"),
        )
        raise AppLinkStatusError(status_code, str(parsed.get("statusDetail") or ""))
    return parsed


def _reference_no(parsed: dict[str, Any], operation: str) -> str:
    reference_no = parsed.get("referenceNo")
    if reference_no is None or not str(reference_no).strip():
        raise AppLinkError(f"{operation}: success without a referenceNo")
    return str(reference_no)


def request_otp(subscriber_id: str) -> OtpRequest:
    """Sends AppLink's OTP to `subscriber_id`; the code lives 5 minutes.

    Takes a plain `tel:8801…` even on a masked-number application. Refused with E1351 for a
    number that is already subscribed. The referenceNo is a capability: it stays server-side.
    """
    parsed = _post("/otp/request", "otp/request", subscriberId=subscriber_id)
    return OtpRequest(reference_no=_reference_no(parsed, "otp/request"))


def verify_otp(reference_no: str, otp: str) -> OtpVerify:
    """Checks one code. A wrong code raises AppLinkStatusError("E1850"), an expired one E1851."""
    parsed = _post("/otp/verify", "otp/verify", referenceNo=reference_no, otp=otp)
    return OtpVerify(
        subscription_status=str(parsed.get("subscriptionStatus") or ""),
        subscriber_id=str(parsed.get("subscriberId") or "").strip(),
    )


def send_sms(subscriber_id: str, message: str) -> SmsSend:
    """Sends one MT SMS. Caller checks consent and paces the sending; this just sends.

    Unlike the other calls, SMS Send takes an *array* `destinationAddresses` and a `version`,
    and answers with a `requestId` plus one `destinationResponses` entry per address. A
    top-level S1000 can still carry a failed entry, so our one recipient's entry decides the
    outcome.
    """
    parsed = _post(
        "/sms/send",
        "sms/send",
        version="1.0",
        destinationAddresses=[subscriber_id],
        message=message,
        # Asks for the report that moves the campaign row to delivered/undelivered.
        deliveryStatusRequest="1",
    )
    entries = parsed.get("destinationResponses")
    entry = entries[0] if isinstance(entries, list) and entries else None
    if isinstance(entry, dict):
        entry_code = entry.get("statusCode")
        if isinstance(entry_code, str) and entry_code and not status.is_success(entry_code):
            status.log(
                entry_code,
                "sms/send",
                entry.get("statusDetail"),
                reference_no=parsed.get("requestId"),
            )
            raise AppLinkStatusError(entry_code, str(entry.get("statusDetail") or ""))
    request_id = parsed.get("requestId")
    if request_id is None or not str(request_id).strip():
        # The message has gone, so the caller must not resend; without the id we just cannot
        # match its delivery report.
        logger.warning("AppLink sms/send succeeded without a requestId")
        return SmsSend(request_id="")
    return SmsSend(request_id=str(request_id))


def caas_debit(external_trx_id: str, subscriber_id: str, amount: str) -> CaasDebit:
    """Step one of a mobile-account charge. Usually **this charges nothing**: AppLink reserves
    the amount and texts the subscriber an OTP, answering P1003 with a requestCorrelator.

    But a number already subscribed to our application is charged at once, with no OTP:
    AppLink answers S1000 without a correlator (seen live on ShohoBD, 2026-12-13). The charge is
    then submitted, and settled like any other by the charging notification.

    `external_trx_id` must already be saved by the caller, so a timeout here can be reconciled
    from the charging notification instead of tempting anyone to start a second charge.
    """
    parsed = _post(
        "/caas/direct/debit",
        "caas/direct/debit",
        accept=frozenset({status.PENDING, status.SUCCESS}),
        externalTrxId=external_trx_id,
        amount=amount,
        paymentInstrumentName="Mobile Account",
        subscriberId=subscriber_id,
        Currency="BDT",  # capital C, exactly as published
    )
    echoed = parsed.get("externalTrxId")
    if echoed is not None and str(echoed) != external_trx_id:
        raise AppLinkError("caas/direct/debit: echoed a different externalTrxId")
    correlator = parsed.get("requestCorrelator")
    if correlator is None or not str(correlator).strip():
        if parsed.get("statusCode") == status.SUCCESS:
            return CaasDebit(
                request_correlator=None,
                internal_trx_id=str(parsed.get("internalTrxId") or ""),
            )
        raise AppLinkError("caas/direct/debit: pending without a requestCorrelator")
    return CaasDebit(
        request_correlator=str(correlator),
        internal_trx_id=str(parsed.get("internalTrxId") or ""),
    )


def caas_verify(request_correlator: str, otp: str, subscriber_id: str) -> None:
    """Step two: the subscriber's code. On S1000 the charge is *submitted*; it is settled only
    by the charging notification. A wrong code raises AppLinkStatusError("E1850") and may be
    retried against the same correlator — never by starting a new debit."""
    _post(
        "/caas/otp/verify",
        "caas/otp/verify",
        # Named referenceNo here, but it is the debit's requestCorrelator (E1855 otherwise).
        referenceNo=request_correlator,
        otp=otp,
        sourceAddress=subscriber_id,
    )
