"""Dialect-aware geometry column helpers (PostGIS vs SQLite WKT text)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

try:
    from geoalchemy2 import Geometry
    from geoalchemy2.elements import WKBElement, WKTElement
except ImportError:  # pragma: no cover
    Geometry = None  # type: ignore[misc, assignment]
    WKBElement = None  # type: ignore[misc, assignment]
    WKTElement = None  # type: ignore[misc, assignment]


class WktGeometry(TypeDecorator[Any]):
    """PostGIS ``Geometry`` on PostgreSQL; WKT ``Text`` on SQLite and other dialects."""

    impl = Text
    cache_ok = True

    def __init__(self, geometry_type: str, *, srid: int = 4326) -> None:
        super().__init__()
        self.geometry_type = geometry_type
        self.srid = srid

    def load_dialect_impl(self, dialect: Any) -> Any:
        if dialect.name == "postgresql" and Geometry is not None:
            return dialect.type_descriptor(Geometry(self.geometry_type, srid=self.srid))
        return dialect.type_descriptor(Text())

    def process_bind_param(self, value: Any, dialect: Any) -> Any:
        if value is None:
            return None
        if dialect.name == "postgresql":
            if isinstance(value, str):
                return WKTElement(value, srid=self.srid)
            return value
        if WKTElement is not None and isinstance(value, WKTElement):
            return value.desc
        if WKBElement is not None and isinstance(value, WKBElement):
            return str(value)
        return str(value)

    def process_result_value(self, value: Any, dialect: Any) -> Any:
        if value is None:
            return None
        if dialect.name == "postgresql":
            return value
        return str(value)
