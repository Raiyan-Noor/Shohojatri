"""Mobile-account charges through AppLink CaaS (COMPANION_SPEC §18).

One row per charge attempt, written **before** AppLink is called, so its `external_trx_id` is
never lost to a timeout and never replaced by a fresh one — either would risk charging a
parent twice.
"""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import Enum as SAEnum
from sqlalchemy import ForeignKey, Index, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UtcDateTime, utcnow


class CaasChargeState(StrEnum):
    # Row saved, debit not answered yet. Only ever seen if the process dies mid-call.
    initiated = "initiated"
    # Debit answered P1003: the parent has an OTP and nothing is charged.
    otp_sent = "otp_sent"
    # Verify answered S1000 (or the debit did, for a subscriber charged without an OTP): the
    # charge is submitted, waiting for the charging notification.
    submitted = "submitted"
    # A call timed out after the row was saved. Settled by the notification, never by a retry.
    unknown = "unknown"
    # The notification confirmed the full amount. The only state that unlocks anything.
    charged = "charged"
    # Paid something, but `balance_due` is not zero.
    partial = "partial"
    # The OTP lapsed, or the code was wrong too many times. Nothing was charged.
    expired = "expired"
    failed = "failed"


class CaasCharge(Base):
    __tablename__ = "caas_charges"
    __table_args__ = (Index("ix_caas_charges_user_id_created_at", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # Ours, unique, and the key the charging notification is matched on.
    external_trx_id: Mapped[str] = mapped_column(String(40), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    # Which service this pays for (app/core/caas_products.py). Kept as written, so a product
    # removed later still explains an old charge.
    product: Mapped[str] = mapped_column(String(40))
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    currency: Mapped[str] = mapped_column(String(3), default="BDT")
    state: Mapped[CaasChargeState] = mapped_column(
        SAEnum(CaasChargeState, native_enum=False, length=16), default=CaasChargeState.initiated
    )
    # SHA-256 of the number charged. Verify must name the same subscriber, so a phone changed
    # mid-charge is refused rather than verified against someone else's number.
    subscriber_hash: Mapped[str] = mapped_column(String(64))
    # The verify step's referenceNo. A capability: never sent to the browser.
    request_correlator: Mapped[str | None] = mapped_column(String(64))
    internal_trx_id: Mapped[str | None] = mapped_column(String(64))
    otp_attempts: Mapped[int] = mapped_column(default=0)
    # The last AppLink statusCode that moved this row, for support.
    status_code: Mapped[str | None] = mapped_column(String(16))
    # From the charging notification: what was actually taken and what is still owed.
    paid_amount: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    balance_due: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    # The parent agreed to this amount on screen before any OTP was sent.
    consent_at: Mapped[datetime] = mapped_column(UtcDateTime)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, onupdate=utcnow)
    settled_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
