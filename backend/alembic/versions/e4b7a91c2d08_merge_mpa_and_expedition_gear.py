"""Merge MPA and expedition-gear Alembic heads.

Revision ID: e4b7a91c2d08
Revises: a7c3e41b90d2, c7e2a91d4b18
Create Date: 2026-12-08 06:10:00

PR #26 and the MPA branch both revised f83a91bc56d2. This empty merge
restores a single head. It changes no schema.
"""

from collections.abc import Sequence

revision: str = "e4b7a91c2d08"
down_revision: str | Sequence[str] | None = (
    "a7c3e41b90d2",
    "c7e2a91d4b18",
)
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """No schema change: merge point only."""


def downgrade() -> None:
    """No schema change: merge point only."""
