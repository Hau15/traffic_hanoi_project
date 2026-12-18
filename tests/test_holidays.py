"""Lịch âm và ngày nghỉ lễ Việt Nam (analytics/holidays.py)."""
from datetime import date

import pandas as pd
import pytest

from analytics import holidays as hd


@pytest.mark.parametrize("year, first", [
    (2023, date(2023, 1, 22)), (2024, date(2024, 2, 10)), (2025, date(2025, 1, 29)),
    (2026, date(2026, 2, 17)), (2027, date(2027, 2, 6)), (2028, date(2028, 1, 26)),
    (2030, date(2030, 2, 2)),  # Việt Nam (UTC+7) sớm hơn Trung Quốc (3/2) một ngày
])
def test_tet(year, first):
    assert hd.tet(year) == first


@pytest.mark.parametrize("year, day", [(2024, date(2024, 4, 18)), (2025, date(2025, 4, 7)),
                                       (2026, date(2026, 4, 26)), (2027, date(2027, 4, 16))])
def test_gio_to_hung_vuong(year, day):
    assert hd.lunar_to_solar(10, 3, year) == day


def test_leap_month():
    # Năm Ất Tỵ 2025 nhuận tháng 6: mùng 1 tháng 6 nhuận là 25/7/2025; năm đó không có tháng 5 nhuận
    assert hd.lunar_to_solar(1, 6, 2025, leap=True) == date(2025, 7, 25)
    assert hd.lunar_to_solar(1, 6, 2025) == date(2025, 6, 25)
    assert hd.lunar_to_solar(1, 5, 2025, leap=True) is None


def test_days_off_2027_matches_official_schedule():
    off = hd.days_off(2027)
    tet = [d for d, name in off.items() if name == "Tết Nguyên đán"]
    assert (tet[0], tet[-1], len(tet)) == (date(2027, 2, 4), date(2027, 2, 10), 7)  # 28 tháng Chạp → mùng 5
    assert off[date(2027, 1, 1)] == "Tết Dương lịch" and off[date(2027, 4, 16)] == "Giỗ Tổ Hùng Vương"
    assert {date(2027, 9, 1), date(2027, 9, 2), date(2027, 9, 3)} <= set(off)  # Quốc khánh 2 ngày + nghỉ thêm


def test_tet_starting_in_january_belongs_to_that_year():
    off = hd.days_off(2028)  # mùng 1 Tết 26/1/2028 -> nghỉ từ 24/1
    assert off[date(2028, 1, 24)] == "Tết Nguyên đán"


def test_is_day_off_and_holiday_names():
    ts = pd.to_datetime(["2027-01-01 08:00", "2026-12-18 08:00", "2026-12-19 08:00", "2027-02-08 17:00"])
    assert hd.is_day_off(ts).tolist() == [True, False, True, True]  # lễ, thứ 6 thường, thứ 7, Tết
    assert hd.holiday_name("2027-01-01 08:00") == "Tết Dương lịch" and hd.holiday_name("2026-12-18") is None
    assert hd.holidays_between(date(2026, 12, 28), date(2027, 1, 4)) == [(date(2027, 1, 1), "Tết Dương lịch")]
