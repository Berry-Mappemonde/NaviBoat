"""Keep Mode A assistant simulations out of shared inventory and settlement."""

import sqlalchemy as sa
from alembic import op

revision = "bb9c84fd7a36"
down_revision = "h8d2f3b01e40"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mode_a_demo_reservations",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("offer_id", sa.String(64), sa.ForeignKey("offers.id"), nullable=False),
        sa.Column("seats", sa.Integer(), nullable=False),
        sa.Column("total_amount_cents", sa.BigInteger(), nullable=False),
        sa.Column("simulated_reference", sa.String(128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("seats BETWEEN 1 AND 3", name="ck_mode_a_demo_seats"),
        sa.CheckConstraint("total_amount_cents > 0", name="ck_mode_a_demo_total"),
    )


def downgrade() -> None:
    op.drop_table("mode_a_demo_reservations")
