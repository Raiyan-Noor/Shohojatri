"""screening clips and video consent

Revision ID: e5b1f08c3a92
Revises: c4a5e2d17b88
Create Date: 2026-11-30 10:00:00.000000

Short videos of the games for the panel doctor (SCREENING_SPEC §4.10). The bytes live in an
S3-compatible bucket; this table only records what is there.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e5b1f08c3a92"
down_revision: str | Sequence[str] | None = "c4a5e2d17b88"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "screening_clips",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("screening_id", sa.Integer(), nullable=False),
        sa.Column("task", sa.String(length=24), nullable=False),
        sa.Column("object_key", sa.String(length=200), nullable=False),
        sa.Column("content_type", sa.String(length=40), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("offset_ms", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["screening_id"],
            ["screenings.id"],
            name=op.f("fk_screening_clips_screening_id_screenings"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_screening_clips")),
        sa.UniqueConstraint("screening_id", "task", name=op.f("uq_screening_clips_screening_id")),
        sa.UniqueConstraint("object_key", name=op.f("uq_screening_clips_object_key")),
    )
    op.create_index(op.f("ix_screening_clips_screening_id"), "screening_clips", ["screening_id"])

    with op.batch_alter_table("screenings") as batch:
        batch.add_column(sa.Column("video_consent_version", sa.String(length=40), nullable=True))
        batch.add_column(sa.Column("video_consent_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("screenings") as batch:
        batch.drop_column("video_consent_at")
        batch.drop_column("video_consent_version")
    op.drop_index(op.f("ix_screening_clips_screening_id"), table_name="screening_clips")
    op.drop_table("screening_clips")
