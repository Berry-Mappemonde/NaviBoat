"""Blue Intelligence GeoJSON → database ETL."""

from app.ingest.blue_intelligence.pipeline import run_ingest

__all__ = ["run_ingest"]
