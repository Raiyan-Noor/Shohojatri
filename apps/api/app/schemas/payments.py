from datetime import datetime

from pydantic import BaseModel, Field

from app.models import CaasChargeState


class CaasProductOut(BaseModel):
    key: str
    name_bn: str
    name_en: str
    # "5.00": shown to the parent, and sent back as `amount` to start a charge.
    amount: str
    currency: str = "BDT"


class StartCaasChargeRequest(BaseModel):
    product: str = Field(min_length=1, max_length=40)
    # The amount the parent saw and agreed to. Must equal the product's price.
    amount: str = Field(min_length=1, max_length=12)


class VerifyCaasChargeRequest(BaseModel):
    otp: str = Field(min_length=4, max_length=8, pattern=r"^\s*\d+\s*$")


class CaasChargeOut(BaseModel):
    """Never carries the correlator or AppLink's ids: those stay on the server."""

    id: int
    product: str
    amount: str
    currency: str
    state: CaasChargeState
    created_at: datetime
    settled_at: datetime | None
