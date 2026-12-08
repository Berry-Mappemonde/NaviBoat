"""Mapbox Vector Tile encoder for polygon layers.

The free SQLite demo has no PostGIS ``ST_AsMVT``. The encoder writes a version
2 tile whose polygon rings use the same 4096-pixel tile grid the map canvas
expects. It only supports the polygon features NaviBoat draws.
"""

from __future__ import annotations

EXTENT = 4096

Ring = list[tuple[int, int]]


def _varint(value: int) -> bytes:
    if value < 0:
        raise ValueError("varint values are unsigned")
    encoded = bytearray()
    while value > 0x7F:
        encoded.append((value & 0x7F) | 0x80)
        value >>= 7
    encoded.append(value)
    return bytes(encoded)


def _key(field_number: int, wire_type: int) -> bytes:
    return _varint((field_number << 3) | wire_type)


def _varint_field(field_number: int, value: int) -> bytes:
    return _key(field_number, 0) + _varint(value)


def _bytes_field(field_number: int, payload: bytes) -> bytes:
    return _key(field_number, 2) + _varint(len(payload)) + payload


def _packed_field(field_number: int, values: list[int]) -> bytes:
    packed = b"".join(_varint(value) for value in values)
    return _bytes_field(field_number, packed)


def _zigzag(value: int) -> int:
    return (value << 1) ^ (value >> 31)


def _command(command_id: int, count: int) -> int:
    return (command_id & 7) | (count << 3)


def _commands(rings: list[Ring]) -> list[int]:
    commands: list[int] = []
    cursor_x = 0
    cursor_y = 0
    for ring in rings:
        if len(ring) < 3:
            continue
        x_coord, y_coord = ring[0]
        commands.append(_command(1, 1))
        commands.append(_zigzag(x_coord - cursor_x))
        commands.append(_zigzag(y_coord - cursor_y))
        cursor_x, cursor_y = x_coord, y_coord
        commands.append(_command(2, len(ring) - 1))
        for x_coord, y_coord in ring[1:]:
            commands.append(_zigzag(x_coord - cursor_x))
            commands.append(_zigzag(y_coord - cursor_y))
            cursor_x, cursor_y = x_coord, y_coord
        commands.append(_command(7, 1))
    return commands


def _feature(tags: list[int], commands: list[int]) -> bytes:
    return b"".join(
        (
            _packed_field(2, tags),
            _varint_field(3, 3),
            _packed_field(4, commands),
        )
    )


def encode_mvt(
    layer: str,
    features: list[tuple[str, str, str, list[Ring], str]],
) -> bytes:
    """Encode polygon features as one named layer. Returns an empty tile when nothing remains."""
    keys: list[str] = []
    values: list[str] = []
    key_ids: dict[str, int] = {}
    value_ids: dict[str, int] = {}

    def key_id(text: str) -> int:
        index = key_ids.get(text)
        if index is None:
            index = len(keys)
            key_ids[text] = index
            keys.append(text)
        return index

    def value_id(text: str) -> int:
        index = value_ids.get(text)
        if index is None:
            index = len(values)
            value_ids[text] = index
            values.append(text)
        return index

    bodies: list[bytes] = []
    for feature_id, name, source_id, rings, origin in features:
        commands = _commands(rings)
        if not commands:
            continue
        tags = [
            key_id("id"),
            value_id(feature_id),
            key_id("name"),
            value_id(name),
            key_id("source_id"),
            value_id(source_id),
        ]
        if origin:
            tags.extend((key_id("source"), value_id(origin)))
        bodies.append(_feature(tags, commands))
    if not bodies:
        return b""

    layer_message = b"".join(
        (
            _bytes_field(1, layer.encode()),
            *(_bytes_field(2, body) for body in bodies),
            *(_bytes_field(3, key.encode()) for key in keys),
            *(_bytes_field(4, _bytes_field(1, value.encode())) for value in values),
            _varint_field(5, EXTENT),
            _varint_field(15, 2),
        )
    )
    return _bytes_field(3, layer_message)
