"""Index port positions and track public geospatial provenance.

Revision ID: a46d3b9120ef
Revises: e2b7f4a19c30
"""

import sqlalchemy as sa
from alembic import op

revision = "a46d3b9120ef"
down_revision = "e2b7f4a19c30"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ports", sa.Column("source_id", sa.String(128)))
    op.add_column("ports", sa.Column("source_version", sa.String(64)))
    op.create_index("ix_ports_source_id", "ports", ["source_id"], unique=True)
    op.create_index("ix_ports_name", "ports", ["name"])
    op.add_column(
        "mpas", sa.Column("is_public", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.add_column(
        "geo_ingest_runs",
        sa.Column("is_public", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            """
            ALTER TABLE ports ADD COLUMN geom geometry(Point, 4326)
            GENERATED ALWAYS AS (ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)) STORED
            """
        )
        op.execute("CREATE INDEX ix_ports_geom_gist ON ports USING gist (geom)")


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.drop_index("ix_ports_geom_gist", table_name="ports")
        op.drop_column("ports", "geom")
    op.drop_column("geo_ingest_runs", "is_public")
    op.drop_column("mpas", "is_public")
    op.drop_index("ix_ports_name", table_name="ports")
    op.drop_index("ix_ports_source_id", table_name="ports")
    op.drop_column("ports", "source_version")
    op.drop_column("ports", "source_id")
