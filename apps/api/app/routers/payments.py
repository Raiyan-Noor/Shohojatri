"""Mobile-balance payments through AppLink CaaS (COMPANION_SPEC §18).

The parent-facing half starts a charge and sends the OTP; AppLink's charging notification is
the other half, and the only thing that can make a charge `charged`. The rules live in
`app/core/caas.py`.
"""

from typing import Any

from fastapi import APIRouter, Request, status

from app.core import applink_webhooks as webhooks
from app.core import caas
from app.core.deps import CurrentUser, DbSession
from app.models import AppLinkEventKind, CaasCharge
from app.schemas.meta import AppLinkAck
from app.schemas.payments import (
    CaasChargeOut,
    CaasProductOut,
    StartCaasChargeRequest,
    VerifyCaasChargeRequest,
)

router = APIRouter(tags=["payments"])


def _out(charge: CaasCharge) -> CaasChargeOut:
    return CaasChargeOut(
        id=charge.id,
        product=charge.product,
        amount=f"{charge.amount:.2f}",
        currency=charge.currency,
        state=charge.state,
        created_at=charge.created_at,
        settled_at=charge.settled_at,
    )


@router.get("/payments/products", operation_id="listCaasProducts")
def list_products(_user: CurrentUser) -> list[CaasProductOut]:
    """What can be paid for by mobile balance. Empty when CaaS is not switched on."""
    return [
        CaasProductOut(key=p.key, name_bn=p.name_bn, name_en=p.name_en, amount=p.amount_text)
        for p in caas.products()
    ]


@router.post(
    "/payments/mobile", operation_id="startCaasCharge", status_code=status.HTTP_201_CREATED
)
def start_charge(body: StartCaasChargeRequest, user: CurrentUser, db: DbSession) -> CaasChargeOut:
    """Texts the parent an OTP for the amount they confirmed. Charges nothing yet."""
    return _out(caas.start_standalone(db, user, body.product, body.amount))


@router.get("/payments/{charge_id}", operation_id="getCaasCharge")
def get_charge(charge_id: int, user: CurrentUser, db: DbSession) -> CaasChargeOut:
    """Polled after verify: `submitted` and `unknown` become final when AppLink notifies us."""
    return _out(caas.get_charge(db, user, charge_id))


@router.post("/payments/{charge_id}/verify", operation_id="verifyCaasCharge")
def verify_charge(
    charge_id: int, body: VerifyCaasChargeRequest, user: CurrentUser, db: DbSession
) -> CaasChargeOut:
    return _out(caas.verify(db, user, caas.get_charge(db, user, charge_id), body.otp))


@router.post("/caas/charging-notification", operation_id="caasChargingNotification")
def charging_notification(payload: dict[str, Any], request: Request, db: DbSession) -> AppLinkAck:
    """AppLink's word on what a charge actually took. Guarded by the URL secret like the SMS
    callbacks, and further limited: it can settle only a charge the parent has already entered
    an OTP for, so a forged call cannot mark a fresh charge paid."""
    webhooks.guard(db, request)
    webhooks.record(db, request, AppLinkEventKind.charging_notification, payload)
    caas.settle(db, payload)
    db.commit()
    return AppLinkAck()
