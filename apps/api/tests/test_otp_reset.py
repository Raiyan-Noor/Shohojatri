"""Self-serve password reset by SMS code (COMPANION_SPEC §3.1).

AppLink is faked throughout: `fake_applink` replaces its OTP and SMS calls and records every
one, so a test can assert that nothing was sent — which is the point of several of them,
because each real send charges the subscriber. Both kinds of code are `CODE`, so tests can type
it: AppLink's (for a parent we cannot reach yet) and ours (for one whose AppLink id is stored).
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.applink import client as applink
from app.applink import text
from app.core import password_reset
from app.core.config import get_settings
from app.core.security import verify_password
from app.models import Locale, OtpChallenge, RefreshToken, Role, User
from app.models.base import utcnow
from tests.conftest import PASSWORD, MakeUser

REQUEST = "/api/v1/auth/password-reset/request"
VERIFY = "/api/v1/auth/password-reset/verify"
COMPLETE = "/api/v1/auth/password-reset/complete"
LOGIN = "/api/v1/auth/login"

BANGLALINK = "01912345678"
BANGLALINK_E164 = "+8801912345678"
OTHER_BANGLALINK = "01498765432"
CODE = "123456"
NEW_PASSWORD = "brandnew9"


# The shape of a real ShohoBD id: base64 of "<sha256 hex>:banglalink", 104 characters.
MASKED = (
    "tel:ODllZjNiYTEzYTk4MWM0NzkyYzJlZjYwZTc5YmNhYmNiYTFiYTMxMDFkZDRlMjlh"
    "YTA1YjI3NWRkNjNiNjRkNzpiYW5nbGFsaW5r"
)


@dataclass
class FakeAppLink:
    """Stands in for AppLink. `otp_requests`, `verified` and `sent` are what was called."""

    otp_requests: list[str] = field(default_factory=list)
    verified: list[tuple[str, str]] = field(default_factory=list)
    sent: list[tuple[str, str]] = field(default_factory=list)
    # What /otp/verify answers with: ShohoBD's masked address for the number.
    subscriber_id: str = MASKED
    request_error: Exception | None = None
    verify_error: Exception | None = None
    sms_error: Exception | None = None

    @property
    def requested(self) -> list[str]:
        """Every address anything was sent to, of either kind."""
        return self.otp_requests + [address for address, _ in self.sent]

    def request_otp(self, subscriber_id: str) -> applink.OtpRequest:
        self.otp_requests.append(subscriber_id)
        if self.request_error is not None:
            raise self.request_error
        return applink.OtpRequest(reference_no=f"REF{len(self.otp_requests)}")

    def verify_otp(self, reference_no: str, otp: str) -> applink.OtpVerify:
        self.verified.append((reference_no, otp))
        if self.verify_error is not None:
            raise self.verify_error
        if otp != CODE:
            raise applink.AppLinkStatusError("E1850", "Invalid OTP")
        return applink.OtpVerify(subscription_status="REGISTERED", subscriber_id=self.subscriber_id)

    def send_sms(self, subscriber_id: str, message: str) -> applink.SmsSend:
        self.sent.append((subscriber_id, message))
        if self.sms_error is not None:
            raise self.sms_error
        return applink.SmsSend(request_id=f"REQ{len(self.sent)}")


@pytest.fixture
def fake_applink(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeAppLink]:
    fake = FakeAppLink()
    settings = get_settings()
    monkeypatch.setattr(settings, "applink_application_id", "APP_000375")
    monkeypatch.setattr(settings, "applink_password", "secret")
    monkeypatch.setattr(applink, "request_otp", fake.request_otp)
    monkeypatch.setattr(applink, "verify_otp", fake.verify_otp)
    monkeypatch.setattr(applink, "send_sms", fake.send_sms)
    monkeypatch.setattr(password_reset, "_new_code", lambda: CODE)
    yield fake


@pytest.fixture
def parent(make_user: MakeUser) -> User:
    return make_user(Role.parent, email="parent@test.bd", phone=BANGLALINK_E164)


@pytest.fixture
def connected(parent: User, db: Session) -> User:
    """A parent AppLink can already reach: their masked id is stored."""
    parent.applink_subscriber_id = MASKED
    db.commit()
    return parent


def start(client: TestClient, phone: str = BANGLALINK) -> str:
    response = client.post(REQUEST, json={"phone": phone})
    assert response.status_code == 200, response.text
    return response.json()["reset_id"]


def error_code(response: object) -> str:
    assert hasattr(response, "json")
    return response.json()["error"]["code"]  # type: ignore[attr-defined]


# --- the happy path -------------------------------------------------------------------------


def test_reset_end_to_end(
    client: TestClient, parent: User, fake_applink: FakeAppLink, db: Session
) -> None:
    """A parent we cannot reach yet: AppLink's code, to the plain number."""
    reset_id = start(client)
    assert fake_applink.otp_requests == ["tel:8801912345678"]
    assert fake_applink.sent == []

    verified = client.post(VERIFY, json={"reset_id": reset_id, "otp": CODE})
    assert verified.status_code == 200, verified.text
    reset_token = verified.json()["reset_token"]
    # Verified against the referenceNo the request returned, not anything the client sent.
    assert fake_applink.verified == [("REF1", CODE)]

    done = client.post(
        COMPLETE,
        json={"reset_id": reset_id, "reset_token": reset_token, "new_password": NEW_PASSWORD},
    )
    assert done.status_code == 200, done.text
    assert done.json()["id"] == parent.id

    db.expire_all()
    refreshed = db.get(User, parent.id)
    assert refreshed is not None
    assert verify_password(refreshed.password_hash, NEW_PASSWORD)
    assert not verify_password(refreshed.password_hash, PASSWORD)
    # A verified code proves the number, which is worth recording.
    assert refreshed.phone_verified_at is not None
    # And AppLink's answer is how we reach them from now on.
    assert refreshed.applink_subscriber_id == MASKED


