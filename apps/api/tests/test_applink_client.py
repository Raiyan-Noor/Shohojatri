"""The Banglalink AppLink integration (app/applink/).

No test here reaches the network: `mock_applink` swaps the pooled httpx client for a
MockTransport. conftest leaves the credentials empty, so a test that forgets to configure them
gets AppLinkNotConfiguredError rather than a real call.
"""

import json
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest

from app.applink import client as applink
from app.applink import phone, status, text
from app.core.config import get_settings

Handler = Callable[[httpx.Request], httpx.Response]

# --- phone numbers --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("number", "expected"),
    [
        ("+8801912345678", "banglalink"),
        ("+8801412345678", "banglalink"),
        ("+8801712345678", "grameenphone"),
        ("+8801312345678", "grameenphone"),
        ("+8801812345678", "robi"),
        ("+8801612345678", "airtel"),
        ("+8801512345678", "teletalk"),
        ("+8802912345678", None),  # landline range
        ("+880191234567", None),  # too short
        ("+88019123456789", None),  # too long
        ("01912345678", None),  # not normalised
        ("8801912345678", None),  # no +
        ("", None),
    ],
)
def test_operator(number: str, expected: str | None) -> None:
    assert phone.operator(number) == expected


def test_is_banglalink_only_for_019_and_014() -> None:
    assert phone.is_banglalink("+8801912345678")
    assert phone.is_banglalink("+8801412345678")
    # The app is registered for Banglalink alone, so everyone else must be refused locally,
    # before a call that would cost quota and return E1301.
    assert not phone.is_banglalink("+8801712345678")
    assert not phone.is_banglalink("+8801812345678")


def test_to_subscriber_id() -> None:
    assert phone.to_subscriber_id("+8801912345678") == "tel:8801912345678"


@pytest.mark.parametrize("bad", ["01912345678", "+880191234567", "", "+15551234567"])
def test_to_subscriber_id_refuses_unnormalised(bad: str) -> None:
    # Guessing here would send an OTP to the wrong number and charge whoever owns it.
    with pytest.raises(ValueError, match="normalised"):
        phone.to_subscriber_id(bad)


# --- message length -------------------------------------------------------------------------

BANGLA = "আ"
EURO = "€"
BACKSLASH = "\\"
EMOJI = "😀"


@pytest.mark.parametrize(
    ("message", "encoding", "length", "segments"),
    [
        ("", "gsm7", 0, 1),
        ("hello", "gsm7", 5, 1),
        ("a" * 160, "gsm7", 160, 1),
        ("a" * 161, "gsm7", 161, 2),
        ("a" * 306, "gsm7", 306, 2),
        ("a" * 307, "gsm7", 307, 3),
        # Escape-table characters cost two septets each.
        ("[", "gsm7", 2, 1),
        (BACKSLASH, "gsm7", 2, 1),
        (EURO, "gsm7", 2, 1),
        ("a" * 159 + "[", "gsm7", 161, 2),
        # Bangla is UCS-2, so a segment holds 70 characters and not 160.
        (BANGLA * 3, "ucs2", 3, 1),
        (BANGLA * 70, "ucs2", 70, 1),
        (BANGLA * 71, "ucs2", 71, 2),
        (BANGLA * 134, "ucs2", 134, 2),
        (BANGLA * 135, "ucs2", 135, 3),
        # One Latin character in a Bangla message does not buy back GSM-7.
        (BANGLA * 69 + "a", "ucs2", 70, 1),
        # A surrogate pair occupies the two UTF-16 units it costs on the wire.
        (EMOJI, "ucs2", 2, 1),
    ],
)
def test_message_length(message: str, encoding: str, length: int, segments: int) -> None:
    assert text.encoding(message) == encoding
    assert text.length(message) == length
    assert text.segments(message) == segments


def test_bangla_costs_more_than_english_for_the_same_words() -> None:
    """The reason the admin composer counts segments per language (CLAUDE.md §6)."""
    english = "Your child's screening camp is on Friday at the community clinic."
    bangla = "আপনার শিশুর স্ক্রিনিং ক্যাম্প শুক্রবার কমিউনিটি ক্লিনিকে হবে।"
    assert text.segments(english) == 1
    assert text.segments(bangla) == 1
    # But at a length English still fits in one SMS, Bangla already needs three.
    assert text.segments(english * 2) == 1
    assert text.segments(bangla * 2) == 2


# --- status codes ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status_code", "http_status", "code", "log_level"),
    [
        ("E1850", 400, "otp_invalid", "info"),
        ("E1851", 410, "otp_expired", "info"),
        ("E1855", 410, "otp_expired", "info"),
        ("E1301", 400, "otp_operator_unsupported", "warning"),
        ("E1313", 503, "sms_unavailable", "error"),
        ("E1303", 503, "sms_unavailable", "error"),
        ("E1312", 503, "sms_unavailable", "error"),
        ("E1856", 503, "sms_unavailable", "error"),
        ("E1603", 503, "sms_unavailable", "warning"),
        ("E1318", 503, "sms_unavailable", "warning"),
        ("E1319", 503, "sms_daily_cap_reached", "warning"),
        # Anything we have never seen is treated as the service being broken, loudly.
        ("E9999", 503, "sms_unavailable", "error"),
        ("", 503, "sms_unavailable", "error"),
    ],
)
def test_status_meaning(status_code: str, http_status: int, code: str, log_level: str) -> None:
    meaning = status.meaning(status_code)
    assert (meaning.http_status, meaning.code, meaning.log_level) == (http_status, code, log_level)
    error = status.api_error(status_code)
    assert (error.status_code, error.code) == (http_status, code)
    assert error.message_key == f"errors.{code}"


