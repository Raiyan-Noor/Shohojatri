"""Charging a parent's mobile balance through AppLink CaaS (COMPANION_SPEC §18).

A charge is three steps, and only the last one is the truth:

1. **start** — we save a row with our own `external_trx_id`, *then* call `/caas/direct/debit`.
   AppLink reserves the amount and texts the parent an OTP (P1003). Nothing is charged.
2. **verify** — the parent's code goes to `/caas/otp/verify`. S1000 means *submitted*.
3. **settle** — AppLink's charging notification says what was actually taken. Only a
   notification for the full amount makes a row `charged`, and only `charged` unlocks anything.

Two rules protect the parent's money and are not negotiable: a timeout leaves the row `unknown`
for the notification to settle, and no failure is ever retried by starting a new debit. Either
shortcut can charge the same person twice.
"""

import logging
import secrets
from collections.abc import Callable
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.applink import client as applink
from app.applink import phone as applink_phone
from app.core import rate_limit
from app.core.applink_webhooks import digest
from app.core.caas_products import PRODUCTS, Product
from app.core.config import get_settings
from app.core.errors import ApiError
from app.models import CaasCharge, CaasChargeState, User
from app.models.base import utcnow

logger = logging.getLogger(__name__)

# The notification may move a row only from these: the parent has entered a code (or we lost
# the answer to it). A row still waiting for its OTP cannot be "charged" by a forged callback.
_SETTLEABLE = frozenset({CaasChargeState.submitted, CaasChargeState.unknown})
# Final: nothing moves these again, so a repeated notification is harmless.
_FINAL = frozenset(
    {
        CaasChargeState.charged,
        CaasChargeState.partial,
        CaasChargeState.expired,
        CaasChargeState.failed,
    }
)

# A wrong code is the parent's to fix; these mean the charge is over.
_EXPIRED_CODES = frozenset({"E1851", "E1855"})


# What a product does once its charge is `charged`, registered by the code that sells it, so
# this module never imports bookings (COUNSELLING_SPEC §11). Runs inside `settle`, before the
# caller commits, so the charge and its effect are saved together.
ChargedHook = Callable[[Session, CaasCharge], None]
_ON_CHARGED: dict[str, ChargedHook] = {}


def on_charged(product_key: str, hook: ChargedHook) -> None:
    _ON_CHARGED[product_key] = hook


def new_external_trx_id() -> str:
    """Digits only, like AppLink's samples, and unique across reseeds: a reused id would be
    AppLink's E1337 (duplicate) against an old transaction."""
    return utcnow().strftime("%Y%m%d%H%M%S") + f"{secrets.randbelow(10**8):08d}"


def products() -> list[Product]:
    """What can be bought on its own. A booking charge is started by booking, not from here."""
    if not applink.caas_configured():
        return []
    return [p for p in PRODUCTS.values() if p.sold_alone]


def get_charge(db: Session, user: User, charge_id: int) -> CaasCharge:
    """The user's own charge, or 404 — never someone else's, never confirming it exists."""
    charge = db.get(CaasCharge, charge_id)
    if charge is None or charge.user_id != user.id:
        raise ApiError(404, "not_found")
    return charge


def subscriber_id(user: User) -> str:
    """The AppLink id to charge. ShohoBD accepts no plain number (core/subscribers.py).

    Raises 400 `caas_operator_unsupported` or 409 `sms_not_connected`.
    """
    if not user.phone or not applink_phone.is_banglalink(user.phone):
        raise ApiError(400, "caas_operator_unsupported")
    if user.applink_subscriber_id is None:
        raise ApiError(409, "sms_not_connected")
    return user.applink_subscriber_id


def _fail(db: Session, charge: CaasCharge, state: CaasChargeState, code: str) -> None:
    charge.state = state
    charge.status_code = code[:16]
    db.commit()


def _raise_for(code: str) -> ApiError:
    if code == "E1326":
        return ApiError(402, "caas_insufficient_balance")
    if code == "E1343":
        # Limited Production: only numbers on the portal's whitelist can be charged.
        return ApiError(403, "caas_number_not_allowed")
    if code == "E1951":
        # The stored id is no longer a subscriber; the caller has forgotten it.
        return ApiError(409, "sms_not_connected")
    return ApiError(503, "caas_unavailable")


def start_standalone(
    db: Session, user: User, product_key: str, confirmed_amount: str
) -> CaasCharge:
    """POST /payments/mobile: only products sold on their own."""
    product = PRODUCTS.get(product_key)
    if product is not None and not product.sold_alone and applink.caas_configured():
        raise ApiError(404, "caas_product_unknown")
    return start(db, user, product_key, confirmed_amount)


def can_charge(user: User) -> bool:
    """Whether a charge could be started for this user at all: CaaS on, a Banglalink number.

    Not whether they are connected to AppLink yet: the booking screen offers that step, and
    `subscriber_id` refuses the charge itself until it is done.
    """
    return (
        applink.caas_configured()
        and bool(user.phone)
        and applink_phone.is_banglalink(user.phone or "")
    )