def test_a_connected_parent_gets_our_code_by_sms(
    client: TestClient, connected: User, fake_applink: FakeAppLink, db: Session
) -> None:
    """AppLink's own code would be refused (E1351): the number is already subscribed."""
    reset_id = start(client)

    assert fake_applink.otp_requests == []
    # One SMS, to the stored id (ShohoBD accepts no plain number), in the parent's language.
    assert fake_applink.sent == [(MASKED, password_reset.sms_text(CODE, Locale.bn))]
    # The code is never stored as written, only its keyed hash.
    challenge = db.scalar(select(OtpChallenge).where(OtpChallenge.token == reset_id))
    assert challenge is not None and challenge.reference_no == "REQ1"
    assert challenge.code_hash is not None and CODE not in challenge.code_hash

    wrong = client.post(VERIFY, json={"reset_id": reset_id, "otp": "000000"})
    assert wrong.status_code == 400 and error_code(wrong) == "otp_invalid"
    right = client.post(VERIFY, json={"reset_id": reset_id, "otp": CODE})
    assert right.status_code == 200, right.text
    # Checked here, never at AppLink.
    assert fake_applink.verified == []


def test_a_lapsed_id_is_forgotten_and_applinks_code_sent_instead(
    client: TestClient, connected: User, fake_applink: FakeAppLink, db: Session
) -> None:
    """They unsubscribed since (a STOP): AppLink refuses the id, and its code re-subscribes."""
    fake_applink.sms_error = applink.AppLinkStatusError("E1951", "User Already UnRegistered")

    reset_id = start(client)

    assert fake_applink.otp_requests == ["tel:8801912345678"]
    db.expire_all()
    assert db.get(User, connected.id).applink_subscriber_id is None  # type: ignore[union-attr]
    assert client.post(VERIFY, json={"reset_id": reset_id, "otp": CODE}).status_code == 200
    db.expire_all()
    assert db.get(User, connected.id).applink_subscriber_id == MASKED  # type: ignore[union-attr]


