"""SQLite EEZ tiles and harbor context. PostgreSQL keeps the PostGIS query."""

from __future__ import annotations

import math

from app.services.eez_snapshot import eezs_at
from app.services.mvt import EXTENT
from app.services.vector_tiles import render_tile, tile_frame, to_mercator
from shapely.geometry import Point, Polygon

MVT = "application/vnd.mapbox-vector-tile"


def _postgres(db_session) -> bool:
    return db_session.get_bind().dialect.name == "postgresql"


def _varint(data: bytes, index: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while True:
        byte = data[index]
        index += 1
        value |= (byte & 0x7F) << shift
        if byte < 0x80:
            return value, index
        shift += 7


def _fields(data: bytes) -> list[tuple[int, bytes | int]]:
    index = 0
    found: list[tuple[int, bytes | int]] = []
    while index < len(data):
        key, index = _varint(data, index)
        field, wire = key >> 3, key & 7
        if wire == 0:
            value, index = _varint(data, index)
            found.append((field, value))
        elif wire == 2:
            length, index = _varint(data, index)
            found.append((field, data[index : index + length]))
            index += length
        else:
            raise AssertionError(f"unsupported wire type {wire}")
    return found


def _packed(data: bytes) -> list[int]:
    index = 0
    values: list[int] = []
    while index < len(data):
        value, index = _varint(data, index)
        values.append(value)
    return values


def _zigzag(value: int) -> int:
    return (value >> 1) ^ -(value & 1)


def _rings(commands: list[int]) -> list[list[tuple[int, int]]]:
    index = 0
    cursor_x = 0
    cursor_y = 0
    rings: list[list[tuple[int, int]]] = []
    while index < len(commands):
        command = commands[index] & 7
        count = commands[index] >> 3
        index += 1
        if command == 1:
            ring: list[tuple[int, int]] = []
            for _ in range(count):
                cursor_x += _zigzag(commands[index])
                cursor_y += _zigzag(commands[index + 1])
                index += 2
                ring.append((cursor_x, cursor_y))
            rings.append(ring)
        elif command == 2:
            for _ in range(count):
                cursor_x += _zigzag(commands[index])
                cursor_y += _zigzag(commands[index + 1])
                index += 2
                rings[-1].append((cursor_x, cursor_y))
        elif command != 7 or count != 1:
            raise AssertionError((command, count))
    return rings


def _decode_polygon(tile: bytes) -> list[list[tuple[int, int]]]:
    layer_blob = next(payload for field, payload in _fields(tile) if field == 3)
    assert isinstance(layer_blob, bytes)
    layer = _fields(layer_blob)
    name = next(payload for field, payload in layer if field == 1)
    assert isinstance(name, bytes) and name == b"eezs"
    assert next(payload for field, payload in layer if field == 5) == EXTENT
    assert next(payload for field, payload in layer if field == 15) == 2
    feature_blob = next(payload for field, payload in layer if field == 2)
    assert isinstance(feature_blob, bytes)
    feature = _fields(feature_blob)
    assert next(payload for field, payload in feature if field == 3) == 3
    geometry = next(payload for field, payload in feature if field == 4)
    assert isinstance(geometry, bytes)
    return _rings(_packed(geometry))


def _xyz(longitude: float, latitude: float, zoom: int) -> tuple[int, int]:
    width = 2**zoom
    x_tile = math.floor((longitude + 180) / 360 * width)
    latitude_rad = math.radians(latitude)
    y_tile = math.floor((1 - math.asinh(math.tan(latitude_rad)) / math.pi) / 2 * width)
    return x_tile, y_tile


def test_encoded_square_uses_web_mercator_pixels():
    corners = [(7.2, 43.2), (7.5, 43.2), (7.5, 43.4), (7.2, 43.4)]
    geom = to_mercator(Polygon([*corners, corners[0]]))
    zoom = 8
    x_tile, y_tile = _xyz(7.35, 43.3, zoom)
    tile = render_tile("eezs", zoom, x_tile, y_tile, [("square", "Square EEZ", "1", geom)])
    assert b"Square EEZ" in tile
    origin_x, origin_y, span = tile_frame(zoom, x_tile, y_tile)
    expected = []
    for longitude, latitude in corners:
        projected = to_mercator(Point(longitude, latitude))
        expected.append(
            (
                int(round((projected.x - origin_x) / span * EXTENT)),
                int(round((origin_y - projected.y) / span * EXTENT)),
            )
        )
    ring = _decode_polygon(tile)[0]
    assert len(ring) == 4
    for pixel in expected:
        assert any(
            abs(pixel[0] - actual[0]) <= 1 and abs(pixel[1] - actual[1]) <= 1 for actual in ring
        )


def test_inland_point_is_outside_every_eez():
    assert eezs_at(2.4, 46.6) == []


def test_empty_mpa_table_uses_the_snapshot_on_sqlite(client, db_session):
    response = client.get("/api/geo/tiles/mpas/0/0/0.mvt")
    assert response.status_code == 200
    assert response.headers["content-type"] == MVT
    if _postgres(db_session):
        assert response.content == b""
        return
    assert b"mpas" in response.content
    assert b"Gulf of Porto" in response.content
    assert 100 < len(response.content) < 500_000


def test_sqlite_snapshot_serves_lorient_and_a_world_tile(client, db_session):
    if _postgres(db_session):
        empty = client.get("/api/geo/tiles/eezs/0/0/0.mvt")
        assert empty.status_code == 200
        assert empty.content == b""
        lorient = client.get("/api/geo/ports/port-lorient/context").json()
        assert lorient["eezs"] == []
        assert lorient["mpas"] == []
        assert lorient["mpa_catalog"]["protectedseas"] == 32857
        assert lorient["mpa_catalog"]["protectedseas_without_contour"] == 2038
        assert lorient["mpa_catalog"]["unesco"] == 50
        return

    world = client.get("/api/geo/tiles/eezs/0/0/0.mvt")
    assert world.status_code == 200
    assert world.headers["content-type"] == MVT
    assert world.headers["cache-control"] == "public, max-age=300"
    assert b"eezs" in world.content
    assert 100 < len(world.content) < 500_000
    cached = client.get(
        "/api/geo/tiles/eezs/0/0/0.mvt", headers={"If-None-Match": world.headers["etag"]}
    )
    assert cached.status_code == 304

    x_tile, y_tile = _xyz(-3.37, 47.75, 5)
    coast = client.get(f"/api/geo/tiles/eezs/5/{x_tile}/{y_tile}.mvt")
    assert coast.status_code == 200
    assert b"French Exclusive Economic Zone" in coast.content

    lorient = client.get("/api/geo/ports/port-lorient/context")
    assert lorient.status_code == 200
    body = lorient.json()
    lorient_mpas = body["mpas"]
    assert any(area["name"] == "Rade de Lorient" for area in lorient_mpas)
    assert {area["source"] for area in lorient_mpas} == {"protectedseas"}
    assert all(area["contour_withheld"] is False for area in lorient_mpas)
    assert body["mpa_catalog"] == {
        "protectedseas": 32857,
        "protectedseas_without_contour": 2038,
        "unesco": 50,
        "natura2000": 0,
    }
    assert [
        (zone["id"], zone["name"], zone["sovereignty"], zone["jurisdiction"], zone["source_id"])
        for zone in body["eezs"]
    ] == [("eez-5677", "French Exclusive Economic Zone", "France", "200NM", "5677")]
    assert body["eezs"][0]["source_version"] == "marine-regions-v12-4ecd3cde"

    brest = client.get("/api/geo/ports/port-brest/context").json()
    assert [zone["name"] for zone in brest["eezs"]] == ["French Exclusive Economic Zone"]
    assert [area["name"] for area in brest["mpas"]] == [
        "Presqu'Ile de Crozon",
        "Rade de Brest : Baie de Daoulas, Anse de Poulmic",
        "Rade de Brest, estuaire de l'Aulne",
    ]
    assert {area["source"] for area in brest["mpas"]} == {"protectedseas"}
    assert all(area["contour_withheld"] is False for area in brest["mpas"])
