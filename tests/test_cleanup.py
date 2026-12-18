from datetime import date, datetime

import pandas as pd

from pipeline import cleanup


def test_purge_keeps_recent_days_and_never_passes_the_marts():
    today = date(2026, 12, 18)
    assert cleanup.purge_before(today, 60, datetime(2026, 12, 18, 9)) == datetime(2026, 10, 19)
    # mart mới tổng hợp tới 01/10 (vd. job marts lỗi lâu ngày): chỉ xóa trước 01/10
    assert cleanup.purge_before(today, 60, datetime(2026, 10, 1, 23)) == datetime(2026, 10, 1)
    assert cleanup.purge_before(today, 60, None) is None  # mart trống: không xóa gì


def test_archive_path_groups_days_by_month(tmp_path):
    assert cleanup.cell_archive_path(tmp_path, date(2026, 12, 3)) == \
        tmp_path / "fact_cell_flow" / "2026-12" / "2026-12-03.parquet"


def test_write_parquet_round_trip_without_temp_file(tmp_path):
    df = pd.DataFrame({"record_time": pd.to_datetime(["2026-12-03 08:00"] * 2), "source": "tomtom",
                       "h3_cell": [617733123, 617733124], "road_m": [120, 80], "closed_m": 0, "jam_m": [30, 0],
                       "speed_ratio": [0.5, None]})
    path = tmp_path / "x" / "2026-12-03.parquet"
    cleanup.write_parquet(df, path)
    assert list(path.parent.iterdir()) == [path]
    pd.testing.assert_frame_equal(pd.read_parquet(path), df, check_dtype=False)