def test_subscribed_but_unknown_says_how_to_recover(
    client: TestClient, parent: User, fake_applink: FakeAppLink
) -> None:
    """Subscribed before we kept ids: AppLink sends no new code until the number texts STOP."""
    fake_applink.request_error = applink.AppLinkStatusError("E1351", "user already registered")

    response = client.post(REQUEST, json={"phone": BANGLALINK})

    assert response.status_code == 409
    assert error_code(response) == "sms_already_subscribed"


def test_an_expired_code_at_the_provider_is_reported_as_expired(
    client: TestClient, parent: User, fake_applink: FakeAppLink
) -> None:
    reset_id = start(client)
    fake_applink.verify_error = applink.AppLinkStatusError("E1851")

    response = client.post(VERIFY, json={"reset_id": reset_id, "otp": CODE})

    assert response.status_code == 410
    assert error_code(response) == "otp_expired"


def test_the_new_password_works_and_the_old_one_stops(
    client: TestClient, parent: User, fake_applink: FakeAppLink
) -> None:
    reset_id = start(client)
    reset_token = client.post(VERIFY, json={"reset_id": reset_id, "otp": CODE}).json()[
        "reset_token"
    ]
    client.post(
        COMPLETE,
        json={"reset_id": reset_id, "reset_token": reset_token, "new_password": NEW_PASSWORD},
    )

    assert (
        client.post(LOGIN, json={"identifier": BANGLALINK, "password": NEW_PASSWORD}).status_code
        == 200
    )
    stale = client.post(LOGIN, json={"identifier": BANGLALINK, "password": PASSWORD})
    assert stale.status_code == 401


def test_completing_a_reset_signs_other_devices_out(
    client: TestClient,
    client_for: Callable[[str], TestClient],
    parent: User,
    fake_applink: FakeAppLink,
    db: Session,
) -> None:
    """Whoever else knew the old password, including a handed-over temporary one, is signed out."""
    client_for("parent@test.bd")
    assert db.scalars(select(RefreshToken).where(RefreshToken.user_id == parent.id)).all()

    reset_id = start(client)
    reset_token = client.post(VERIFY, json={"reset_id": reset_id, "otp": CODE}).json()[
        "reset_token"
    ]
    client.post(
        COMPLETE,
        json={"reset_id": reset_id, "reset_token": reset_token, "new_password": NEW_PASSWORD},
    )

    db.expire_all()
    tokens = db.scalars(select(RefreshToken).where(RefreshToken.user_id == parent.id)).all()
    # The session started by `complete` itself is the only live one.
    assert sum(1 for token in tokens if token.revoked_at is None) == 1


def test_a_temporary_password_can_be_escaped_by_reset(
    client: TestClient, make_user: MakeUser, fake_applink: FakeAppLink, db: Session
) -> None:
    """Otherwise a specialist whose temporary password was lost has no way back in."""
    user = make_user(
        Role.specialist,
        email="doc@test.bd",
        phone=BANGLALINK_E164,
        must_change_password=True,
    )
    reset_id = start(client)
    reset_token = client.post(VERIFY, json={"reset_id": reset_id, "otp": CODE}).json()[
        "reset_token"
    ]
    response = client.post(
        COMPLETE,
        json={"reset_id": reset_id, "reset_token": reset_token, "new_password": NEW_PASSWORD},
    )

    assert response.status_code == 200
    assert response.json()["must_change_password"] is False
    db.expire_all()
    refreshed = db.get(User, user.id)
    assert refreshed is not None and not refreshed.must_change_password


# --- who has an account must not leak ------------------------------------------------------


def test_an_unknown_number_looks_identical_and_sends_nothing(
    client: TestClient, fake_applink: FakeAppLink, db: Session
) -> None:
    response = client.post(REQUEST, json={"phone": BANGLALINK})

    assert response.status_code == 200
    assert set(response.json()) == {"reset_id", "expires_at"}
    # The decisive assertion: no SMS, so no quota and nobody charged.
    assert fake_applink.requested == []
    # A challenge is still stored, so the response and timing match a real one.
    challenge = db.scalar(select(OtpChallenge))
    assert challenge is not None and challenge.user_id is None
    assert challenge.reference_no is None and challenge.code_hash is None


