"""Kỳ thống kê (ngày / tuần / tháng / năm / khoảng tùy chọn), kỳ trước để so sánh, độ phủ dữ liệu."""
from dataclasses import dataclass
from datetime import datetime, timedelta

import pandas as pd

PERIOD_KINDS = ["Ngày", "Tuần", "Tháng", "Năm"]
CUSTOM = "Tùy chọn"
PERIOD_CHOICES = PERIOD_KINDS + [CUSTOM]
ALL_DAYS, WEEKDAYS, WEEKENDS = "Tất cả", "Ngày thường", "Cuối tuần"
DAY_TYPES = [ALL_DAYS, WEEKDAYS, WEEKENDS]
WEEKDAY_SHORT = ["Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật"]


def period_bounds(kind, day):
    """Kỳ (Ngày/Tuần/Tháng/Năm) chứa ngày `day`: (bắt đầu, kết thúc không gồm, nhãn)."""
    if kind == "Ngày":
        start = datetime.combine(day, datetime.min.time())
        return start, start + timedelta(days=1), f"ngày {day:%d/%m/%Y}"
    if kind == "Tuần":  # tuần bắt đầu từ thứ 2
        start = datetime.combine(day - timedelta(days=day.weekday()), datetime.min.time())
        end = start + timedelta(days=7)
        return start, end, f"tuần {start:%d/%m} – {end - timedelta(days=1):%d/%m/%Y}"
    if kind == "Tháng":
        start = datetime(day.year, day.month, 1)
        end = datetime(day.year + day.month // 12, day.month % 12 + 1, 1)
        return start, end, f"tháng {day:%m/%Y}"
    start = datetime(day.year, 1, 1)
    return start, datetime(day.year + 1, 1, 1), f"năm {day.year}"


def period_options(kind, lo, today, days):
    """Các kỳ (tuần/tháng/năm) từ kỳ chứa hôm nay lùi về kỳ chứa ngày dữ liệu đầu tiên `lo`, mới nhất trước.

    days: tập các ngày có dữ liệu. Mỗi phần tử: (ngày bắt đầu kỳ, nhãn kèm số ngày có dữ liệu).
    """
    opts, d = [], today
    while True:
        s, e, label = period_bounds(kind, d)
        n = sum(1 for x in days if s.date() <= x < e.date())
        opts.append((s.date(), f"{label[0].upper()}{label[1:]} · "
                               + (f"có dữ liệu {n} ngày" if n else "không có dữ liệu")))
        if s.date() <= lo:
            return opts
        d = s.date() - timedelta(days=1)


def effective_kind(n_days):
    """Khoảng tùy chọn được xử lý (độ chi tiết biểu đồ, ...) như kỳ có độ dài tương đương."""
    return "Ngày" if n_days <= 1 else "Tuần" if n_days <= 7 else "Tháng" if n_days <= 62 else "Năm"


@dataclass(frozen=True)
class Period:
    """Kỳ đang xem cùng kỳ liền trước nó (để so sánh). Mốc kết thúc không tính vào kỳ."""
    kind: str        # Ngày/Tuần/Tháng/Năm (khoảng tùy chọn: kiểu có độ dài tương đương)
    custom: bool
    start: datetime
    end: datetime
    label: str       # vd. "tuần 23/11 – 29/11/2026"
    prev_start: datetime
    prev_end: datetime
    prev_label: str
    day_type: str = ALL_DAYS

    @property
    def suffix(self):
        """Phần ghi chú loại ngày thêm sau nhãn, vd. " (cuối tuần)"."""
        return "" if self.day_type == ALL_DAYS else f" ({self.day_type.lower()})"

    @property
    def min_days(self):
        """Một khung giờ phải có dữ liệu ở ít nhất ngần này ngày mới được xếp hạng (giờ tệ nhất, nên đi...)."""
        return 1 if self.kind == "Ngày" else 2


def standard_period(kind, day, day_type=ALL_DAYS):
    """Ngày/tuần/tháng/năm chứa `day`; kỳ trước là kỳ cùng loại liền trước."""
    start, end, label = period_bounds(kind, day)
    prev_start, prev_end, prev_label = period_bounds(kind, (start - timedelta(days=1)).date())
    return Period(kind, False, start, end, label, prev_start, prev_end, prev_label,
                  ALL_DAYS if kind == "Ngày" else day_type)


def custom_period(d_from, d_to, day_type=ALL_DAYS):
    """Khoảng [d_from, d_to] (gồm cả hai đầu); kỳ trước là khoảng cùng số ngày ngay trước đó."""
    n_days = (d_to - d_from).days + 1
    kind = effective_kind(n_days)
    start = datetime.combine(d_from, datetime.min.time())
    end = datetime.combine(d_to, datetime.min.time()) + timedelta(days=1)
    label = f"từ {d_from:%d/%m/%Y} đến {d_to:%d/%m/%Y}" if n_days > 1 else f"ngày {d_from:%d/%m/%Y}"
    prev_start, prev_end = start - (end - start), start
    prev_label = (f"{n_days} ngày liền trước ({prev_start:%d/%m} – {prev_end - timedelta(days=1):%d/%m/%Y})"
                  if n_days > 1 else f"ngày {prev_start:%d/%m/%Y}")
    return Period(kind, True, start, end, label, prev_start, prev_end, prev_label,
                  ALL_DAYS if kind == "Ngày" else day_type)


def by_day_type(h, day_type):
    """Lọc bảng gộp theo giờ (có cột weekend) theo loại ngày."""
    if day_type == WEEKDAYS:
        return h[~h["weekend"]]
    if day_type == WEEKENDS:
        return h[h["weekend"]]
    return h


def hour_slots(period, now=None):
    """Các giờ (đúng loại ngày) của kỳ đã trôi qua tính tới `now`: mẫu số của độ phủ dữ liệu."""
    slots = pd.date_range(period.start, min(period.end, now or datetime.now()), freq="h", inclusive="left")
    if period.day_type != ALL_DAYS:
        slots = slots[(slots.day_of_week >= 5) == (period.day_type == WEEKENDS)]
    return slots

