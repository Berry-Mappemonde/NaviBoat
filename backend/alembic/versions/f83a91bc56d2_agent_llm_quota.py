"""Store daily and per-client agent inference quota counters."""

import sqlalchemy as sa
from alembic import op

revision = "f83a91bc56d2"
down_revision = "d74d9cb415b2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agent_llm_quota",
        sa.Column("bucket", sa.String(72), primary_key=True),
        sa.Column("expires_at", sa.BigInteger(), primary_key=True),
        sa.Column("requests", sa.Integer(), nullable=False),
        sa.Column("tokens", sa.BigInteger(), nullable=False),
    )
    op.create_index("ix_agent_llm_quota_expires_at", "agent_llm_quota", ["expires_at"])


def downgrade() -> None:
    op.drop_table("agent_llm_quota")