def test_a_decoy_rejects_every_code_like_a_wrong_one(
    client: TestClient, fake_applink: FakeAppLink
) -> None:
    reset_id = start(client)

    response = client.post(VERIFY, json={"reset_id": reset_id, "otp": CODE})

    assert response.status_code == 400
    assert error_code(response) == "otp_invalid"


def test_a_deactivated_account_behaves_like_an_unknown_number(
    client: TestClient, make_user: MakeUser, fake_applink: FakeAppLink, db: Session
) -> None:
    make_user(Role.parent, email="gone@test.bd", phone=BANGLALINK_E164, is_active=False)

    reset_id = start(client)

    assert fake_applink.requested == []
    challenge = db.scalar(select(OtpChallenge).where(OtpChallenge.token == reset_id))
    assert challenge is not None and challenge.user_id is None


# --- operator coverage ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "phone",
    ["01712345678", "01312345678", "01812345678", "01612345678", "01512345678"],
)
def test_other_operators_are_refused_without_a_call(
    client: TestClient, parent: User, fake_applink: FakeAppLink, phone: str
) -> None:
    """The app is registered for Banglalink only, so this is caught before it costs anything."""
    response = client.post(REQUEST, json={"phone": phone})

    assert response.status_code == 400
    assert error_code(response) == "otp_operator_unsupported"
    assert fake_applink.requested == []


@pytest.mark.parametrize("phone", ["", "12345", "0191234567", "+15551234567", "not a number"])
def test_a_malformed_number_is_a_field_error(
    client: TestClient, fake_applink: FakeAppLink, phone: str
) -> None:
    response = client.post(REQUEST, json={"phone": phone})

    assert response.status_code == 422
    assert error_code(response) == "invalid_phone"
    assert response.json()["error"]["detail"]["field"] == "phone"
    assert fake_applink.requested == []


def test_bangla_digits_are_accepted(
    client: TestClient, parent: User, fake_applink: FakeAppLink
) -> None:
    """Parents type on a Bangla keypad (CLAUDE.md §6)."""
    response = client.post(REQUEST, json={"phone": "০১৯১২৩৪৫৬৭৮"})

    assert response.status_code == 200
    assert fake_applink.requested == ["tel:8801912345678"]


# --- codes expire, and guesses are limited --------------------------------------------------


def test_an_expired_code_is_refused(
    client: TestClient, parent: User, fake_applink: FakeAppLink, db: Session
) -> None:
    reset_id = start(client)
    challenge = db.scalar(select(OtpChallenge).where(OtpChallenge.token == reset_id))
    assert challenge is not None
    challenge.expires_at = utcnow() - timedelta(seconds=1)
    db.commit()

    response = client.post(VERIFY, json={"reset_id": reset_id, "otp": CODE})

    assert response.status_code == 410
    assert error_code(response) == "otp_expired"


def test_an_unknown_reset_id_is_refused(client: TestClient, fake_applink: FakeAppLink) -> None:
    response = client.post(VERIFY, json={"reset_id": "never-issued", "otp": CODE})

    assert response.status_code == 410
    assert error_code(response) == "otp_expired"


def test_guesses_run_out_and_the_right_code_no_longer_helps(
    client: TestClient, parent: User, fake_applink: FakeAppLink, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "otp_verify_attempts", 5)
    reset_id = start(client)

    for _ in range(5):
        wrong = client.post(VERIFY, json={"reset_id": reset_id, "otp": "999999"})
        assert wrong.status_code == 400
        assert error_code(wrong) == "otp_invalid"

    spent = client.post(VERIFY, json={"reset_id": reset_id, "otp": "999999"})
    assert spent.status_code == 429
    assert error_code(spent) == "otp_too_many_attempts"

    # And the correct code is no help once the attempts are gone.
    correct = client.post(VERIFY, json={"reset_id": reset_id, "otp": CODE})
    assert correct.status_code == 429
    assert error_code(correct) == "otp_too_many_attempts"


