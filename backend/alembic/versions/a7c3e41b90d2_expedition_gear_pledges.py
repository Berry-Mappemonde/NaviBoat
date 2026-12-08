"""Sandbox pledges for expedition gear funded in kind.

Revision ID: a7c3e41b90d2
Revises: f83a91bc56d2
"""

import sqlalchemy as sa
from alembic import op

revision = "a7c3e41b90d2"
down_revision = "f83a91bc56d2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "expedition_gear_pledges",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.String(128), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("paypal_order_id", sa.String(64), nullable=True),
        sa.Column("paypal_capture_id", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("amount_minor > 0", name="ck_expedition_gear_pledge_amount"),
        sa.CheckConstraint(
            "status IN ('pending', 'captured')",
            name="ck_expedition_gear_pledge_status",
        ),
    )
    op.create_index(
        "ix_expedition_gear_pledges_project_id",
        "expedition_gear_pledges",
        ["project_id"],
    )
    op.create_index(
        "ix_expedition_gear_pledges_paypal_order_id",
        "expedition_gear_pledges",
        ["paypal_order_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_expedition_gear_pledges_paypal_order_id",
        table_name="expedition_gear_pledges",
    )
    op.drop_index(
        "ix_expedition_gear_pledges_project_id",
        table_name="expedition_gear_pledges",
    )
    op.drop_table("expedition_gear_pledges")
