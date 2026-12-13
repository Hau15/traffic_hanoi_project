"""Mart theo giờ (pipeline.marts) và chuẩn bị dữ liệu tải về (analytics.export)."""
import re
from datetime import datetime, timedelta

import h3
import pandas as pd
import pytest

from analytics import export
from pipeline import marts


def test_refresh_recomputes_recent_hours_or_everything():
    assert marts.refresh_start(None) is None
    assert marts.refresh_start(datetime(2026, 12, 13, 11)) == datetime(2026, 12, 13, 9)


def test_every_view_column_is_documented():
    for ds in marts.DATASETS:
        sql = marts.VIEWS[ds.view]
        aliases = set(re.findall(r"\bAS (\w+)", sql))
        select = sql.split("FROM")[0]
        plain = {c for c in ("hour_start", "road_name", "api_source", "source", "h3_cell", "batches", "feed")
                 if re.search(rf"[\s,]{c}\s*[,\n]", select)}
        missing = (aliases | plain) - set(ds.columns)
        assert not missing, f"{ds.view}: thiếu mô tả cho {missing}"


def test_road_export_adds_minutes_for_the_measured_stretch():
    df = pd.DataFrame({"road_name": ["A", "B", "Lạ"], "delay_min_per_km": [0.5, 1.0, 2.0]})
    out = export.with_road_lengths(df, pd.Series({"A": 6.0, "B": 3.0}))
    assert out["delay_min"].tolist()[:2] == [3.0, 3.0] and pd.isna(out["delay_min"].iloc[2])


def test_cell_export_has_h3_string_and_center():
    cell = h3.latlng_to_cell(21.0288, 105.8525, 9)
    out = export.with_cell_centers(pd.DataFrame({"h3_cell": [h3.str_to_int(cell)], "speed_ratio": [0.7]}))
    assert out.columns.tolist() == ["h3_cell", "h3", "speed_ratio", "lat", "lon"]
    assert out["h3"].iloc[0] == cell
    assert (out["lat"].iloc[0], out["lon"].iloc[0]) == pytest.approx((21.0288, 105.8525), abs=0.002)


def test_coverage_matrix_keeps_days_without_any_data():
    cov = pd.DataFrame({"day": ["2026-12-01", "2026-12-03"], "feed": ["tomtom-flow", "tomtom-flow"],
                        "completeness": [1.0, 0.5]})
    start = datetime(2026, 12, 1)
    m = export.coverage_matrix(cov, start, start + timedelta(days=2))
    assert m.loc["tomtom-flow"].tolist() == [1.0, 0.0, 0.5]       # 02/12 máy tắt: 0, không bị bỏ qua
    assert m.index.tolist() == export.FEEDS and m.loc["incidents"].sum() == 0
    assert export.good_days(m) == 1


def test_csv_opens_in_excel_with_vietnamese():
    raw = export.csv_bytes(pd.DataFrame({"road_name": ["Cầu Giấy"], "x": [0.5]}))
    assert raw.startswith(b"\xef\xbb\xbf") and "Cầu Giấy,0.5" in raw.decode("utf-8-sig")


def test_export_columns_follow_the_dictionary_and_are_rounded():
    df = pd.DataFrame({"extra": [1], "speed_ratio": [0.123456], "lat": [21.0123456], "day": ["d"]})
    out = export.ordered(df, {"day": "", "speed_ratio": "", "lat": ""})
    assert out.columns.tolist() == ["day", "speed_ratio", "lat", "extra"]
    assert out["speed_ratio"].iloc[0] == 0.123 and out["lat"].iloc[0] == 21.0123456
