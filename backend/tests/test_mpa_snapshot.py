"""Published MPA snapshot: Brittany contours, UNESCO sites, retained attributes."""

from __future__ import annotations

from app.services.mpa_snapshot import catalog, load_snapshot, mpas_at


def test_snapshot_counts_and_the_retained_contour_is_not_drawn():
    index = load_snapshot()
    counts = catalog()
    assert counts.protectedseas == 32857
    assert counts.protectedseas_without_contour == 2038
    assert counts.unesco == 50
    assert counts.natura2000 == 0
    assert counts.natura2000_integrated is False
    assert "CC BY 4.0" in counts.natura2000_licence
    assert "not included" in counts.natura2000_licence
    drawn = {area.source: 0 for area in index.areas}
    for area in index.areas:
        drawn[area.source] += 1
        assert area.contour_withheld is False
        assert area.geom is not None
    assert drawn == {"protectedseas": 94, "unesco": 50}
    retained = [area for area in index.withheld if area.source_id == "AIFRA646"]
    assert len(retained) == 1
    assert retained[0].contour_withheld is True
    assert retained[0].geom is None
    assert all(area.source_id != "AIFRA646" for area in index.areas)


def test_lorient_context_names_a_local_protectedseas_site():
    areas = mpas_at(-3.37, 47.75, region="Brittany")
    assert "Rade de Lorient" in [area.name for area in areas]
    assert {area.source for area in areas} == {"protectedseas"}


def test_unesco_porto_is_a_separate_source():
    areas = mpas_at(8.596866451, 42.32010441)
    names = [area.name for area in areas if area.source == "unesco"]
    assert any(name.startswith("Gulf of Porto") for name in names)