def test_a_code_cannot_be_verified_twice(
    client: TestClient, parent: User, fake_applink: FakeAppLink
) -> None:
    reset_id = start(client)
    assert client.post(VERIFY, json={"reset_id": reset_id, "otp": CODE}).status_code == 200

    again = client.post(VERIFY, json={"reset_id": reset_id, "otp": CODE})

    assert again.status_code == 410
    assert error_code(again) == "otp_expired"


# --- nothing may charge the subscriber twice ------------------------------------------------


def test_a_repeat_request_reuses_the_live_challenge_and_sends_nothing(
    client: TestClient, parent: User, fake_applink: FakeAppLink
) -> None:
    """A double-tapped button or a retry loop must not cost the parent a second 2 BDT."""
    first = start(client)
    second = start(client)

    assert first == second
    assert len(fake_applink.requested) == 1


def test_a_resend_after_the_cooldown_invalidates_the_old_code(
    client: TestClient, parent: User, fake_applink: FakeAppLink, db: Session
) -> None:
    first = start(client)
    challenge = db.scalar(select(OtpChallenge).where(OtpChallenge.token == first))
    assert challenge is not None
    challenge.created_at = utcnow() - password_reset.RESEND_COOLDOWN - timedelta(seconds=1)
    db.commit()

    second = start(client)

    assert second != first
    assert len(fake_applink.requested) == 2
    # Only one code is ever live, so the first one stops working.
    stale = client.post(VERIFY, json={"reset_id": first, "otp": CODE})
    assert stale.status_code == 410


def test_the_per_number_cap_counts_unknown_numbers_too(
    client: TestClient, fake_applink: FakeAppLink, monkeypatch: pytest.MonkeyPatch, db: Session
) -> None:
    """If decoys were free, the cap itself would reveal which numbers have accounts."""
    monkeypatch.setattr(get_settings(), "otp_daily_cap_per_phone", 3)

    for _ in range(3):
        reset_id = start(client)
        challenge = db.scalar(select(OtpChallenge).where(OtpChallenge.token == reset_id))
        assert challenge is not None
        # Step past the cooldown so each request is a genuine new one.
        challenge.created_at = utcnow() - password_reset.RESEND_COOLDOWN - timedelta(seconds=1)
        challenge.expires_at = utcnow() - timedelta(seconds=1)
        db.commit()

    capped = client.post(REQUEST, json={"phone": BANGLALINK})
    assert capped.status_code == 429
    assert error_code(capped) == "otp_daily_limit"
    assert capped.json()["error"]["detail"]["retry_after"] > 0
    # No account exists for this number, so none of the three cost an SMS — the cap counted
    # them anyway, which is the whole point.
    assert fake_applink.requested == []


def test_the_per_ip_limit_applies(
    client: TestClient, fake_applink: FakeAppLink, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "otp_requests_per_ip", 2)

    assert client.post(REQUEST, json={"phone": BANGLALINK}).status_code == 200
    assert client.post(REQUEST, json={"phone": OTHER_BANGLALINK}).status_code == 200
    capped = client.post(REQUEST, json={"phone": "01911111111"})

    assert capped.status_code == 429
    assert error_code(capped) == "rate_limited"


# --- the password step ----------------------------------------------------------------------


def verified_pair(client: TestClient) -> tuple[str, str]:
    reset_id = start(client)
    reset_token = client.post(VERIFY, json={"reset_id": reset_id, "otp": CODE}).json()[
        "reset_token"
    ]
    return reset_id, reset_token


def test_a_weak_password_does_not_burn_the_code(
    client: TestClient, parent: User, fake_applink: FakeAppLink
) -> None:
    """The whole reason verify and complete are separate calls."""
    reset_id, reset_token = verified_pair(client)

    weak = client.post(
        COMPLETE, json={"reset_id": reset_id, "reset_token": reset_token, "new_password": "short"}
    )
    assert weak.status_code == 422
    assert error_code(weak) == "weak_password"

    # Same handoff, better password: no second SMS needed.
    good = client.post(
        COMPLETE,
        json={"reset_id": reset_id, "reset_token": reset_token, "new_password": NEW_PASSWORD},
    )
    assert good.status_code == 200
    assert len(fake_applink.requested) == 1


