"""Bangladeshi mobile numbers → AppLink's `subscriberId`, and which operator owns a number.

Pure functions, no I/O. Input is always an already-normalised `+8801XXXXXXXXX` from
`app.core.security.normalize_phone`, which handles Bangla digits, `+880`/`0`/bare forms and
punctuation. Don't re-parse user input here.
"""

from typing import Literal

Operator = Literal["grameenphone", "robi", "banglalink", "airtel", "teletalk"]

# Operator prefixes as allocated by BTRC, keyed on the two digits after the +880 country code
# (so "19" is the 019 range). A landline or malformed number simply misses the table.
_BY_PREFIX: dict[str, Operator] = {
    "13": "grameenphone",
    "17": "grameenphone",
    "14": "banglalink",
    "19": "banglalink",
    "15": "teletalk",
    "16": "airtel",
    "18": "robi",
}

# The AppLink app is registered for Banglalink only, so every other operator is unreachable
# through it. Checked locally, before any API call, so a non-Banglalink number costs nothing.
BANGLALINK: Operator = "banglalink"

_COUNTRY = "+880"
# +880 plus a ten-digit subscriber number beginning with 1.
_LENGTH = len(_COUNTRY) + 10


def operator(phone: str) -> Operator | None:
    """None when `phone` isn't a normalised Bangladeshi mobile number."""
    if not phone.startswith(_COUNTRY) or len(phone) != _LENGTH:
        return None
    return _BY_PREFIX.get(phone[len(_COUNTRY) : len(_COUNTRY) + 2])


def is_banglalink(phone: str) -> bool:
    return operator(phone) == BANGLALINK


def from_subscriber_id(subscriber_id: str) -> str | None:
    """`tel:8801912345678` → `+8801912345678`, or None if it isn't one of ours.

    AppLink's callbacks identify people this way; we match them to a user by hash.
    """
    digits = subscriber_id.strip().removeprefix("tel:").removeprefix("+")
    candidate = f"+{digits}"
    return candidate if operator(candidate) is not None else None


def redact(subscriber_id: str) -> str:
    """`tel:8801912345678` → `tel:88*********78`, for anything we store or log.

    Webhook payloads are kept for debugging, and CLAUDE.md §11 rules out holding real personal
    data in logs. The last two digits are enough for a human to recognise their own number.
    """
    digits = subscriber_id.strip().removeprefix("tel:").removeprefix("+")
    if not digits.isdigit() or len(digits) < 6:
        return "tel:<redacted>"
    return f"tel:{digits[:2]}{'*' * (len(digits) - 4)}{digits[-2:]}"


def to_subscriber_id(phone: str) -> str:
    """`+8801912345678` → `tel:8801912345678`, the format every AppLink call wants.

    Raises ValueError rather than guessing: a malformed subscriberId would still be a call
    against our quota, and on the OTP path it would charge somebody.
    """
    if operator(phone) is None:
        raise ValueError("not a normalised Bangladeshi mobile number")
    return f"tel:{phone.removeprefix('+')}"
