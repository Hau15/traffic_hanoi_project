from datetime import date, datetime

from analytics import periods
from analytics.periods import ALL_DAYS, WEEKENDS


def test_week_starts_on_monday():
    start, end, label = periods.period_bounds("Tuần", date(2026, 12, 3))  # thứ 5
    assert start == datetime(2026, 11, 30) and end == datetime(2026, 12, 7)
    assert label == "tuần 30/11 – 06/12/2026"


def test_december_rolls_over_to_next_year():
    start, end, _ = periods.period_bounds("Tháng", date(2026, 12, 15))
    assert (start, end) == (datetime(2026, 12, 1), datetime(2027, 1, 1))


def test_period_options_newest_first_and_count_days_with_data():
    days = {date(2026, 11, 6), date(2026, 11, 7), date(2026, 11, 30)}
    opts = periods.period_options("Tuần", lo=date(2026, 11, 6), today=date(2026, 12, 1), days=days)
    assert opts[0] == (date(2026, 11, 30), "Tuần 30/11 – 06/12/2026 · có dữ liệu 1 ngày")
    assert opts[-1] == (date(2026, 11, 2), "Tuần 02/11 – 08/11/2026 · có dữ liệu 2 ngày")
    assert "không có dữ liệu" in dict(opts)[date(2026, 11, 16)]


def test_standard_period_previous_is_same_kind():
    p = periods.standard_period("Tháng", date(2026, 12, 1))
    assert (p.prev_start, p.prev_end) == (datetime(2026, 11, 1), datetime(2026, 12, 1))
    assert p.min_days == 2


def test_single_day_ignores_day_type_filter():
    assert periods.standard_period("Ngày", date(2026, 11, 30), WEEKENDS).day_type == ALL_DAYS
    assert periods.custom_period(date(2026, 11, 30), date(2026, 11, 30), WEEKENDS).day_type == ALL_DAYS


def test_custom_period_compares_with_same_length_before():
    p = periods.custom_period(date(2026, 11, 6), date(2026, 11, 16))
    assert p.kind == "Tháng" and p.custom
    assert p.prev_end == p.start and p.start - p.prev_start == p.end - p.start
    assert p.prev_label == "11 ngày liền trước (26/10 – 05/11/2026)"


def test_hour_slots_only_count_elapsed_hours_of_day_type():
    week = periods.standard_period("Tuần", date(2026, 11, 23), WEEKENDS)
    assert len(periods.hour_slots(week, now=datetime(2026, 12, 31))) == 48  # thứ 7 + chủ nhật
    today = periods.standard_period("Ngày", date(2026, 12, 1))
    assert len(periods.hour_slots(today, now=datetime(2026, 12, 1, 9, 30))) == 10  # 0h..9h