def test_the_reset_token_is_single_use(
    client: TestClient, parent: User, fake_applink: FakeAppLink
) -> None:
    reset_id, reset_token = verified_pair(client)
    body = {"reset_id": reset_id, "reset_token": reset_token, "new_password": NEW_PASSWORD}
    assert client.post(COMPLETE, json=body).status_code == 200

    again = client.post(COMPLETE, json={**body, "new_password": "another99"})

    assert again.status_code == 410
    assert error_code(again) == "otp_expired"


def test_a_wrong_reset_token_is_refused(
    client: TestClient, parent: User, fake_applink: FakeAppLink
) -> None:
    reset_id, _ = verified_pair(client)

    response = client.post(
        COMPLETE,
        json={"reset_id": reset_id, "reset_token": "guessed", "new_password": NEW_PASSWORD},
    )

    assert response.status_code == 410


def test_another_challenges_reset_token_is_refused(
    client: TestClient, make_user: MakeUser, fake_applink: FakeAppLink
) -> None:
    make_user(Role.parent, email="a@test.bd", phone=BANGLALINK_E164)
    make_user(Role.teacher, email="b@test.bd", phone="+8801498765432", organisation="School")
    mine_id, _ = verified_pair(client)
    other_id = start(client, OTHER_BANGLALINK)
    other_token = client.post(VERIFY, json={"reset_id": other_id, "otp": CODE}).json()[
        "reset_token"
    ]

    response = client.post(
        COMPLETE,
        json={"reset_id": mine_id, "reset_token": other_token, "new_password": NEW_PASSWORD},
    )

    assert response.status_code == 410


def test_complete_cannot_name_a_different_user(
    client: TestClient, parent: User, make_user: MakeUser, fake_applink: FakeAppLink, db: Session
) -> None:
    """The user comes from the challenge row; the body has no user field to tamper with."""
    victim = make_user(Role.admin, email="admin@test.bd")
    reset_id, reset_token = verified_pair(client)

    client.post(
        COMPLETE,
        json={
            "reset_id": reset_id,
            "reset_token": reset_token,
            "new_password": NEW_PASSWORD,
            "user_id": victim.id,
            "email": "admin@test.bd",
        },
    )

    db.expire_all()
    untouched = db.get(User, victim.id)
    assert untouched is not None
    assert verify_password(untouched.password_hash, PASSWORD)


def test_an_expired_handoff_is_refused(
    client: TestClient, parent: User, fake_applink: FakeAppLink, db: Session
) -> None:
    reset_id, reset_token = verified_pair(client)
    challenge = db.scalar(select(OtpChallenge).where(OtpChallenge.token == reset_id))
    assert challenge is not None
    challenge.reset_expires_at = utcnow() - timedelta(seconds=1)
    db.commit()

    response = client.post(
        COMPLETE,
        json={"reset_id": reset_id, "reset_token": reset_token, "new_password": NEW_PASSWORD},
    )

    assert response.status_code == 410


def test_complete_requires_a_verified_challenge(
    client: TestClient, parent: User, fake_applink: FakeAppLink
) -> None:
    reset_id = start(client)

    response = client.post(
        COMPLETE,
        json={"reset_id": reset_id, "reset_token": "anything", "new_password": NEW_PASSWORD},
    )

    assert response.status_code == 410


# --- when AppLink is unavailable ------------------------------------------------------------


def test_unconfigured_applink_reports_sms_unavailable(client: TestClient, parent: User) -> None:
    """conftest leaves the credentials empty, mirroring the current production deploy."""
    response = client.post(REQUEST, json={"phone": BANGLALINK})

    assert response.status_code == 503
    assert error_code(response) == "sms_unavailable"


