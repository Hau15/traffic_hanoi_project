from datetime import date, datetime

from analytics import periods


def test_day_compares_with_same_weekday_last_week():
    p = periods.day_period(date(2026, 12, 13))  # chủ nhật
    assert (p.start, p.end) == (datetime(2026, 12, 13), datetime(2026, 12, 14))
    assert (p.prev_start, p.prev_end) == (datetime(2026, 12, 6), datetime(2026, 12, 7))
    assert p.label == "ngày 13/12/2026" and p.prev_label == "chủ nhật tuần trước (06/12)"


def test_hour_slots_count_only_hours_passed():
    p = periods.day_period(date(2026, 12, 1))
    assert len(periods.hour_slots(p, now=datetime(2026, 12, 1, 9, 30))) == 10  # 0h..9h
    assert len(periods.hour_slots(p, now=datetime(2026, 12, 31))) == 24


def test_week_compares_with_previous_week():
    p = periods.week_period(date(2026, 12, 10))  # thứ 5 -> tuần 07/12 – 13/12
    assert (p.start, p.end) == (datetime(2026, 12, 7), datetime(2026, 12, 14)) and p.min_days == 2
    assert (p.prev_start, p.prev_end) == (datetime(2026, 11, 30), datetime(2026, 12, 7))
    assert p.label == "tuần 07/12 – 13/12/2026" and p.prev_label == "tuần trước (30/11 – 06/12/2026)"


def test_week_options_newest_first_and_count_days_with_data():
    days = {date(2026, 11, 25), date(2026, 12, 2), date(2026, 12, 3)}
    opts = periods.week_options(lo=date(2026, 11, 25), today=date(2026, 12, 13), days=days)
    assert [d for d, _ in opts] == [date(2026, 12, 7), date(2026, 11, 30), date(2026, 11, 23)]
    assert opts[0][1].endswith("không có dữ liệu") and opts[1][1].endswith("có dữ liệu 2 ngày")
