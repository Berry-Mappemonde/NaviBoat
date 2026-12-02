"""offers Mode A/B CHECK constraints, audit_log append-only, legal_mode immutability

Revision ID: c3a1f7e92d10
Revises: 9b8573622a02
Create Date: 2026-12-02 19:45:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c3a1f7e92d10"
down_revision: str | Sequence[str] | None = "9b8573622a02"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _postgres_only() -> bool:
    bind = op.get_bind()
    return bind.dialect.name == "postgresql"


def _sqlite_only() -> bool:
    bind = op.get_bind()
    return bind.dialect.name == "sqlite"


OFFER_CHECK_CONSTRAINTS: list[tuple[str, str]] = [
    ("ck_offers_base_amount_non_negative", "base_amount_cents >= 0"),
    (
        "ck_offers_daily_cap_non_negative",
        "daily_cost_cap_per_person_cents IS NULL OR daily_cost_cap_per_person_cents >= 0",
    ),
    (
        "ck_offers_deposit_non_negative",
        "deposit_amount_cents IS NULL OR deposit_amount_cents >= 0",
    ),
    (
        "ck_offer_type_mode",
        "offer_type = 'voyage_leg' OR legal_mode = 'commercial_charter'",
    ),
    (
        "ck_mode_a",
        (
            "legal_mode <> 'co_navigation' OR ("
            "daily_cost_cap_per_person_cents > 0 AND "
            "zero_profit_acknowledged AND skipper_equal_share AND "
            "deposit_amount_cents IS NULL)"
        ),
    ),
    (
        "ck_mode_b",
        (
            "legal_mode <> 'commercial_charter' OR ("
            "nuc_flag IS TRUE AND passenger_liability_insurance_ref IS NOT NULL)"
        ),
    ),
    (
        "ck_voyage_leg",
        (
            "offer_type <> 'voyage_leg' OR ("
            "origin_port_id IS NOT NULL AND dest_port_id IS NOT NULL AND voyage_id IS NOT NULL)"
        ),
    ),
]


def _add_offer_check_constraints() -> None:
    if _sqlite_only():
        with op.batch_alter_table("offers") as batch_op:
            for name, sqltext in OFFER_CHECK_CONSTRAINTS:
                batch_op.create_check_constraint(name, sqltext)
        return
    for name, sqltext in OFFER_CHECK_CONSTRAINTS:
        op.create_check_constraint(name, "offers", sqltext)


def _drop_offer_check_constraints() -> None:
    if _sqlite_only():
        with op.batch_alter_table("offers") as batch_op:
            for name, _ in reversed(OFFER_CHECK_CONSTRAINTS):
                batch_op.drop_constraint(name, type_="check")
        return
    for name, _ in reversed(OFFER_CHECK_CONSTRAINTS):
        op.drop_constraint(name, "offers", type_="check")


def upgrade() -> None:
    op.create_table(
        "audit_log",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("sequence_no", sa.BigInteger(), nullable=False),
        sa.Column("actor_id", sa.String(length=128), nullable=True),
        sa.Column("action", sa.String(length=128), nullable=False),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("entity_id", sa.String(length=128), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("prev_hash", sa.String(length=64), nullable=False),
        sa.Column("entry_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("sequence_no"),
    )
    op.create_index(op.f("ix_audit_log_sequence_no"), "audit_log", ["sequence_no"], unique=True)

    _add_offer_check_constraints()

    if _postgres_only():
        op.execute(
            """
            CREATE OR REPLACE FUNCTION audit_log_deny_mutation()
            RETURNS TRIGGER AS $$
            BEGIN
              RAISE EXCEPTION 'audit_log is append-only';
            END;
            $$ LANGUAGE plpgsql;
            """
        )
        op.execute(
            """
            CREATE TRIGGER audit_log_no_update
              BEFORE UPDATE ON audit_log
              FOR EACH ROW EXECUTE FUNCTION audit_log_deny_mutation();
            """
        )
        op.execute(
            """
            CREATE TRIGGER audit_log_no_delete
              BEFORE DELETE ON audit_log
              FOR EACH ROW EXECUTE FUNCTION audit_log_deny_mutation();
            """
        )
        op.execute(
            """
            CREATE OR REPLACE FUNCTION offers_legal_mode_immutable_when_published()
            RETURNS TRIGGER AS $$
            BEGIN
              IF OLD.is_active IS TRUE AND NEW.legal_mode IS DISTINCT FROM OLD.legal_mode THEN
                RAISE EXCEPTION 'legal_mode is immutable after publication';
              END IF;
              RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
            """
        )
        op.execute(
            """
            CREATE TRIGGER offers_legal_mode_immutable
              BEFORE UPDATE ON offers
              FOR EACH ROW
              EXECUTE FUNCTION offers_legal_mode_immutable_when_published();
            """
        )


def downgrade() -> None:
    if _postgres_only():
        op.execute("DROP TRIGGER IF EXISTS offers_legal_mode_immutable ON offers")
        op.execute("DROP FUNCTION IF EXISTS offers_legal_mode_immutable_when_published()")
        op.execute("DROP TRIGGER IF EXISTS audit_log_no_delete ON audit_log")
        op.execute("DROP TRIGGER IF EXISTS audit_log_no_update ON audit_log")
        op.execute("DROP FUNCTION IF EXISTS audit_log_deny_mutation()")

    _drop_offer_check_constraints()

    op.drop_index(op.f("ix_audit_log_sequence_no"), table_name="audit_log")
    op.drop_table("audit_log")
