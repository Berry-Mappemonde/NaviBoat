"""Record an MPA source and allow a retained contour.

Revision ID: c7e2a91d4b18
Revises: f83a91bc56d2
Create Date: 2026-12-07 08:40:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c7e2a91d4b18"
down_revision: str | None = "f83a91bc56d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _geom_nullable(nullable: bool) -> None:
    if op.get_bind().dialect.name == "postgresql":
        action = "DROP NOT NULL" if nullable else "SET NOT NULL"
        op.execute(sa.text(f"ALTER TABLE mpas ALTER COLUMN geom {action}"))
        return
    with op.batch_alter_table("mpas") as batch:
        batch.alter_column("geom", existing_type=sa.Text(), nullable=nullable)


def upgrade() -> None:
    op.add_column(
        "mpas",
        sa.Column(
            "source",
            sa.String(length=32),
            nullable=False,
            server_default="blue-intelligence",
        ),
    )
    op.add_column(
        "mpas",
        sa.Column(
            "contour_withheld",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    _geom_nullable(True)


def downgrade() -> None:
    op.execute(
        sa.text("DELETE FROM port_mpa WHERE mpa_id IN (SELECT id FROM mpas WHERE geom IS NULL)")
    )
    op.execute(sa.text("DELETE FROM mpas WHERE geom IS NULL"))
    _geom_nullable(False)
    op.drop_column("mpas", "contour_withheld")
    op.drop_column("mpas", "source")
