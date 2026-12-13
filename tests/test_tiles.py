"""Test nguồn TomTom Vector Flow Tiles: tile mẫu tự dựng (không gọi API, không cần MySQL)."""
import math
import struct

import h3
import pytest

from pipeline import ingest, repository
from pipeline.models import CellFlow, SourceError
from pipeline.sources import mvt, tomtom_tiles as tt

Z, X, Y = 14, 13009, 7212  # tile chứa Hồ Gươm


# --- Bộ mã hóa MVT tối thiểu, chỉ dùng để dựng tile mẫu cho test ---------------------------------------
def _varint(n):
    out = bytearray()
    while True:
        byte, n = n & 0x7F, n >> 7
        out.append(byte | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _field(num, value):
    if isinstance(value, int):
        return _varint(num << 3) + _varint(value)
    if isinstance(value, float):  # double, kiểu 1 (64 bit)
        return _varint(num << 3 | 1) + struct.pack("<d", value)
    return _varint(num << 3 | 2) + _varint(len(value)) + value


def _zigzag(n):
    return (n << 1) ^ (n >> 63)


def _value(v):
    if isinstance(v, bool):
        return _field(7, int(v))
    if isinstance(v, float):
        return _field(3, v)
    return _field(1, str(v).encode())


def encode_tile(features, layer="Traffic flow", extent=4096):
    """features: list (lines, properties); mỗi line là list (x, y) trong tọa độ tile."""
    def packed(nums):
        return b"".join(_varint(n) for n in nums)

    keys, values, out = [], [], b""
    for lines, props in features:
        tags = []
        for k, v in props.items():
            if k not in keys:
                keys.append(k)
            if not any(type(v) is type(w) and v == w for w in values):  # True và 1.0 là hai giá trị khác nhau
                values.append(v)
            tags += [keys.index(k), next(i for i, w in enumerate(values) if type(v) is type(w) and v == w)]
        geom, cx, cy = [], 0, 0
        for line in lines:
            for i, (x, y) in enumerate(line):
                if i == 0:
                    geom.append(1 | 1 << 3)
                elif i == 1:
                    geom.append(2 | (len(line) - 1) << 3)
                geom += [_zigzag(x - cx), _zigzag(y - cy)]
                cx, cy = x, y
        out += _field(2, _field(2, packed(tags)) + _field(3, 2) + _field(4, packed(geom)))
    body = _field(15, 2) + _field(1, layer.encode()) + out
    body += b"".join(_field(3, k.encode()) for k in keys) + b"".join(_field(4, _value(v)) for v in values)
    return _field(3, body + _field(5, extent))


def m_per_unit():
    return tt.EARTH_CIRCUMFERENCE_M * math.cos(math.radians(21.03)) / 2 ** Z / 4096


# --- Giải mã ---------------------------------------------------------------------------------------------
def test_decoder_reads_lines_and_properties():
    data = encode_tile([([[(10, 20), (30, 20), (30, 50)], [(0, 0), (5, 5)]],
                         {"traffic_level": 0.25, "road_closure": True})])
    extent, features = mvt.decode_lines(data, "Traffic flow")
    assert extent == 4096 and len(features) == 1
    assert features[0].lines == [[(10, 20), (30, 20), (30, 50)], [(0, 0), (5, 5)]]
    assert features[0].properties == {"traffic_level": 0.25, "road_closure": True}
    assert mvt.decode_lines(data, "Lớp khác") == (4096, [])
    assert mvt.decode_lines(b"", "Traffic flow") == (4096, [])  # 204 No Content


# --- Lưới tile và H3 ------------------------------------------------------------------------------------
def test_tile_grid_covers_the_city():
    assert tt.tile_xy(105.850, 21.028, Z) == (X, Y)
    tiles = tt.tiles_for_bbox(tt.CITY_BBOX, Z)
    assert len(tiles) == 49 and (X, Y) in tiles
    lon, lat = tt.to_lonlat(Z, X, Y, 2048, 2048, 4096)
    assert tt.tile_xy(lon, lat, Z) == (X, Y)


def test_pieces_skip_the_buffer_outside_the_tile():
    # Đường dài 200 đơn vị, một nửa nằm trong vùng đệm (x < 0): chỉ tính nửa trong tile
    inside = sum(m for *_, m in tt.pieces([(-100, 500), (100, 500)], 4096, m_per_unit()))
    assert inside == pytest.approx(100 * m_per_unit(), rel=0.05)


def test_cells_from_tile_weights_by_length():
    straight = [(1000, 2000), (1400, 2000)]          # ~220 m đường thông thoáng
    jammed = [(1000, 2100), (1200, 2100)]            # ~110 m kẹt
    closed = [(3000, 3000), (3100, 3000)]            # phố đi bộ: đóng
    data = encode_tile([([straight], {"traffic_level": 0.9}), ([jammed], {"traffic_level": 0.2}),
                        ([closed], {"traffic_level": 0.0, "road_closure": True}),
                        ([[(5, 5), (50, 5)]], {"road_type": "không có traffic_level"})])
    cells = tt.cells_from_tile(data, Z, X, Y)
    total = CellFlow(0)
    for c in cells.values():
        total.merge(c)
        assert h3.get_resolution(h3.int_to_str(c.cell)) == tt.H3_RES
    u = m_per_unit()
    assert total.road_m == pytest.approx(700 * u, rel=0.01)
    assert total.closed_m == pytest.approx(100 * u, rel=0.01)
    assert total.jam_m == pytest.approx(200 * u, rel=0.01)
    assert total.speed_ratio == pytest.approx((0.9 * 400 + 0.2 * 200) / 600, rel=0.01)


def test_fully_closed_cell_has_no_speed_ratio():
    c = CellFlow(1)
    c.add(50, 0.0, True, 0.5)
    assert c.speed_ratio is None and c.closed_m == 50 and c.jam_m == 0


def test_corrupt_tile_is_a_source_error():
    with pytest.raises(SourceError):
        tt.cells_from_tile(b"\x1a\xff\xff\xff", Z, X, Y)


# --- Thu thập và lưu --------------------------------------------------------------------------------------
class FakeTileSource:
    name, source = "Fake tiles", "fake"

    def __init__(self, outcomes):
        self.outcomes = outcomes
        self.tiles = list(outcomes)

    def fetch(self, tile):
        outcome = self.outcomes[tile]
        if isinstance(outcome, Exception):
            raise outcome
        return {cell: CellFlow(cell, road_m=m, ratio_m=m * 0.5) for cell, m in outcome.items()}


def test_cells_on_tile_borders_are_merged_and_failed_tiles_skipped():
    source = FakeTileSource({(0, 0): {1: 30, 2: 10}, (1, 0): {2: 20}, (2, 0): SourceError("HTTP 500"), (3, 0): {}})
    cells, result = ingest.collect_cells(source, workers=2)
    by_cell = {c.cell: c for c in cells}
    assert by_cell[1].road_m == 30 and by_cell[2].road_m == 30 and by_cell[2].speed_ratio == 0.5
    assert sorted(result.saved) == [(0, 0), (1, 0)] and result.failed == [(2, 0)] and result.no_data == [(3, 0)]


class RecordingCursor:
    def executemany(self, sql, rows):
        self.rows = rows


def test_save_cell_flow_rounds_and_drops_slivers():
    cur = RecordingCursor()
    closed = CellFlow(9, road_m=80, closed_m=80)
    n = repository.save_cell_flow(cur, [CellFlow(7, road_m=120.4, jam_m=30.6, ratio_m=60.2), closed,
                                        CellFlow(8, road_m=0.4, ratio_m=0.1)], "tomtom", "T")
    assert n == 2
    assert cur.rows == [("T", "tomtom", 7, 120, 0, 31, 0.5), ("T", "tomtom", 9, 80, 80, 0, None)]
