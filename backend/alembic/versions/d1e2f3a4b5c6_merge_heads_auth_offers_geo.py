"""Merge Alembic heads from PR #6 (auth), PR #7 (offers/audit) and PR #8 (geo).

Revision ID: d1e2f3a4b5c6
Revises: c3a1f7e92d10, c4f8a1e92b10, c4f8a9012b11
Create Date: 2026-12-03 22:40:59

The three revisions were created in parallel on the same parent (9b8573622a02).
This empty merge revision restores a single head; it changes no schema.
"""

from collections.abc import Sequence

revision: str = "d1e2f3a4b5c6"
down_revision: str | Sequence[str] | None = (
    "c3a1f7e92d10",
    "c4f8a1e92b10",
    "c4f8a9012b11",
)
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """No schema change: merge point only."""


def downgrade() -> None:
    """No schema change: merge point only."""
