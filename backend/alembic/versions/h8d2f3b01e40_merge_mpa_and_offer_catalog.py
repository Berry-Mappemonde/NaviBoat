"""Merge MPA and offer-catalog Alembic heads.

Revision ID: h8d2f3b01e40
Revises: e4b7a91c2d08, g7c1e4a92b30
Create Date: 2026-12-08 08:50:00

Restores a single head after PR #27 MPA merge and main offer-catalog migration.
"""

from collections.abc import Sequence

revision: str = "h8d2f3b01e40"
down_revision: str | Sequence[str] | None = (
    "e4b7a91c2d08",
    "g7c1e4a92b30",
)
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """No schema change: merge point only."""


def downgrade() -> None:
    """No schema change: merge point only."""
