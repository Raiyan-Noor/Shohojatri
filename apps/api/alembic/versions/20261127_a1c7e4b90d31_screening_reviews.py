"""screening reviews and the panel flag

Revision ID: a1c7e4b90d31
Revises: 39188ca19ec3
Create Date: 2026-11-27 09:10:00.000000

`ScreeningStatus` gains three values and loses `finalized`. That costs no DDL: the original
migration emitted `sa.Enum(..., native_enum=False, length=16)` with no `create_constraint=True`,
and SQLAlchemy 2 defaults that to False — so the column is a bare VARCHAR(16) on Postgres and
SQLite alike, with no CHECK constraint to drop.

For the POC the only rows with `finalized` are seed data, so prefer delete-and-reseed. The
production-safe fallback, kept here deliberately rather than run:

    UPDATE screenings SET status = 'approved' WHERE status = 'finalized';

...which is *not* what you want unless those screenings really were reviewed and signed. A
truthful migration of real data would set them to `submitted` so a doctor still has to look.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a1c7e4b90d31"
down_revision: str | Sequence[str] | None = "39188ca19ec3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RISK_CLASS = sa.Enum("low", "moderate", "elevated", "high", name="riskclass", native_enum=False, length=16)  # fmt: skip
DECISION = sa.Enum("approved", "retake", name="reviewdecision", native_enum=False, length=16)
LOCALE = sa.Enum("bn", "en", name="locale", native_enum=False, length=2)


def upgrade() -> None:
    op.create_table(
        "screening_reviews",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("screening_id", sa.Integer(), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reviewer_id", sa.Integer(), nullable=True),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision", DECISION, nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmed_class", RISK_CLASS, nullable=True),
        sa.Column("narrative", sa.Text(), nullable=True),
        sa.Column("narrative_locale", LOCALE, nullable=True),
        sa.Column("strengths_text", sa.Text(), nullable=True),
        sa.Column("next_steps_json", sa.JSON(), nullable=True),
        sa.Column("clinical_note", sa.Text(), nullable=True),
        sa.Column("retake_json", sa.JSON(), nullable=True),
        # Who signed it: snapshotted at approval so the report keeps naming the right doctor
        # with the right registration number however their account changes afterwards.
        sa.Column("signer_name", sa.String(length=120), nullable=True),
        sa.Column("signer_registration_no", sa.String(length=60), nullable=True),
        sa.Column("signer_specialty", sa.String(length=120), nullable=True),
        sa.Column("signer_organisation", sa.String(length=200), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_reason", sa.Text(), nullable=True),
        sa.Column("ai_score", sa.Integer(), nullable=True),
        sa.Column("ai_class", RISK_CLASS, nullable=True),
        sa.Column("ai_scoring_version", sa.String(length=40), nullable=True),
        sa.Column("draft_saved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        # SET NULL, not CASCADE: deleting a doctor's account must not delete a signed opinion.
        sa.ForeignKeyConstraint(
            ["reviewer_id"],
            ["users.id"],
            name=op.f("fk_screening_reviews_reviewer_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["screening_id"],
            ["screenings.id"],
            name=op.f("fk_screening_reviews_screening_id_screenings"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_screening_reviews")),
        sa.UniqueConstraint(
            "screening_id", "attempt", name=op.f("uq_screening_reviews_screening_id")
        ),
    )
    op.create_index(
        op.f("ix_screening_reviews_screening_id"), "screening_reviews", ["screening_id"]
    )
    op.create_index(
        op.f("ix_screening_reviews_submitted_at"), "screening_reviews", ["submitted_at"]
    )
    op.create_index(
        "ix_screening_reviews_reviewer_decided",
        "screening_reviews",
        ["reviewer_id", "decided_at"],
    )

    with op.batch_alter_table("screenings") as batch:
        batch.add_column(sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(
            sa.Column("review_consent_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch.add_column(sa.Column("review_consent_version", sa.String(length=40), nullable=True))

    with op.batch_alter_table("users") as batch:
        batch.add_column(
            sa.Column("panel_reviewer_since", sa.DateTime(timezone=True), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_column("panel_reviewer_since")
    with op.batch_alter_table("screenings") as batch:
        batch.drop_column("review_consent_version")
        batch.drop_column("review_consent_at")
        batch.drop_column("approved_at")
        batch.drop_column("submitted_at")
    op.drop_index("ix_screening_reviews_reviewer_decided", table_name="screening_reviews")
    op.drop_index(op.f("ix_screening_reviews_submitted_at"), table_name="screening_reviews")
    op.drop_index(op.f("ix_screening_reviews_screening_id"), table_name="screening_reviews")
    op.drop_table("screening_reviews")
