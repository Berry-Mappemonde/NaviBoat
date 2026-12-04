"""Reference catalog counts and ingest mode configuration."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class EntityKind(str, Enum):
    MARINAS = "marinas"
    PORTS_OF_ENTRY = "ports_of_entry"
    MPAS = "mpas"
    EEZS = "eezs"


REFERENCE_MARINA_COUNT = 31_780
REFERENCE_MPA_COUNT = 4_195
REFERENCE_EEZ_COUNT = 285

SRID_WGS84 = 4326
MIN_LON, MAX_LON = -180.0, 180.0
MIN_LAT, MAX_LAT = -90.0, 90.0


@dataclass(frozen=True)
class CountExpectations:
    marinas: int
    mpas: int
    eezs: int


STRICT_EXPECTATIONS = CountExpectations(
    marinas=REFERENCE_MARINA_COUNT,
    mpas=REFERENCE_MPA_COUNT,
    eezs=REFERENCE_EEZ_COUNT,
)


def expectations_for_mode(*, strict: bool, sample: bool) -> CountExpectations | None:
    """Return required counts for strict production ETL, or ``None`` to skip guards."""
    if strict:
        return STRICT_EXPECTATIONS
    if sample:
        return None
    return None
