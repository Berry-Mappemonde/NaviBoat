"""Store NAVIGUIDE routes and sourced leg details.

Revision ID: b5a270c14d60
Revises: a46d3b9120ef
"""

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geography

revision = "b5a270c14d60"
down_revision = "a46d3b9120ef"
branch_labels = None
depends_on = None


def upgrade() -> None:
    route = Geography("LINESTRING", srid=4326, spatial_index=False).with_variant(
        sa.Text(), "sqlite"
    )
    op.add_column("voyage_legs", sa.Column("route", route))
    op.add_column("voyage_legs", sa.Column("weather_window_json", sa.JSON()))
    op.add_column("voyage_legs", sa.Column("formalities_json", sa.JSON()))
    op.add_column("voyage_legs", sa.Column("mpa_eez_alerts_json", sa.JSON()))
    op.add_column("voyage_legs", sa.Column("source_distance_nm", sa.Integer()))
    op.add_column("voyages", sa.Column("naviguide_state", sa.JSON()))


def downgrade() -> None:
    op.drop_column("voyages", "naviguide_state")
    for column in (
        "source_distance_nm",
        "mpa_eez_alerts_json",
        "formalities_json",
        "weather_window_json",
        "route",
    ):
        op.drop_column("voyage_legs", column)
