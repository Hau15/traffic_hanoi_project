import pandas as pd
import pytest

from analytics import geo
from analytics.incidents import concurrent_incidents, incidents_per_road

# Một đoạn đường thẳng theo hướng bắc, dài 0,01 độ vĩ (~1,1 km)
ROAD = [[105.80, 21.00], [105.80, 21.01]]
PATHS = pd.DataFrame({"road_name": ["A"], "path": [ROAD]})


def test_path_km():
    assert geo.path_km(ROAD) == pytest.approx(1.1054, abs=1e-3)
    assert geo.road_lengths(pd.concat([PATHS, PATHS]))["A"] == pytest.approx(2.2108, abs=1e-3)


def test_explode_paths_one_row_per_segment():
    g = pd.DataFrame({"road_name": ["A"], "paths": ["[[[1,2],[3,4]],[[5,6],[7,8]]]"]})
    assert len(geo.explode_paths(g)) == 2


def test_distance_to_segment_not_just_endpoints():
    lon_off = 50 / geo.M_PER_DEG_LON  # lệch 50 m về phía đông, ngang giữa đoạn
    d = geo.distance_to_paths_m([105.80 + lon_off], [21.005], [ROAD])
    assert d[0] == pytest.approx(50, abs=0.5)


def test_incident_counts_within_60m_only():
    inc = pd.DataFrame({"lon": [105.80 + 40 / geo.M_PER_DEG_LON, 105.80 + 90 / geo.M_PER_DEG_LON],
                        "lat": [21.005, 21.005]})
    assert incidents_per_road(PATHS, inc).to_dict() == {"A": 1}
    assert incidents_per_road(PATHS, inc.iloc[:0]).empty


def test_concurrent_incidents_not_inflated_by_renamed_ids():
    """Lỗi cũ: TomTom đổi mã nên 1 vụ kéo dài 3 lần đo mang 3 mã bị đếm là 3 sự cố."""
    points = pd.DataFrame({"incident_id": ["x1", "x2", "x3"], "lon": [105.80] * 3, "lat": [21.005] * 3,
                           "magnitude_of_delay": [3, 3, 2], "n_batches": [1, 1, 1]})
    c = concurrent_incidents(PATHS, points, n_batches=3)
    assert c.per_road["A"] == pytest.approx(1.0)
    assert c.serious_per_road["A"] == pytest.approx(2 / 3)
    assert c.city == pytest.approx(1.0)
    assert concurrent_incidents(PATHS, points, n_batches=0) is None
