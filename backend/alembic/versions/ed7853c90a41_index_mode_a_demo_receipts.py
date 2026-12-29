"""Index Mode A demo receipts for oldest-first cleanup."""

from alembic import op

revision = "ed7853c90a41"
down_revision = "bb9c84fd7a36"
branch_labels = None
depends_on = None

INDEX = "ix_mode_a_demo_reservations_created_at_id"
TABLE = "mode_a_demo_reservations"


def upgrade() -> None:
    op.create_index(INDEX, TABLE, ["created_at", "id"])


def downgrade() -> None:
    op.drop_index(INDEX, table_name=TABLE)
