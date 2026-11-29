"""caas charges

Revision ID: c4a5e2d17b88
Revises: a1c7e4b90d31
Create Date: 2026-11-29 10:00:00.000000

`applink_events.kind` gains `charging_notification` with no DDL: like every enum here it is
`native_enum=False` without `create_constraint`, so the column is a bare VARCHAR(30).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c4a5e2d17b88"
down_revision: str | Sequence[str] | None = "a1c7e4b90d31"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATE = sa.Enum(
    "initiated",
    "otp_sent",
    "submitted",
    "unknown",
    "charged",
    "partial",
    "expired",
    "failed",
    name="caaschargestate",
    native_enum=False,
    length=16,
)


def upgrade() -> None:
    op.create_table(
        "caas_charges",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("external_trx_id", sa.String(length=40), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("product", sa.String(length=40), nullable=False),
        sa.Column("amount", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("state", STATE, nullable=False),
        sa.Column("subscriber_hash", sa.String(length=64), nullable=False),
        sa.Column("request_correlator", sa.String(length=64), nullable=True),
        sa.Column("internal_trx_id", sa.String(length=64), nullable=True),
        sa.Column("otp_attempts", sa.Integer(), nullable=False),
        sa.Column("status_code", sa.String(length=16), nullable=True),
        sa.Column("paid_amount", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("balance_due", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("consent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_caas_charges_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_caas_charges")),
        sa.UniqueConstraint("external_trx_id", name=op.f("uq_caas_charges_external_trx_id")),
    )
    with op.batch_alter_table("caas_charges", schema=None) as batch_op:
        batch_op.create_index(
            "ix_caas_charges_user_id_created_at", ["user_id", "created_at"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("caas_charges", schema=None) as batch_op:
        batch_op.drop_index("ix_caas_charges_user_id_created_at")
    op.drop_table("caas_charges")
