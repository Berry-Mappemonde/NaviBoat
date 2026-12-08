"""Label catalogue rows and allow unpublished expedition prices.

Revision ID: g7c1e4a92b30
Revises: f83a91bc56d2
Create Date: 2026-12-07 07:10:00.000000

"""

import sqlalchemy as sa
from alembic import op

revision = "g7c1e4a92b30"
down_revision = "f83a91bc56d2"
branch_labels = None
depends_on = None

MODE_A = (
    "legal_mode <> 'co_navigation' OR ("
    "daily_cost_cap_per_person_cents IS NOT NULL AND daily_cost_cap_per_person_cents > 0 "
    "AND zero_profit_acknowledged AND skipper_equal_share AND deposit_amount_cents IS NULL "
    "AND NOT commercial_invoice_requested AND NOT price_on_request"
    ") OR ("
    "price_on_request AND base_amount_cents = 0 AND daily_cost_cap_per_person_cents IS NULL "
    "AND zero_profit_acknowledged AND skipper_equal_share AND deposit_amount_cents IS NULL "
    "AND NOT commercial_invoice_requested"
    ")"
)
MODE_B = (
    "legal_mode <> 'commercial_charter' OR NOT is_active OR ("
    "NOT price_on_request AND nuc_flag IS TRUE AND "
    "passenger_liability_insurance_ref IS NOT NULL"
    ") OR ("
    "price_on_request AND catalog_kind = 'expedition' AND base_amount_cents = 0 AND "
    "deposit_amount_cents IS NULL AND nuc_flag IS NULL AND "
    "passenger_liability_insurance_ref IS NULL"
    ")"
)
CATALOG = "catalog_kind IN ('expedition', 'example', 'publisher')"
ON_REQUEST = (
    "NOT price_on_request OR ("
    "base_amount_cents = 0 AND daily_cost_cap_per_person_cents IS NULL AND "
    "deposit_amount_cents IS NULL)"
)
OLD_MODE_A = (
    "legal_mode <> 'co_navigation' OR (daily_cost_cap_per_person_cents IS NOT NULL "
    "AND daily_cost_cap_per_person_cents > 0 AND zero_profit_acknowledged "
    "AND skipper_equal_share AND deposit_amount_cents IS NULL "
    "AND NOT commercial_invoice_requested)"
)
OLD_MODE_B = (
    "legal_mode <> 'commercial_charter' OR NOT is_active OR "
    "(nuc_flag IS TRUE AND passenger_liability_insurance_ref IS NOT NULL)"
)


def _sqlite() -> bool:
    return op.get_bind().dialect.name == "sqlite"


def _add_columns() -> None:
    columns = [
        sa.Column("catalog_kind", sa.String(16), nullable=False, server_default="publisher"),
        sa.Column("price_on_request", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("price_source", sa.Text(), nullable=True),
        sa.Column("stage_leg_id", sa.String(64), nullable=True),
    ]
    if _sqlite():
        with op.batch_alter_table("offers") as batch:
            for column in columns:
                batch.add_column(column)
            batch.create_foreign_key(
                "fk_offers_stage_leg_id", "voyage_legs", ["stage_leg_id"], ["id"]
            )
        return
    for column in columns:
        op.add_column("offers", column)
    op.create_foreign_key(
        "fk_offers_stage_leg_id", "offers", "voyage_legs", ["stage_leg_id"], ["id"]
    )


def _replace_checks(mode_a: str, mode_b: str, *, adding: bool) -> None:
    if _sqlite():
        with op.batch_alter_table("offers") as batch:
            batch.drop_constraint("ck_mode_a", type_="check")
            batch.drop_constraint("ck_mode_b", type_="check")
            if not adding:
                batch.drop_constraint("ck_offers_catalog_kind", type_="check")
                batch.drop_constraint("ck_offers_on_request", type_="check")
            batch.create_check_constraint("ck_mode_a", mode_a)
            batch.create_check_constraint("ck_mode_b", mode_b)
            if adding:
                batch.create_check_constraint("ck_offers_catalog_kind", CATALOG)
                batch.create_check_constraint("ck_offers_on_request", ON_REQUEST)
        return
    op.drop_constraint("ck_mode_a", "offers", type_="check")
    op.drop_constraint("ck_mode_b", "offers", type_="check")
    if not adding:
        op.drop_constraint("ck_offers_catalog_kind", "offers", type_="check")
        op.drop_constraint("ck_offers_on_request", "offers", type_="check")
    op.create_check_constraint("ck_mode_a", "offers", mode_a)
    op.create_check_constraint("ck_mode_b", "offers", mode_b)
    if adding:
        op.create_check_constraint("ck_offers_catalog_kind", "offers", CATALOG)
        op.create_check_constraint("ck_offers_on_request", "offers", ON_REQUEST)


def upgrade() -> None:
    _add_columns()
    op.create_index("ix_offers_stage_leg_id", "offers", ["stage_leg_id"])
    _replace_checks(MODE_A, MODE_B, adding=True)


def downgrade() -> None:
    _replace_checks(OLD_MODE_A, OLD_MODE_B, adding=False)
    op.drop_index("ix_offers_stage_leg_id", table_name="offers")
    if _sqlite():
        with op.batch_alter_table("offers") as batch:
            batch.drop_constraint("fk_offers_stage_leg_id", type_="foreignkey")
            batch.drop_column("stage_leg_id")
            batch.drop_column("price_source")
            batch.drop_column("price_on_request")
            batch.drop_column("catalog_kind")
        return
    op.drop_constraint("fk_offers_stage_leg_id", "offers", type_="foreignkey")
    op.drop_column("offers", "stage_leg_id")
    op.drop_column("offers", "price_source")
    op.drop_column("offers", "price_on_request")
    op.drop_column("offers", "catalog_kind")
