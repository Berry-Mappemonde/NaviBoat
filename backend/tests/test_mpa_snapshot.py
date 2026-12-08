"""Published MPA snapshot: UNESCO sites only. ProtectedSeas stays unpublished."""

from __future__ import annotations

from app.services.mpa_snapshot import (
    catalog,
    load_snapshot,
    mpas_at,
    protectedseas_redistribution_enabled,
)


def test_public_snapshot_is_unesco_only():
    assert protectedseas_redistribution_enabled() is False
    index = load_snapshot()
    counts = catalog()
    assert counts.protectedseas == 0
    assert counts.protectedseas_without_contour == 0
    assert counts.unesco == 50
    assert counts.natura2000 == 0
    assert counts.natura2000_integrated is False
    assert "CC BY 4.0" in counts.natura2000_licence
    assert "not included" in counts.natura2000_licence
    assert index.withheld == ()
    assert {area.source for area in index.areas} == {"unesco"}
    assert len(index.areas) == 50
    assert all(area.contour_withheld is False and area.geom is not None for area in index.areas)
    assert all(area.source_id != "AIFRA646" for area in index.areas)


def test_lorient_publishes_no_protectedseas_area():
    assert mpas_at(-3.37, 47.75, region="Brittany") == []


def test_unesco_porto_is_a_separate_source():
    areas = mpas_at(8.596866451, 42.32010441)
    names = [area.name for area in areas if area.source == "unesco"]
    assert any(name.startswith("Gulf of Porto") for name in names)
