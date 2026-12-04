"""Identity, fleet, compliance reviews and durable offer publication.

Revision ID: e2b7f4a19c30
Revises: d1e2f3a4b5c6
"""

import sqlalchemy as sa
from alembic import op

revision = "e2b7f4a19c30"
down_revision = "d1e2f3a4b5c6"
branch_labels = None
depends_on = None

MODE_A = (
    "legal_mode <> 'co_navigation' OR (daily_cost_cap_per_person_cents IS NOT NULL "
    "AND daily_cost_cap_per_person_cents > 0 AND zero_profit_acknowledged "
    "AND skipper_equal_share AND deposit_amount_cents IS NULL "
    "AND NOT commercial_invoice_requested)"
)
MODE_B = (
    "legal_mode <> 'commercial_charter' OR NOT is_active OR "
    "(nuc_flag IS TRUE AND passenger_liability_insurance_ref IS NOT NULL)"
)
OLD_MODE_A = (
    "legal_mode <> 'co_navigation' OR (daily_cost_cap_per_person_cents > 0 "
    "AND zero_profit_acknowledged AND skipper_equal_share AND deposit_amount_cents IS NULL)"
)
OLD_MODE_B = (
    "legal_mode <> 'commercial_charter' OR "
    "(nuc_flag IS TRUE AND passenger_liability_insurance_ref IS NOT NULL)"
)


def _record_columns() -> tuple:
    return (
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True)),
    )


