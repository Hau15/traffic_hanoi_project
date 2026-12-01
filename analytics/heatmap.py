"""Lưới bản đồ nhiệt: hàng = tuyến, cột = giờ / ngày / tuần / tháng / thứ trong tuần, ô = phút chậm thêm TB.

Phạm vi luôn đúng kỳ đang chọn; chỉ đưa ra các kiểu cột có nghĩa với kỳ đó (vd. kỳ 1 tuần thì không
chia cột theo tuần/tháng vì chỉ ra 1 cột).
"""
from dataclasses import dataclass
from datetime import timedelta

import numpy as np
import pandas as pd

from analytics.periods import WEEKDAY_SHORT

HEAT_COLUMNS = ["Giờ", "Ngày", "Tuần", "Tháng", "Thứ trong tuần"]
HEAT_MAX_DAY_COLUMNS = 62  # quá số ngày này thì cột theo ngày quá dày, không đọc được
# So sánh giữa các ngày/tuần/tháng chỉ công bằng khi cùng khung giờ trong ngày
TIME_WINDOWS = {"Cả ngày": list(range(24)), "Cao điểm sáng (7–9h)": [7, 8],
                "Cao điểm chiều (16–19h)": [16, 17, 18], "Thấp điểm ban ngày (10–15h)": list(range(10, 16))}
DEFAULT_WINDOW = "Cao điểm chiều (16–19h)"
MIN_CELL_HOURS = 2  # ô (tuyến × ngày/tuần/tháng/thứ) có ít hơn ngần này giờ đo thì không hiện số


def heat_column_options(start, end):
    """Các kiểu cột dùng được cho kỳ [start, end): mỗi kiểu phải cho ít nhất 2 cột và không trùng kiểu khác."""
    n_days = (end - start).days
    weeks = len(pd.date_range(start - timedelta(days=start.weekday()), end - timedelta(days=1), freq="7D"))
    months = len(pd.date_range(start.replace(day=1), end - timedelta(days=1), freq="MS"))
    options = ["Giờ"]
    if 2 <= n_days <= HEAT_MAX_DAY_COLUMNS:
        options.append("Ngày")
    # Cột theo tuần/tháng chỉ có nghĩa khi kỳ dài hơn 1 tuần/1 tháng (tuần vắt qua 2 tháng không tính)
    if n_days > 7 and weeks >= 2:
        options.append("Tuần")
    if n_days > 31 and months >= 2:
        options.append("Tháng")
    if n_days > 7:  # trong vòng 1 tuần thì cột theo thứ trùng với cột theo ngày
        options.append("Thứ trong tuần")
    return options


def heat_columns(h, column, start, end):
    """Khóa cột cho từng dòng của h, danh sách khóa theo thứ tự hiển thị, và nhãn của từng cột."""
    if column == "Giờ":
        return h["hour"], list(range(24)), [f"{x:02d}h" for x in range(24)]
    if column == "Ngày":
        days = pd.date_range(start, end - timedelta(days=1), freq="D")
        return h["day"], list(days), [f"{WEEKDAY_SHORT[d.day_of_week].replace('Thứ ', 'T').replace('Chủ nhật', 'CN')}"
                                      f"<br>{d:%d/%m}" for d in days]
    if column == "Tuần":
        key = h["day"] - pd.to_timedelta(h["day"].dt.day_of_week, unit="D")  # thứ 2 đầu tuần
        first = pd.Timestamp(start) - timedelta(days=pd.Timestamp(start).day_of_week)
        weeks = list(pd.date_range(first, end - timedelta(days=1), freq="7D"))
        last = pd.Timestamp(end) - timedelta(days=1)
        spans = [(max(w, pd.Timestamp(start)), min(w + timedelta(days=6), last)) for w in weeks]
        labels = [f"{a:%d/%m}" if a == b else f"{a:%d/%m}–<br>{b:%d/%m}" for a, b in spans]
        return key, weeks, labels
    if column == "Tháng":
        months = list(pd.date_range(pd.Timestamp(start).replace(day=1), end - timedelta(days=1), freq="MS"))
        return h["day"].dt.to_period("M").dt.to_timestamp(), months, [f"Th{m.month}" for m in months]
    return h["day"].dt.day_of_week, list(range(7)), WEEKDAY_SHORT  # Thứ trong tuần


@dataclass
class HeatGrid:
    """Các ma trận (hàng = tuyến theo road_order, cột = khóa) để vẽ bản đồ nhiệt."""
    delay: pd.DataFrame   # phút chậm thêm TB; NaN ở ô không có dữ liệu hoặc quá ít giờ đo
    hours: pd.DataFrame   # số giờ đo của ô
    days: pd.DataFrame    # số ngày có dữ liệu của ô
    low: pd.DataFrame     # True = ô có dữ liệu nhưng dưới MIN_CELL_HOURS giờ đo (không đủ để so sánh)
    labels: list

    @property
    def n_low(self):
        return int(self.low.values.sum())


def heat_grid(h, column, window, road_order, start, end):
    """Gộp bảng theo giờ thành lưới tuyến × cột; cột không phải "Giờ" chỉ tính các giờ trong `window`."""
    if column != "Giờ":
        h = h[h["hour"].isin(TIME_WINDOWS[window])]
    key, keys, labels = heat_columns(h, column, start, end)
    g = h.assign(col=key).groupby(["road_name", "col"]).agg(
        delay_sum=("delay_sum", "sum"), n=("n", "sum"), days=("day", "nunique"),
        hours=("hour", "size"))  # mỗi dòng của h là một giờ đo (tuyến, ngày, giờ)
    g = g.reindex(pd.MultiIndex.from_product([list(road_order), keys], names=["road_name", "col"]))

    def grid(values):
        return values.unstack("col").reindex(index=road_order, columns=keys)

    delay, hours, days = grid(g["delay_sum"] / g["n"]), grid(g["hours"]).fillna(0), grid(g["days"]).fillna(0)
    # Cột theo giờ: mỗi ô đã là một giờ đo cụ thể nên không có ô "quá ít dữ liệu"
    low = (hours > 0) & (hours < MIN_CELL_HOURS) if column != "Giờ" else hours < 0
    return HeatGrid(delay.where(~low), hours, days, low, labels)


def color_max(grid):
    """Mốc trên của thang màu: phân vị 95 (để vài ô quá cao không làm nhạt cả bản đồ), tối thiểu 5 phút."""
    shown = grid.delay.values[np.isfinite(grid.delay.values)]
    return max(5.0, float(np.percentile(shown, 95))) if shown.size else 5.0
