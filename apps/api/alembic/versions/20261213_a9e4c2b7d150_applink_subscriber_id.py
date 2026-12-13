"""users.applink_subscriber_id

Revision ID: a9e4c2b7d150
Revises: f3a8d61c7e25
Create Date: 2026-12-13 14:00:00.000000

ShohoBD is a masked-number AppLink application: SMS and CaaS accept only the subscriber's
opaque AppLink id, which `/otp/verify` returns. Kept per user (core/subscribers.py).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a9e4c2b7d150"
down_revision: str | Sequence[str] | None = "f3a8d61c7e25"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("applink_subscriber_id", sa.String(length=100), nullable=True)
        )
        batch_op.create_unique_constraint(
            "uq_users_applink_subscriber_id", ["applink_subscriber_id"]
        )


def downgrade() -> None:
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.drop_constraint("uq_users_applink_subscriber_id", type_="unique")
        batch_op.drop_column("applink_subscriber_id")