@pytest.mark.parametrize(
    ("error", "expected_status", "expected_code"),
    [
        (applink.AppLinkStatusError("E1303"), 503, "sms_unavailable"),
        (applink.AppLinkStatusError("E1313"), 503, "sms_unavailable"),
        (applink.AppLinkStatusError("E1603"), 503, "sms_unavailable"),
        (applink.AppLinkStatusError("E1301"), 400, "otp_operator_unsupported"),
        # Not whitelisted while the app is in limited production.
        (applink.AppLinkStatusError("E1343"), 503, "sms_unavailable"),
        (applink.AppLinkError("timeout"), 503, "sms_unavailable"),
    ],
)
def test_applink_failures_map_onto_our_errors(
    client: TestClient,
    parent: User,
    fake_applink: FakeAppLink,
    error: Exception,
    expected_status: int,
    expected_code: str,
) -> None:
    fake_applink.request_error = error

    response = client.post(REQUEST, json={"phone": BANGLALINK})

    assert response.status_code == expected_status
    assert error_code(response) == expected_code
    # The provider's own code is never handed to the browser.
    assert "E1" not in response.text


def test_a_failed_send_still_counts_against_the_daily_cap(
    client: TestClient, parent: User, fake_applink: FakeAppLink, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Otherwise a provider outage would be a way to bypass the cap."""
    monkeypatch.setattr(get_settings(), "otp_daily_cap_per_phone", 1)
    fake_applink.request_error = applink.AppLinkError("timeout")
    assert client.post(REQUEST, json={"phone": BANGLALINK}).status_code == 503

    fake_applink.request_error = None
    capped = client.post(REQUEST, json={"phone": BANGLALINK})

    assert capped.status_code == 429
    assert error_code(capped) == "otp_daily_limit"


# --- these endpoints are unauthenticated by design -----------------------------------------


def test_being_signed_in_changes_nothing(
    client: TestClient,
    client_for: Callable[[str], TestClient],
    parent: User,
    make_user: MakeUser,
    fake_applink: FakeAppLink,
) -> None:
    other = make_user(Role.teacher, email="teacher@test.bd", organisation="School")
    signed_in = client_for("teacher@test.bd")

    reset_id = start(signed_in)
    reset_token = signed_in.post(VERIFY, json={"reset_id": reset_id, "otp": CODE}).json()[
        "reset_token"
    ]
    response = signed_in.post(
        COMPLETE,
        json={"reset_id": reset_id, "reset_token": reset_token, "new_password": NEW_PASSWORD},
    )

    # The reset applies to the number's owner, not to whoever happened to be signed in.
    assert response.status_code == 200
    assert response.json()["id"] == parent.id
    assert response.json()["id"] != other.id


# --- the message itself ---------------------------------------------------------------------


def test_the_sms_follows_the_parents_language(
    client: TestClient, connected: User, fake_applink: FakeAppLink, db: Session
) -> None:
    connected.preferred_locale = Locale.en
    db.commit()

    start(client)

    [(_, message)] = fake_applink.sent
    assert message == password_reset.sms_text(CODE, Locale.en)
    assert CODE in message


@pytest.mark.parametrize("locale", list(Locale))
def test_each_message_is_one_sms(locale: Locale) -> None:
    """The subscriber pays per segment, and Bangla is UCS-2: 70 characters, not 160."""
    assert text.segments(password_reset.sms_text("123456", locale)) == 1


def test_codes_are_six_random_digits() -> None:
    codes = {password_reset._new_code() for _ in range(50)}
    assert all(len(code) == 6 and code.isdigit() for code in codes)
    assert len(codes) > 1


def test_the_stored_hash_is_bound_to_its_challenge() -> None:
    """The same digits hash differently per challenge, so one row says nothing about another."""
    assert password_reset._code_hash("token-a", CODE) != password_reset._code_hash("token-b", CODE)
    assert password_reset._code_hash("token-a", CODE) != password_reset._code_hash("token-a", "1")
