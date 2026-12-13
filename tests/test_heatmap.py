from datetime import date

import pandas as pd
import pytest

from analytics import heatmap, metrics
from tests.conftest import hourly_row, make_hourly


def test_timeline_joins_hours_of_consecutive_days(lengths):
    h = metrics.with_km(make_hourly([hourly_row("A", "2026-12-12", 23, 20, 40),
                                     hourly_row("A", "2026-12-13", 8, 30, 40, n=4)]), lengths)
    tl = heatmap.timeline_grid(h, ["A", "B"], date(2026, 12, 12), date(2026, 12, 14))
    assert tl.delay.shape == (2, 48)                              # 2 ngày × 24 giờ nối liền
    assert tl.delay.loc["A", pd.Timestamp("2026-12-12 23:00")] == pytest.approx(6 * (60 / 20 - 60 / 40))
    assert tl.n.loc["A", pd.Timestamp("2026-12-13 08:00")] == 4
    assert tl.delay.loc["B"].isna().all() and tl.delay.notna().sum().sum() == 2  # giờ khác: không có dữ liệu


def test_color_scale_ignores_outliers():
    delay = pd.DataFrame([[1.0, 2.0, float("nan")], [3.0, 100.0, 2.0]])
    assert 5 <= heatmap.scale_max(delay) < 100 and heatmap.scale_max(pd.DataFrame([[float("nan")]])) == 5


def test_timeline_by_day_averages_all_measurements_of_the_day(lengths):
    h = metrics.with_km(make_hourly([hourly_row("A", "2026-12-12", 8, 30, 60, n=1),
                                     hourly_row("A", "2026-12-12", 9, 60, 60, n=3)]), lengths)
    tl = heatmap.timeline_grid(h, ["A", "B"], date(2026, 12, 11), date(2026, 12, 14), by_day=True)
    assert list(tl.delay.columns) == list(pd.date_range("2026-12-11", periods=3, freq="D"))
    assert tl.delay.loc["A", pd.Timestamp("2026-12-12")] == pytest.approx(6 / 4)  # 6 phút ở 1 trong 4 lần đo
    assert tl.n.loc["A", pd.Timestamp("2026-12-12")] == 2  # 2 giờ có dữ liệu
    assert tl.delay.loc["B"].isna().all()
