"""Tổng hợp lưới toàn nội thành (analytics.grid)."""
import h3
import pandas as pd
import pytest

from analytics import grid

T = pd.Timestamp("2026-12-13 11:20")
CELL = h3.str_to_int(h3.latlng_to_cell(21.0288, 105.8525, 9))


def cells(rows):
    return pd.DataFrame([dict(h3_cell=CELL + i, record_time=T, **r) for i, r in enumerate(rows)])


def test_city_ratio_is_weighted_by_open_road_length():
    df = cells([dict(road_m=2000, closed_m=0, jam_m=0, speed_ratio=0.9),
                dict(road_m=500, closed_m=0, jam_m=500, speed_ratio=0.3),
                dict(road_m=300, closed_m=300, jam_m=0, speed_ratio=None),   # phố đi bộ: không kéo tỉ lệ về 0
                dict(road_m=1000, closed_m=500, jam_m=0, speed_ratio=0.6)])
    s = grid.city_summary(df)
    assert s.cells == 4 and s.road_km == pytest.approx(3.8) and s.closed_km == pytest.approx(0.8)
    assert s.speed_ratio == pytest.approx((0.9 * 2000 + 0.3 * 500 + 0.6 * 500) / 3000)
    assert s.jam_share == pytest.approx(0.5 / 3.0) and s.record_time == T


def test_empty_grid_and_all_closed():
    assert grid.city_summary(cells([])) is None
    s = grid.city_summary(cells([dict(road_m=100, closed_m=100, jam_m=0, speed_ratio=None)]))
    assert s.speed_ratio is None and s.jam_share == 0


def test_hex_strings_and_opacity_follow_road_density():
    out = grid.with_hex(cells([dict(road_m=50, closed_m=0, jam_m=0, speed_ratio=1.0),
                               dict(road_m=5000, closed_m=0, jam_m=0, speed_ratio=1.0)]))
    assert out["hex"].iloc[0] == h3.int_to_str(CELL)
    assert grid.MIN_ALPHA < out["alpha"].iloc[0] < out["alpha"].iloc[1] == grid.MAX_ALPHA