def start(db: Session, user: User, product_key: str, confirmed_amount: str) -> CaasCharge:
    """Saves the charge, then asks AppLink to send the parent an OTP. Commits.

    `confirmed_amount` is what the parent was shown and agreed to. It must equal the product's
    price, so a price changed between screen and tap is refused, not silently charged.
    """
    if not applink.caas_configured():
        raise ApiError(503, "caas_unavailable")
    product = PRODUCTS.get(product_key)
    if product is None:
        raise ApiError(404, "caas_product_unknown")
    if confirmed_amount.strip() != product.amount_text:
        raise ApiError(409, "caas_amount_changed", detail={"amount": product.amount_text})
    address = subscriber_id(user)
    rate_limit.hit(
        db,
        rate_limit.Limit(
            "caas_start_user", get_settings().caas_starts_per_user, timedelta(hours=1)
        ),
        str(user.id),
    )

    now = utcnow()
    charge = CaasCharge(
        external_trx_id=new_external_trx_id(),
        user_id=user.id,
        product=product.key,
        amount=product.amount,
        currency="BDT",
        state=CaasChargeState.initiated,
        subscriber_hash=digest(address),
        consent_at=now,
    )
    db.add(charge)
    # Saved before the call: if AppLink answers and we never hear it, this id is how the
    # charging notification and AppLink support find the transaction.
    db.commit()

    try:
        debit = applink.caas_debit(charge.external_trx_id, address, product.amount_text)
    except applink.AppLinkStatusError as exc:
        _fail(db, charge, CaasChargeState.failed, exc.status_code)
        if exc.status_code == "E1951":
            user.applink_subscriber_id = None
            db.commit()
        raise _raise_for(exc.status_code) from exc
    except applink.AppLinkError:
        # We do not know whether an OTP went out. Never start another debit to find out.
        charge.state = CaasChargeState.unknown
        db.commit()
        logger.warning("CaaS debit %s left unknown", charge.external_trx_id)
        return charge

    charge.internal_trx_id = debit.internal_trx_id or None
    if debit.request_correlator is None:
        # A subscriber of ours is charged at once: no OTP, the notification settles it.
        charge.status_code = "S1000"
        charge.state = CaasChargeState.submitted
        db.commit()
        logger.info("CaaS debit %s: charged without an OTP", charge.external_trx_id)
        return charge
    charge.request_correlator = debit.request_correlator
    charge.status_code = "P1003"
    charge.state = CaasChargeState.otp_sent
    db.commit()
    logger.info("CaaS debit %s: OTP sent", charge.external_trx_id)
    return charge


def verify(db: Session, user: User, charge: CaasCharge, otp: str) -> CaasCharge:
    """Sends the parent's code. A wrong code may be retried on the same charge. Commits."""
    if charge.state is not CaasChargeState.otp_sent or not charge.request_correlator:
        raise ApiError(409, "caas_charge_not_awaiting_otp", detail={"state": charge.state.value})
    address = subscriber_id(user)
    if digest(address) != charge.subscriber_hash:
        raise ApiError(409, "caas_phone_changed")
    if charge.otp_attempts >= get_settings().otp_verify_attempts:
        _fail(db, charge, CaasChargeState.expired, "attempts")
        raise ApiError(429, "caas_too_many_attempts")
    charge.otp_attempts += 1
    db.commit()

    try:
        applink.caas_verify(charge.request_correlator, otp.strip(), address)
    except applink.AppLinkStatusError as exc:
        code = exc.status_code
        if code == "E1850":
            raise ApiError(400, "otp_invalid") from exc
        if code in _EXPIRED_CODES:
            _fail(db, charge, CaasChargeState.expired, code)
            raise ApiError(410, "otp_expired") from exc
        if code == "E1337":
            # AppLink already has this transaction: let the notification settle it.
            charge.state = CaasChargeState.submitted
            charge.status_code = code
            db.commit()
            return charge
        _fail(db, charge, CaasChargeState.failed, code)
        raise _raise_for(code) from exc
    except applink.AppLinkError:
        charge.state = CaasChargeState.unknown
        db.commit()
        logger.warning("CaaS verify %s left unknown", charge.external_trx_id)
        return charge

    charge.state = CaasChargeState.submitted
    charge.status_code = "S1000"
    db.commit()
    logger.info("CaaS verify %s: submitted", charge.external_trx_id)
    return charge


def _money(value: Any) -> Decimal | None:
    try:
        return Decimal(str(value).strip()) if value is not None else None
    except InvalidOperation:
        return None


def settle(db: Session, payload: dict[str, Any]) -> CaasCharge | None:
    """Applies a charging notification. Caller commits.

    Returns the row it moved, or None when the notification names no charge of ours or arrives
    for a row it may not move. Anything unexpected is kept in `applink_events` by the caller.
    """
    external_trx_id = payload.get("externalTrxId")
    if not isinstance(external_trx_id, str) or not external_trx_id.strip():
        return None
    charge = db.scalar(
        select(CaasCharge).where(CaasCharge.external_trx_id == external_trx_id.strip())
    )
    if charge is None or charge.state in _FINAL:
        return None
    if charge.state not in _SETTLEABLE:
        logger.warning(
            "CaaS notification for %s in state %s ignored", charge.external_trx_id, charge.state
        )
        return None

    code = str(payload.get("statusCode") or "")
    paid = _money(payload.get("paidAmount"))
    due = _money(payload.get("balanceDue"))
    charge.status_code = code[:16] or None
    charge.paid_amount = paid
    charge.balance_due = due
    if not charge.internal_trx_id and isinstance(payload.get("internalTrxId"), str):
        charge.internal_trx_id = payload["internalTrxId"][:64]

    if code == "S1000" and paid is not None and paid >= charge.amount and not due:
        charge.state = CaasChargeState.charged
    elif code[:1] in ("S", "P") and paid:
        # Money moved, but not all of it. Nothing unlocks; a person sorts it out.
        charge.state = CaasChargeState.partial
    else:
        charge.state = CaasChargeState.failed
    charge.settled_at = utcnow()
    hook = _ON_CHARGED.get(charge.product)
    if charge.state is CaasChargeState.charged and hook is not None:
        hook(db, charge)
    logger.info("CaaS charge %s settled: %s", charge.external_trx_id, charge.state.value)
    return charge
