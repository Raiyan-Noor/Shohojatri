"""widen users.applink_subscriber_id to 255

Revision ID: c4d81f6a2e93
Revises: a9e4c2b7d150
Create Date: 2026-12-13 16:00:00.000000

A ShohoBD id is `tel:` and the base64 of "<sha256 hex>:banglalink", 104 characters: more than
the 100 the column was given, which SQLite (the tests) never enforced and Postgres did.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c4d81f6a2e93"
down_revision: str | Sequence[str] | None = "a9e4c2b7d150"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.alter_column(
            "applink_subscriber_id",
            existing_type=sa.String(length=100),
            type_=sa.String(length=255),
            existing_nullable=True,
        )


def downgrade() -> None:
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.alter_column(
            "applink_subscriber_id",
            existing_type=sa.String(length=255),
            type_=sa.String(length=100),
            existing_nullable=True,
        )
