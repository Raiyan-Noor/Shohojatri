"""The limits every SMS-code flow shares: the reset (`password_reset.py`) and connecting a
number to AppLink (`subscribers.py`). Shared because each sends a message the subscriber pays
for to the same phone, so the per-number cap has to count both.
"""

import hashlib
from datetime import timedelta

from app.core import rate_limit
from app.core.config import get_settings

OTP_LIFETIME = timedelta(minutes=5)
# A repeat request inside this window returns the same challenge and sends nothing, so a retry
# loop or a double-tapped button costs neither quota nor the subscriber's money. After it, a
# genuine "I never got the code" resend is allowed and counts against the daily cap.
RESEND_COOLDOWN = timedelta(seconds=60)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def ip_limit() -> rate_limit.Limit:
    return rate_limit.Limit(
        "otp_request_ip", get_settings().otp_requests_per_ip, timedelta(hours=1)
    )


def phone_limit() -> rate_limit.Limit:
    return rate_limit.Limit(
        "otp_request_phone",
        get_settings().otp_daily_cap_per_phone,
        timedelta(hours=24),
        code="otp_daily_limit",
    )


def verify_ip_limit() -> rate_limit.Limit:
    settings = get_settings()
    # A legitimate user gets at most `otp_verify_attempts` guesses per code and at most
    # `otp_requests_per_ip` codes an hour, so their product is the honest ceiling.
    return rate_limit.Limit(
        "otp_verify_ip",
        settings.otp_requests_per_ip * settings.otp_verify_attempts,
        timedelta(hours=1),
    )
