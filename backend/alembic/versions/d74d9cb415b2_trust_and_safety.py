"""Add booking trust records and demo maritime safety alerts."""

import sqlalchemy as sa
from alembic import op

revision = "d74d9cb415b2"
down_revision = "c601ac7e50d6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "messages",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("thread_id", sa.String(length=64), nullable=False),
        sa.Column("offer_id", sa.String(length=64), nullable=False),
        sa.Column("booking_id", sa.String(length=64), nullable=True),
        sa.Column("sender_user_id", sa.String(length=64), nullable=False),
        sa.Column("recipient_user_id", sa.String(length=64), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("sender_user_id <> recipient_user_id", name="ck_messages_participants"),
        sa.ForeignKeyConstraint(
            ["booking_id"],
            ["bookings.id"],
        ),
        sa.ForeignKeyConstraint(
            ["offer_id"],
            ["offers.id"],
        ),
        sa.ForeignKeyConstraint(
            ["recipient_user_id"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["sender_user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_messages_recipient_id", "messages", ["recipient_user_id", "id"], unique=False
    )
    op.create_index("ix_messages_sender_id", "messages", ["sender_user_id", "id"], unique=False)
    op.create_index("ix_messages_thread_id_id", "messages", ["thread_id", "id"], unique=False)
    op.create_table(
        "reviews",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("booking_id", sa.String(length=64), nullable=False),
        sa.Column("reviewer_user_id", sa.String(length=64), nullable=False),
        sa.Column("reviewee_user_id", sa.String(length=64), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("role IN ('guest', 'skipper_owner')", name="ck_reviews_role"),
        sa.CheckConstraint("rating BETWEEN 1 AND 5", name="ck_reviews_rating"),
        sa.CheckConstraint("reviewer_user_id <> reviewee_user_id", name="ck_reviews_participants"),
        sa.ForeignKeyConstraint(
            ["booking_id"],
            ["bookings.id"],
        ),
        sa.ForeignKeyConstraint(
            ["reviewee_user_id"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("booking_id", "reviewer_user_id", name="uq_reviews_booking_reviewer"),
    )
    op.create_table(
        "check_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("booking_id", sa.String(length=64), nullable=False),
        sa.Column("phase", sa.String(length=9), nullable=False),
        sa.Column("photo_refs_json", sa.JSON(), nullable=False),
        sa.Column("checklist_json", sa.JSON(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("recorded_by", sa.String(length=64), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("phase IN ('check_in', 'check_out')", name="ck_check_events_phase"),
        sa.ForeignKeyConstraint(
            ["booking_id"],
            ["bookings.id"],
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "booking_id", "recorded_by", "phase", name="uq_check_events_booking_actor_phase"
        ),
    )
    op.create_table(
        "check_event_photos",
        sa.Column("id", sa.String(length=32), nullable=False),
        sa.Column("check_event_id", sa.Integer(), nullable=False),
        sa.Column("media_type", sa.String(length=16), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.ForeignKeyConstraint(
            ["check_event_id"],
            ["check_events.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_check_event_photos_check_event_id"),
        "check_event_photos",
        ["check_event_id"],
        unique=False,
    )
    op.create_table(
        "contracts",
        sa.Column("booking_id", sa.String(length=64), nullable=False),
        sa.Column("legal_mode", sa.String(length=24), nullable=False),
        sa.Column("contract_sha256", sa.String(length=64), nullable=False),
        sa.Column("terms_text", sa.Text(), nullable=False),
        sa.Column("signed_by_guest_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("signed_by_host_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "weather_clause_triggered", sa.Boolean(), server_default=sa.false(), nullable=False
        ),
        sa.Column("weather_trigger_type", sa.String(length=24), nullable=True),
        sa.Column("weather_notice_reference", sa.String(length=512), nullable=True),
        sa.CheckConstraint("legal_mode = 'commercial_charter'", name="ck_contracts_legal_mode"),
        sa.CheckConstraint(
            "weather_trigger_type IS NULL OR weather_trigger_type IN "
            "('bms', 'named_storm', 'government_warning')",
            name="ck_contracts_weather_type",
        ),
        sa.CheckConstraint(
            "(weather_clause_triggered AND weather_trigger_type IS NOT NULL "
            "AND weather_notice_reference IS NOT NULL) OR "
            "(NOT weather_clause_triggered AND weather_trigger_type IS NULL "
            "AND weather_notice_reference IS NULL)",
            name="ck_contracts_weather_trigger",
        ),
        sa.CheckConstraint("length(contract_sha256) = 64", name="ck_contracts_sha256"),
        sa.ForeignKeyConstraint(
            ["booking_id"],
            ["bookings.id"],
        ),
        sa.PrimaryKeyConstraint("booking_id"),
    )
    op.create_table(
        "emergency_alerts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("voyage_id", sa.String(length=64), nullable=False),
        sa.Column("leg_index", sa.Integer(), nullable=False),
        sa.Column("triggered_by", sa.String(length=64), nullable=False),
        sa.Column("lat", sa.Float(), nullable=False),
        sa.Column("lon", sa.Float(), nullable=False),
        sa.Column("last_known_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("contacts_notified_json", sa.JSON(), nullable=False),
        sa.Column("demo_mode", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("demo_mode", name="ck_emergency_alerts_demo_mode"),
        sa.CheckConstraint("lat BETWEEN -90 AND 90", name="ck_emergency_alerts_lat"),
        sa.CheckConstraint("leg_index >= 0", name="ck_emergency_alerts_leg_index"),
        sa.CheckConstraint("lon BETWEEN -180 AND 180", name="ck_emergency_alerts_lon"),
        sa.ForeignKeyConstraint(
            ["triggered_by"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["voyage_id"],
            ["voyages.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_emergency_alerts_voyage_leg",
        "emergency_alerts",
        ["voyage_id", "leg_index"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_emergency_alerts_voyage_leg", table_name="emergency_alerts")
    op.drop_table("emergency_alerts")
    op.drop_table("contracts")
    op.drop_index(op.f("ix_check_event_photos_check_event_id"), table_name="check_event_photos")
    op.drop_table("check_event_photos")
    op.drop_table("check_events")
    op.drop_table("reviews")
    op.drop_index("ix_messages_thread_id_id", table_name="messages")
    op.drop_index("ix_messages_sender_id", table_name="messages")
    op.drop_index("ix_messages_recipient_id", table_name="messages")
    op.drop_table("messages")
