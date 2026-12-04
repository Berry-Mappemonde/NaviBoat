"""geo_blue_intelligence_tables

Revision ID: c4f8a1e92b10
Revises: 9b8573622a02
Create Date: 2026-12-02 19:45:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c4f8a1e92b10"
down_revision: str | Sequence[str] | None = "9b8573622a02"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _geom_column(name: str, geom_kind: str) -> sa.Column:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        from geoalchemy2 import Geometry

        return sa.Column(name, Geometry(geom_kind, srid=4326), nullable=False)
    return sa.Column(name, sa.Text(), nullable=False)


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    if is_pg:
        op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
        op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    op.create_table(
        "mpas",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("source_id", sa.String(length=128), nullable=False),
        sa.Column("name", sa.String(length=512), nullable=False),
        sa.Column("source_version", sa.String(length=64), nullable=False),
        _geom_column("geom", "MULTIPOLYGON"),
        sa.Column("properties_json", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_id"),
    )
    op.create_table(
        "eezs",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("source_id", sa.String(length=128), nullable=False),
        sa.Column("name", sa.String(length=512), nullable=False),
        sa.Column("source_version", sa.String(length=64), nullable=False),
        _geom_column("geom", "MULTIPOLYGON"),
        sa.Column("properties_json", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_id"),
    )
    op.create_table(
        "geo_ingest_runs",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("source_version", sa.String(length=64), nullable=False),
        sa.Column("entity_kind", sa.String(length=32), nullable=False),
        sa.Column("record_count", sa.BigInteger(), nullable=False),
        sa.Column("checksum_sha256", sa.String(length=64), nullable=False),
        sa.Column("ingested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("strict_mode", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "port_mpa",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("port_id", sa.String(length=64), nullable=False),
        sa.Column("mpa_id", sa.String(length=64), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["mpa_id"], ["mpas.id"]),
        sa.ForeignKeyConstraint(["port_id"], ["ports.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("port_id", "mpa_id", name="uq_port_mpa"),
    )
    op.create_table(
        "port_eez",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("port_id", sa.String(length=64), nullable=False),
        sa.Column("eez_id", sa.String(length=64), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["eez_id"], ["eezs.id"]),
        sa.ForeignKeyConstraint(["port_id"], ["ports.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("port_id", "eez_id", name="uq_port_eez"),
    )

    if is_pg:
        op.execute("CREATE INDEX ix_mpas_geom_gist ON mpas USING gist (geom)")
        op.execute("CREATE INDEX ix_eezs_geom_gist ON eezs USING gist (geom)")
        op.execute("CREATE INDEX ix_ports_name_trgm ON ports USING gin (name gin_trgm_ops)")


def downgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    if is_pg:
        op.execute("DROP INDEX IF EXISTS ix_ports_name_trgm")
        op.execute("DROP INDEX IF EXISTS ix_eezs_geom_gist")
        op.execute("DROP INDEX IF EXISTS ix_mpas_geom_gist")

    op.drop_table("port_eez")
    op.drop_table("port_mpa")
    op.drop_table("geo_ingest_runs")
    op.drop_table("eezs")
    op.drop_table("mpas")