def test_only_s1000_is_success() -> None:
    assert status.is_success("S1000")
    assert not status.is_success("E1850")
    assert not status.is_success("s1000")


def test_api_error_never_leaks_the_provider_code() -> None:
    """The frontend translates our codes; AppLink's mean nothing to a parent in Dhaka."""
    error = status.api_error("E1303")
    assert "E1303" not in error.code
    assert "E1303" not in error.message_key
    assert error.detail == {}


# --- the client -----------------------------------------------------------------------------

APP_ID = "APP_000375"
API_KEY = "test-api-key"


@pytest.fixture
def configured(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    settings = get_settings()
    monkeypatch.setattr(settings, "applink_application_id", APP_ID)
    monkeypatch.setattr(settings, "applink_password", API_KEY)
    monkeypatch.setattr(settings, "applink_application_hash", "")
    yield


@pytest.fixture
def mock_applink(monkeypatch: pytest.MonkeyPatch) -> Callable[[Handler], list[httpx.Request]]:
    """Installs `handler` as AppLink and returns the list of requests it receives."""

    def install(handler: Handler) -> list[httpx.Request]:
        seen: list[httpx.Request] = []

        def capture(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return handler(request)

        client = httpx.Client(
            transport=httpx.MockTransport(capture),
            base_url="https://applink.test",
            headers={"Content-Type": "application/json;charset=utf-8"},
        )
        monkeypatch.setattr(applink, "_client", lambda *_args, **_kwargs: client)
        return seen

    return install


def ok(**body: Any) -> Handler:
    return lambda _request: httpx.Response(200, json={"statusCode": "S1000", **body})


def test_request_otp_sends_credentials_in_the_body(
    configured: None, mock_applink: Callable[[Handler], list[httpx.Request]]
) -> None:
    seen = mock_applink(ok(referenceNo="REF123"))

    result = applink.request_otp("tel:8801912345678")

    assert result.reference_no == "REF123"
    assert len(seen) == 1
    request = seen[0]
    assert request.url.path == "/otp/request"
    assert request.method == "POST"
    body = json.loads(request.content)
    # AppLink has no tokens: the credentials travel in the body on every call.
    assert body == {
        "applicationId": APP_ID,
        "password": API_KEY,
        "subscriberId": "tel:8801912345678",
    }
    assert request.headers["content-type"] == "application/json;charset=utf-8"
    assert "authorization" not in request.headers


def test_application_hash_is_sent_only_when_configured(
    configured: None,
    monkeypatch: pytest.MonkeyPatch,
    mock_applink: Callable[[Handler], list[httpx.Request]],
) -> None:
    seen = mock_applink(ok(referenceNo="REF123"))
    applink.request_otp("tel:8801912345678")
    assert "applicationHash" not in json.loads(seen[0].content)

    monkeypatch.setattr(get_settings(), "applink_application_hash", "hash-abc")
    seen = mock_applink(ok(referenceNo="REF123"))
    applink.request_otp("tel:8801912345678")
    assert json.loads(seen[0].content)["applicationHash"] == "hash-abc"


def test_status_code_in_the_body_beats_http_200(
    configured: None, mock_applink: Callable[[Handler], list[httpx.Request]]
) -> None:
    """A wrong OTP arrives as HTTP 200 with E1850 in the body."""
    mock_applink(
        lambda _r: httpx.Response(200, json={"statusCode": "E1850", "statusDetail": "Invalid OTP"})
    )

    with pytest.raises(applink.AppLinkStatusError) as raised:
        applink.verify_otp("REF123", "123456")

    assert raised.value.status_code == "E1850"
    assert raised.value.status_detail == "Invalid OTP"


def test_a_failure_logs_applinks_detail_without_a_number(
    configured: None,
    mock_applink: Callable[[Handler], list[httpx.Request]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An unpublished code is useless without AppLink's words; a number in them is masked."""
    mock_applink(
        lambda _r: httpx.Response(
            200, json={"statusCode": "E1951", "statusDetail": "Charging failed for 8801912345678"}
        )
    )

    with caplog.at_level("INFO"), pytest.raises(applink.AppLinkStatusError):
        applink.request_otp("tel:8801912345678")

    logged = caplog.text
    assert "E1951" in logged
    assert "Charging failed for <number>" in logged
    assert "1912345678" not in logged


def test_success_in_the_body_beats_an_http_error_status(
    configured: None, mock_applink: Callable[[Handler], list[httpx.Request]]
) -> None:
    """The HTTP status is not trusted in either direction — only `statusCode` decides."""
    mock_applink(lambda _r: httpx.Response(500, json={"statusCode": "S1000", "referenceNo": "R9"}))

    assert applink.request_otp("tel:8801912345678").reference_no == "R9"


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, content=b"<html>gateway error</html>"),
        httpx.Response(500, content=b"not json at all"),
        httpx.Response(200, json=["unexpected", "list"]),
        httpx.Response(200, json={"version": "1.0"}),  # no statusCode
        httpx.Response(200, json={"statusCode": ""}),
        httpx.Response(200, json={"statusCode": 1000}),  # not a string
    ],
)
def test_unusable_body_is_an_applink_error(
    configured: None,
    mock_applink: Callable[[Handler], list[httpx.Request]],
    response: httpx.Response,
) -> None:
    mock_applink(lambda _r: response)

    with pytest.raises(applink.AppLinkError):
        applink.request_otp("tel:8801912345678")


def test_success_without_a_reference_no_is_an_error(
    configured: None, mock_applink: Callable[[Handler], list[httpx.Request]]
) -> None:
    # Without a referenceNo there is nothing to verify against later, so treat it as a failure
    # rather than storing a challenge that can never succeed.
    mock_applink(ok())

    with pytest.raises(applink.AppLinkError, match="referenceNo"):
        applink.request_otp("tel:8801912345678")


def test_a_timeout_is_not_retried(
    configured: None, mock_applink: Callable[[Handler], list[httpx.Request]]
) -> None:
    """A retry would send a second SMS, which the subscriber pays for."""

    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("too slow", request=request)

    seen = mock_applink(timeout)

    with pytest.raises(applink.AppLinkError):
        applink.send_sms("tel:8801912345678", "hello")

    assert len(seen) == 1


def test_not_configured_makes_no_call(
    mock_applink: Callable[[Handler], list[httpx.Request]],
) -> None:
    """conftest leaves the credentials empty, mirroring a deploy without AppLink."""
    seen = mock_applink(ok(referenceNo="REF123"))
    assert not applink.is_configured()

    with pytest.raises(applink.AppLinkNotConfiguredError):
        applink.request_otp("tel:8801912345678")

    assert seen == []


def test_is_configured_needs_both_halves(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "applink_application_id", APP_ID)
    monkeypatch.setattr(settings, "applink_password", "")
    assert not applink.is_configured()
    monkeypatch.setattr(settings, "applink_password", API_KEY)
    assert applink.is_configured()


def test_verify_otp_reports_the_subscription_status(
    configured: None, mock_applink: Callable[[Handler], list[httpx.Request]]
) -> None:
    seen = mock_applink(ok(subscriptionStatus="REGISTERED", subscriberId="tel:8801912345678"))

    result = applink.verify_otp("REF123", "123456")

    assert result.subscription_status == "REGISTERED"
    body = json.loads(seen[0].content)
    assert body["referenceNo"] == "REF123"
    assert body["otp"] == "123456"
    assert seen[0].url.path == "/otp/verify"


def _sms_ok(entry_code: str = "S1000") -> Handler:
    """AppLink's published SMS Send response (hSenid Applink skill, sms-send)."""
    return ok(
        version="1.0",
        requestId="101901031657410007",
        destinationResponses=[
            {
                "timeStamp": "20190103165801",
                "address": "tel:8801912345678",
                "messageId": "101901031657410007",
                "statusCode": entry_code,
                "statusDetail": "Success" if entry_code == "S1000" else "Failed",
            }
        ],
    )


def test_a_failed_recipient_under_a_top_level_success_is_a_failure(
    configured: None, mock_applink: Callable[[Handler], list[httpx.Request]]
) -> None:
    mock_applink(_sms_ok(entry_code="E1325"))

    with pytest.raises(applink.AppLinkStatusError) as caught:
        applink.send_sms("tel:8801912345678", "hello")

    assert caught.value.status_code == "E1325"


def test_a_sent_sms_without_a_request_id_is_still_sent(
    configured: None, mock_applink: Callable[[Handler], list[httpx.Request]]
) -> None:
    """The message has gone; raising would invite a resend the subscriber pays for twice."""
    mock_applink(ok())

    assert applink.send_sms("tel:8801912345678", "hello").request_id == ""


def test_send_sms_posts_the_published_body(
    configured: None, mock_applink: Callable[[Handler], list[httpx.Request]]
) -> None:
    seen = mock_applink(_sms_ok())
    bangla = "আপনার শিশুর জন্য একটি নতুন তথ্য আছে।"

    result = applink.send_sms("tel:8801912345678", bangla)

    assert result.request_id == "101901031657410007"
    body = json.loads(seen[0].content)
    assert body["message"] == bangla
    # An array even for one recipient, and every value a string.
    assert body["destinationAddresses"] == ["tel:8801912345678"]
    assert body["version"] == "1.0"
    assert body["deliveryStatusRequest"] == "1"
    assert "subscriberId" not in body
    assert seen[0].url.path == "/sms/send"
