"""AppLink `statusCode` values → our error envelope (CLAUDE.md §5).

AppLink reports failures in the response **body**, not the HTTP status: a plain 200 can carry
`E1850`. `client.py` therefore reads `statusCode` and ignores the HTTP status, and this module
says what each code means to us.

The provider's code never reaches the client. It goes to the server log at the level below, so
a configuration fault (`E1313`, `E1303`) is loud and a user typing the wrong code is not.
"""

import logging
import re
from dataclasses import dataclass
from typing import Literal

from app.core.errors import ApiError

logger = logging.getLogger(__name__)

LogLevel = Literal["info", "warning", "error"]

SUCCESS = "S1000"
# CaaS OTP generation's expected answer: the OTP is on its way and nothing is charged yet.
PENDING = "P1003"


@dataclass(frozen=True)
class Meaning:
    http_status: int
    code: str
    log_level: LogLevel


# Anything unlisted: assume the service is broken rather than the user, and log loudly so an
# unrecognised code gets a name here instead of staying a mystery.
UNKNOWN = Meaning(503, "sms_unavailable", "error")

_MEANINGS: dict[str, Meaning] = {
    # The user's fault, and recoverable on screen.
    "E1850": Meaning(400, "otp_invalid", "info"),
    "E1851": Meaning(410, "otp_expired", "info"),
    # A reference we no longer recognise means the same thing to the user: start again.
    "E1855": Meaning(410, "otp_expired", "info"),
    # The number isn't on an operator this app is registered for. Normally caught locally by
    # `phone.is_banglalink` before any call, so reaching here is worth noticing.
    "E1301": Meaning(400, "otp_operator_unsupported", "warning"),
    # The number is subscribed, but we never learnt its AppLink id (core/subscribers.py), so
    # AppLink will not send it another subscription code. Texting STOP resets that.
    "E1351": Meaning(409, "sms_already_subscribed", "warning"),
    # On a masked-number application: the address is not a current subscriber's id. For an id
    # we stored, that means they unsubscribed since; the caller forgets it.
    "E1951": Meaning(409, "sms_not_connected", "warning"),
    # Our fault, and nothing the user can do.
    "E1313": Meaning(503, "sms_unavailable", "error"),  # credentials rejected
    "E1303": Meaning(503, "sms_unavailable", "error"),  # calling IP not provisioned
    "E1312": Meaning(503, "sms_unavailable", "error"),  # we omitted a required field
    "E1856": Meaning(503, "sms_unavailable", "error"),  # we sent something malformed
    # Transient, or us pushing too hard.
    "E1603": Meaning(503, "sms_unavailable", "warning"),
    "E1318": Meaning(503, "sms_unavailable", "warning"),  # per-second cap: pace the batch
    "E1319": Meaning(503, "sms_daily_cap_reached", "warning"),  # per-day cap: stop the batch
}


def is_success(status_code: str) -> bool:
    return status_code == SUCCESS


def meaning(status_code: str) -> Meaning:
    return _MEANINGS.get(status_code, UNKNOWN)


_LEVELS: dict[LogLevel, int] = {
    "info": logging.INFO,
    "warning": logging.WARNING,
    "error": logging.ERROR,
}


# Long digit runs in AppLink's own words could be a subscriber's number.
_DIGIT_RUN = re.compile(r"\d{7,}")


def log(status_code: str, operation: str, detail: object = None, **context: object) -> None:
    """Records a failure at the severity its cause deserves. Never logs a phone number.

    `detail` is AppLink's `statusDetail`. It is logged because a code that isn't in the
    published list (E1951 on a CaaS debit, 2026-12-11) means nothing without it.
    """
    found = meaning(status_code)
    if detail:
        context = {**context, "detail": _DIGIT_RUN.sub("<number>", str(detail))[:200]}
    logger.log(
        _LEVELS[found.log_level],
        "AppLink %s failed: %s -> %s %s",
        operation,
        status_code,
        found.http_status,
        context or "",
    )


def api_error(status_code: str) -> ApiError:
    """The ApiError to raise for a failed AppLink call. Carries no provider detail."""
    found = meaning(status_code)
    return ApiError(found.http_status, found.code)
