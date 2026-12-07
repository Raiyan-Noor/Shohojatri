"""counselling sessions

Revision ID: b7d2c9e41f06
Revises: e5b1f08c3a92
Create Date: 2026-12-07 10:00:00.000000

Remote counselling (COUNSELLING_SPEC §10): the counselling panel, availability, bookings with
the ৳10 scheduling charge's credit, call attendance and the counsellor's session note.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b7d2c9e41f06"
down_revision: str | Sequence[str] | None = "e5b1f08c3a92"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ACTIVE = sa.text("state IN ('held', 'confirmed')")


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("counsellor_since", sa.DateTime(timezone=True), nullable=True))

    op.create_table(
        "counsellor_profiles",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("fee_bdt", sa.Integer(), nullable=False),
        sa.Column("session_minutes", sa.Integer(), nullable=False),
        sa.Column("languages", sa.JSON(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_counsellor_profiles_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_counsellor_profiles")),
    )

    op.create_table(
        "counsellor_availability",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("counsellor_id", sa.Integer(), nullable=False),
        sa.Column("weekday", sa.Integer(), nullable=False),
        sa.Column("start_local", sa.Time(), nullable=False),
        sa.Column("end_local", sa.Time(), nullable=False),
        sa.ForeignKeyConstraint(
            ["counsellor_id"],
            ["users.id"],
            name=op.f("fk_counsellor_availability_counsellor_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_counsellor_availability")),
    )
    op.create_index(
        op.f("ix_counsellor_availability_counsellor_id"),
        "counsellor_availability",
        ["counsellor_id"],
    )

    op.create_table(
        "counsellor_time_off",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("counsellor_id", sa.Integer(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["counsellor_id"],
            ["users.id"],
            name=op.f("fk_counsellor_time_off_counsellor_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_counsellor_time_off")),
    )
    op.create_index(
        op.f("ix_counsellor_time_off_counsellor_id"), "counsellor_time_off", ["counsellor_id"]
    )

    op.create_table(
        "counselling_bookings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("parent_id", sa.Integer(), nullable=False),
        sa.Column("child_id", sa.Integer(), nullable=False),
        sa.Column("counsellor_id", sa.Integer(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("state", sa.String(length=24), nullable=False),
        sa.Column("reason_text", sa.Text(), nullable=True),
        sa.Column("share_brief", sa.Boolean(), nullable=False),
        sa.Column("brief_json", sa.JSON(), nullable=True),
        sa.Column("fee_snapshot", sa.Integer(), nullable=False),
        sa.Column("payment", sa.String(length=16), nullable=False),
        sa.Column("waived_reason", sa.String(length=16), nullable=True),
        sa.Column("charge_id", sa.Integer(), nullable=True),
        sa.Column("room_name", sa.String(length=40), nullable=False),
        sa.Column("hold_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("outcome_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reminded_60_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reminded_15_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("problems_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["parent_id"],
            ["users.id"],
            name=op.f("fk_counselling_bookings_parent_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["child_id"],
            ["children.id"],
            name=op.f("fk_counselling_bookings_child_id_children"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["counsellor_id"],
            ["users.id"],
            name=op.f("fk_counselling_bookings_counsellor_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["charge_id"],
            ["caas_charges.id"],
            name=op.f("fk_counselling_bookings_charge_id_caas_charges"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_counselling_bookings")),
        sa.UniqueConstraint("charge_id", name=op.f("uq_counselling_bookings_charge_id")),
        sa.UniqueConstraint("room_name", name=op.f("uq_counselling_bookings_room_name")),
    )
    op.create_index(
        op.f("ix_counselling_bookings_counsellor_id"), "counselling_bookings", ["counsellor_id"]
    )
    op.create_index(
        "ix_counselling_bookings_parent_starts", "counselling_bookings", ["parent_id", "starts_at"]
    )
    op.create_index(
        "ix_counselling_bookings_state_starts", "counselling_bookings", ["state", "starts_at"]
    )
    # One active booking per counsellor per start time (§3.3): the database decides a race.
    op.create_index(
        "uq_counselling_bookings_active_slot",
        "counselling_bookings",
        ["counsellor_id", "starts_at"],
        unique=True,
        sqlite_where=_ACTIVE,
        postgresql_where=_ACTIVE,
    )

    op.create_table(
        "booking_credits",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("parent_id", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("charge_id", sa.Integer(), nullable=True),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("booking_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["parent_id"],
            ["users.id"],
            name=op.f("fk_booking_credits_parent_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["charge_id"],
            ["caas_charges.id"],
            name=op.f("fk_booking_credits_charge_id_caas_charges"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["booking_id"],
            ["counselling_bookings.id"],
            name=op.f("fk_booking_credits_booking_id_counselling_bookings"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_booking_credits")),
        sa.UniqueConstraint("charge_id", name=op.f("uq_booking_credits_charge_id")),
    )
    op.create_index(op.f("ix_booking_credits_parent_id"), "booking_credits", ["parent_id"])
    op.create_index(op.f("ix_booking_credits_booking_id"), "booking_credits", ["booking_id"])

    op.create_table(
        "call_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("booking_id", sa.Integer(), nullable=False),
        sa.Column("event_id", sa.String(length=64), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("participant", sa.String(length=12), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["booking_id"],
            ["counselling_bookings.id"],
            name=op.f("fk_call_events_booking_id_counselling_bookings"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_call_events")),
        sa.UniqueConstraint("event_id", name=op.f("uq_call_events_event_id")),
    )
    op.create_index(op.f("ix_call_events_booking_id"), "call_events", ["booking_id"])

    op.create_table(
        "counselling_notes",
        sa.Column("booking_id", sa.Integer(), nullable=False),
        sa.Column("author_id", sa.Integer(), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("author_name", sa.String(length=120), nullable=False),
        sa.Column("author_registration_no", sa.String(length=60), nullable=True),
        sa.Column("author_specialty", sa.String(length=120), nullable=True),
        sa.Column("author_organisation", sa.String(length=200), nullable=True),
        sa.Column("timeline_log_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["booking_id"],
            ["counselling_bookings.id"],
            name=op.f("fk_counselling_notes_booking_id_counselling_bookings"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["author_id"],
            ["users.id"],
            name=op.f("fk_counselling_notes_author_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["timeline_log_id"],
            ["logs.id"],
            name=op.f("fk_counselling_notes_timeline_log_id_logs"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("booking_id", name=op.f("pk_counselling_notes")),
    )


def downgrade() -> None:
    op.drop_table("counselling_notes")
    op.drop_index(op.f("ix_call_events_booking_id"), table_name="call_events")
    op.drop_table("call_events")
    op.drop_index(op.f("ix_booking_credits_booking_id"), table_name="booking_credits")
    op.drop_index(op.f("ix_booking_credits_parent_id"), table_name="booking_credits")
    op.drop_table("booking_credits")
    op.drop_index("uq_counselling_bookings_active_slot", table_name="counselling_bookings")
    op.drop_index("ix_counselling_bookings_state_starts", table_name="counselling_bookings")
    op.drop_index("ix_counselling_bookings_parent_starts", table_name="counselling_bookings")
    op.drop_index(op.f("ix_counselling_bookings_counsellor_id"), table_name="counselling_bookings")
    op.drop_table("counselling_bookings")
    op.drop_index(op.f("ix_counsellor_time_off_counsellor_id"), table_name="counsellor_time_off")
    op.drop_table("counsellor_time_off")
    op.drop_index(
        op.f("ix_counsellor_availability_counsellor_id"), table_name="counsellor_availability"
    )
    op.drop_table("counsellor_availability")
    op.drop_table("counsellor_profiles")
    with op.batch_alter_table("users") as batch:
        batch.drop_column("counsellor_since")
