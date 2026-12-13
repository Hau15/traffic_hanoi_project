"""Ngày / tuần đang xem ở tab Lịch sử, kỳ để so sánh, độ phủ dữ liệu."""
from dataclasses import dataclass
from datetime import datetime, timedelta

import pandas as pd

WEEKDAY_SHORT = ["Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật"]
DAY, WEEK = "Ngày", "Tuần"
KINDS = [DAY, WEEK]
COMPARE_BACK = timedelta(days=7)  # ngày: so với cùng thứ tuần trước; tuần: so với tuần trước


@dataclass(frozen=True)
class Period:
    """Kỳ đang xem cùng kỳ để so sánh. Mốc kết thúc không tính vào kỳ."""
    kind: str        # DAY | WEEK
    start: datetime
    end: datetime
    label: str       # vd. "ngày 13/12/2026", "tuần 07/12 – 13/12/2026"
    prev_start: datetime
    prev_end: datetime
    prev_label: str  # vd. "chủ nhật tuần trước (06/12)", "tuần trước (30/11 – 06/12)"

    @property
    def min_days(self):
        """Một khung giờ phải có dữ liệu ở ít nhất ngần này ngày mới được xếp hạng (giờ tệ nhất, nên đi...)."""
        return 1 if self.kind == DAY else 2


def day_period(day):
    """Ngày `day`; so với CÙNG THỨ tuần trước (thứ Bảy với thứ Bảy: so với hôm qua sẽ lẫn chênh lệch
    ngày thường / cuối tuần)."""
    start = datetime.combine(day, datetime.min.time())
    prev = start - COMPARE_BACK
    return Period(DAY, start, start + timedelta(days=1), f"ngày {day:%d/%m/%Y}", prev, prev + timedelta(days=1),
                  f"{WEEKDAY_SHORT[day.weekday()].lower()} tuần trước ({prev:%d/%m})")


def week_start(day):
    """Thứ Hai của tuần chứa `day`."""
    return day - timedelta(days=day.weekday())


def week_text(monday):
    return f"{monday:%d/%m} – {monday + timedelta(days=6):%d/%m/%Y}"


def week_period(day):
    """Tuần (thứ Hai – Chủ nhật) chứa `day`; so với tuần trước."""
    monday = week_start(day)
    start = datetime.combine(monday, datetime.min.time())
    prev = start - COMPARE_BACK
    return Period(WEEK, start, start + timedelta(days=7), f"tuần {week_text(monday)}", prev, start,
                  f"tuần trước ({week_text(prev.date())})")


def week_options(lo, today, days):
    """Các tuần từ tuần hiện tại lùi về tuần chứa ngày dữ liệu đầu tiên `lo`, mới nhất trước:
    [(thứ Hai, nhãn kèm số ngày có dữ liệu)]. days: tập các ngày có dữ liệu."""
    opts, monday = [], week_start(today)
    while True:
        n = sum(1 for d in days if monday <= d < monday + timedelta(days=7))
        opts.append((monday, f"Tuần {week_text(monday)} · " + (f"có dữ liệu {n} ngày" if n else "không có dữ liệu")))
        if monday <= lo:
            return opts
        monday -= timedelta(days=7)


def hour_slots(period, now=None):
    """Các giờ của kỳ đã trôi qua tính tới `now`: mẫu số của độ phủ dữ liệu."""
    return pd.date_range(period.start, min(period.end, now or datetime.now()), freq="h", inclusive="left")