def upgrade() -> None:
    op.create_table(
        "vessels",
        *_record_columns(),
        sa.Column("owner_id", sa.String(64), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("registration_number", sa.String(128), nullable=False),
        sa.Column("flag_state", sa.String(2), nullable=False),
        sa.Column("nuc_verified", sa.Boolean, nullable=False),
        sa.Column("nuc_verified_at", sa.DateTime(timezone=True)),
        sa.Column("metadata", sa.JSON, nullable=False),
    )
    op.create_table(
        "skipper_credentials",
        *_record_columns(),
        sa.Column("user_id", sa.String(64), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("credential_type", sa.String(14), nullable=False),
        sa.Column("reference_number", sa.String(128), nullable=False),
        sa.Column("issued_at", sa.Date, nullable=False),
        sa.Column("expires_at", sa.Date, nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True)),
        sa.Column("verified_by", sa.String(64), sa.ForeignKey("users.id")),
        sa.CheckConstraint(
            "credential_type IN ('capitaine_200', 'bacpn', 'titre_etranger')",
            name="ck_skipper_credential_type",
        ),
        sa.CheckConstraint("expires_at > issued_at", name="ck_skipper_credential_period"),
    )
    op.create_table(
        "skipper_credential_grants",
        sa.Column(
            "credential_id",
            sa.String(64),
            sa.ForeignKey("skipper_credentials.id"),
            primary_key=True,
        ),
        sa.Column("publisher_id", sa.String(64), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("granted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
    )
    op.create_index(
        "ix_skipper_credential_grants_publisher_id", "skipper_credential_grants", ["publisher_id"]
    )
    op.create_table(
        "insurance_policies",
        *_record_columns(),
        sa.Column("vessel_id", sa.String(64), sa.ForeignKey("vessels.id"), nullable=False),
        sa.Column("provider", sa.String(200), nullable=False),
        sa.Column("policy_number", sa.String(256), nullable=False),
        sa.Column("passenger_liability_covered", sa.Boolean, nullable=False),
        sa.Column("valid_from", sa.Date, nullable=False),
        sa.Column("valid_until", sa.Date, nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("valid_until >= valid_from", name="ck_insurance_policy_period"),
    )
    op.create_table(
        "nautical_cvs",
        *_record_columns(),
        sa.Column("user_id", sa.String(64), sa.ForeignKey("users.id"), nullable=False, unique=True),
        sa.Column("summary", sa.Text, nullable=False),
        sa.Column("miles_logged", sa.BigInteger, nullable=False),
        sa.Column("id_verified_at", sa.DateTime(timezone=True)),
        sa.Column("cv_verified_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("miles_logged >= 0", name="ck_nautical_cv_miles"),
    )
    op.create_table(
        "documents",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("owner_user_id", sa.String(64), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("entity_type", sa.String(18), nullable=False),
        sa.Column("entity_id", sa.String(64), nullable=False),
        sa.Column("doc_kind", sa.String(19), nullable=False),
        sa.Column("target_revision", sa.Integer, nullable=False),
        sa.Column("storage_key", sa.String(96), nullable=False, unique=True),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("rejection_reason", sa.Text),
        sa.Column("reviewed_by", sa.String(64), sa.ForeignKey("users.id")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("uploaded_at", sa.DateTime(timezone=True)),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True)),
        sa.Column("content", sa.LargeBinary),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')", name="ck_document_status"
        ),
        sa.CheckConstraint(
            "status <> 'rejected' OR rejection_reason IS NOT NULL", name="ck_document_rejection"
        ),
    )

    for table, column in (
        ("vessels", "owner_id"),
        ("skipper_credentials", "user_id"),
        ("insurance_policies", "vessel_id"),
        ("documents", "owner_user_id"),
        ("documents", "status"),
    ):
        op.create_index(f"ix_{table}_{column}", table, [column])

    with op.batch_alter_table("offers") as batch:
        for field, target in (
            ("owner_id", "users"),
            ("vessel_id", "vessels"),
            ("skipper_credential_id", "skipper_credentials"),
            ("insurance_policy_id", "insurance_policies"),
        ):
            batch.add_column(sa.Column(field, sa.String(64)))
            batch.create_foreign_key(f"fk_offers_{field}", target, [field], ["id"])
        batch.create_index("ix_offers_owner_id", ["owner_id"])
        batch.add_column(sa.Column("published_at", sa.DateTime(timezone=True)))
        batch.add_column(
            sa.Column(
                "commercial_invoice_requested",
                sa.Boolean,
                nullable=False,
                server_default=sa.false(),
            )
        )
        batch.drop_constraint("ck_mode_a", type_="check")
        batch.drop_constraint("ck_mode_b", type_="check")
        batch.create_check_constraint("ck_mode_a", MODE_A)
        batch.create_check_constraint("ck_mode_b", MODE_B)

    with op.batch_alter_table("bookings") as batch:
        batch.add_column(sa.Column("guest_user_id", sa.String(64)))
        batch.create_foreign_key("fk_bookings_guest_user_id", "users", ["guest_user_id"], ["id"])
        batch.create_index("ix_bookings_guest_user_id", ["guest_user_id"])
        batch.add_column(
            sa.Column("instant_book", sa.Boolean, nullable=False, server_default=sa.false())
        )

    op.execute("UPDATE offers SET published_at = created_at WHERE is_active")
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            """
            UPDATE offers
            SET published_at = previous.first_published
            FROM (
                SELECT entity_id, min(created_at) AS first_published
                FROM audit_log
                WHERE entity_type = 'offer'
                  AND payload_json::jsonb #>> '{payload,is_active}' = 'true'
                GROUP BY entity_id
            ) previous
            WHERE offers.id = previous.entity_id AND offers.published_at IS NULL
            """
        )
        op.execute(
            """
            CREATE OR REPLACE FUNCTION offers_legal_mode_immutable_when_published()
            RETURNS TRIGGER AS $$
            BEGIN
              IF OLD.is_active OR OLD.published_at IS NOT NULL THEN
                IF NEW.legal_mode IS DISTINCT FROM OLD.legal_mode THEN
                  RAISE EXCEPTION 'legal_mode is immutable after publication';
                END IF;
                NEW.published_at := COALESCE(OLD.published_at, OLD.created_at);
              ELSIF NEW.is_active THEN
                NEW.published_at := COALESCE(NEW.published_at, CURRENT_TIMESTAMP);
              END IF;
              RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
            """
        )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            """
            CREATE OR REPLACE FUNCTION offers_legal_mode_immutable_when_published()
            RETURNS TRIGGER AS $$
            BEGIN
              IF OLD.is_active AND NEW.legal_mode IS DISTINCT FROM OLD.legal_mode THEN
                RAISE EXCEPTION 'legal_mode is immutable after publication';
              END IF;
              RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
            """
        )
    with op.batch_alter_table("bookings") as batch:
        batch.drop_column("instant_book")
        batch.drop_index("ix_bookings_guest_user_id")
        batch.drop_constraint("fk_bookings_guest_user_id", type_="foreignkey")
        batch.drop_column("guest_user_id")
    with op.batch_alter_table("offers") as batch:
        batch.drop_constraint("ck_mode_a", type_="check")
        batch.drop_constraint("ck_mode_b", type_="check")
        batch.create_check_constraint("ck_mode_a", OLD_MODE_A)
        batch.create_check_constraint("ck_mode_b", OLD_MODE_B)
        batch.drop_index("ix_offers_owner_id")
        for field in ("owner_id", "vessel_id", "skipper_credential_id", "insurance_policy_id"):
            batch.drop_constraint(f"fk_offers_{field}", type_="foreignkey")
            batch.drop_column(field)
        batch.drop_column("commercial_invoice_requested")
        batch.drop_column("published_at")
    for table in (
        "documents",
        "nautical_cvs",
        "insurance_policies",
        "skipper_credential_grants",
        "skipper_credentials",
        "vessels",
    ):
        op.drop_table(table)
