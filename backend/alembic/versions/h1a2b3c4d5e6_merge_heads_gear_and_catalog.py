"""Merge Alembic heads for expedition gear pledges and the offer catalogue.

Revision ID: h1a2b3c4d5e6
Revises: a7c3e41b90d2, g7c1e4a92b30
Create Date: 2026-12-08 09:25:00

The two revisions were created in parallel on the same parent (f83a91bc56d2).
This empty merge revision restores a single head; it changes no schema.
"""

from collections.abc import Sequence

revision: str = "h1a2b3c4d5e6"
down_revision: str | Sequence[str] | None = ("a7c3e41b90d2", "g7c1e4a92b30")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """No schema change: merge point only."""


def downgrade() -> None:
    """No schema change: merge point only."""
