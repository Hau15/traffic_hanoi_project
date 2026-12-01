import pandas as pd
import pytest

from analytics import metrics, periods
from tests.conftest import hourly_row, make_hourly


def test_status_thresholds():
    assert [metrics.status_of(r) for r in (0.9, 0.6, 0.3, 0.1)] == ["Thông thoáng", "Chậm", "Ùn tắc", "Tắc nghẽn"]


def test_minutes_never_divide_by_zero():
    assert metrics.minutes(1.0, 0) == pytest.approx(20)  # tốc độ kẹp tối thiểu 3 km/h


def test_with_minutes_delay_is_extra_time(lengths):
    df = pd.DataFrame({"road_name": ["A"], "current_speed": [30], "free_flow_speed": [60]})
    row = metrics.with_minutes(df, lengths).iloc[0]
    assert (row.travel, row.normal, row.delay) == pytest.approx((12, 6, 6))


def test_empty_period_after_day_type_filter_does_not_crash(lengths):
    """Lỗi cũ: lọc "Cuối tuần" ở tuần chỉ có ngày thường làm bảng rỗng và with_km báo TypeError."""
    h = make_hourly([hourly_row("A", "2026-11-30", 18, 30, 60)])  # thứ 2
    empty = metrics.with_km(periods.by_day_type(h, periods.WEEKENDS), lengths)
    assert empty.empty and metrics.summarize(empty) is None
    assert metrics.summarize(metrics.with_km(make_hourly([]), lengths)) is None


def test_roads_without_length_are_dropped(lengths):
    h = make_hourly([hourly_row("A", "2026-11-30", 18, 30, 60), hourly_row("Z", "2026-11-30", 18, 30, 60)])
    assert set(metrics.with_km(h, lengths)["road_name"]) == {"A"}


def test_summary_averages_per_measurement(lengths):
    h = metrics.with_km(make_hourly([hourly_row("A", "2026-11-30", 18, 30, 60, n=1),
                                     hourly_row("A", "2026-11-30", 19, 60, 60, n=3)]), lengths)
    s = metrics.summarize(h)
    assert s["delay"] == pytest.approx(6 / 4) and s["hours"] == 2 and s["n"] == 4


def test_best_hour_ignores_late_night(lengths):
    """Lỗi cũ: giờ nên đi luôn ra 00–01h vì nửa đêm đường nào cũng vắng."""
    h = metrics.with_km(make_hourly([hourly_row("A", "2026-11-30", 0, 60, 60),
                                     hourly_row("A", "2026-11-30", 10, 40, 60),
                                     hourly_row("A", "2026-11-30", 18, 20, 60)]), lengths)
    row = metrics.per_road_stats(h, 1, pd.Series(dtype=float)).iloc[0]
    assert row.best_hour == 10 and row.avoid_hour == 18
    assert row.jam_hours == 1 and row.hours == 3  # 18h: 20/60 < 50%


def test_ranking_needs_min_days(lengths):
    h = metrics.with_km(make_hourly([hourly_row("A", "2026-11-28", 18, 20, 60),
                                     hourly_row("A", "2026-11-29", 18, 20, 60),
                                     hourly_row("A", "2026-11-29", 10, 10, 60)]), lengths)
    row = metrics.per_road_stats(h, 2, pd.Series(dtype=float)).iloc[0]
    assert row.avoid_hour == 18  # 10h chỉ có 1 ngày nên không được xét dù tệ hơn
    assert metrics.hourly_delay(h, 2).index.tolist() == [18]


def test_no_rankable_hour_gives_nan(lengths):
    h = metrics.with_km(make_hourly([hourly_row("A", "2026-11-29", 23, 20, 60)]), lengths)
    row = metrics.per_road_stats(h, 2, pd.Series(dtype=float)).iloc[0]
    assert pd.isna(row.best_hour) and pd.isna(row.avoid_hour)


def test_roads_sorted_worst_first_with_incidents(lengths):
    h = metrics.with_km(make_hourly([hourly_row("A", "2026-11-30", 18, 50, 60),
                                     hourly_row("B", "2026-11-30", 18, 10, 60)]), lengths)
    roads = metrics.per_road_stats(h, 1, pd.Series({"B": 2.5}))
    assert roads["road_name"].tolist() == ["B", "A"]
    assert roads["incidents"].tolist() == [2.5, 0]


def test_comparison_only_on_common_hours(lengths):
    """Kỳ trước chỉ đo buổi tối thì không được so với giờ cao điểm của kỳ này."""
    cur = metrics.with_km(make_hourly([hourly_row("A", "2026-11-30", 8, 10, 60),
                                       hourly_row("A", "2026-11-30", 21, 50, 60)]), lengths)
    prev = metrics.with_km(make_hourly([hourly_row("A", "2026-11-23", 21, 60, 60)]), lengths)
    cmp = metrics.compare_periods(cur, prev)
    assert cmp.common_hours == [21]
    assert cmp.delay_change == pytest.approx(6 * (60 / 50 - 1))
    assert metrics.compare_periods(cur, metrics.with_km(make_hourly([]), lengths)).delay_change is None
