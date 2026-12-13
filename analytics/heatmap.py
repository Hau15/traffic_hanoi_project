"""Bản đồ nhiệt dòng thời gian của tab Lịch sử: hàng = tuyến, cột = từng giờ liên tục qua nhiều ngày,
ô = phút chậm thêm trung bình."""
from dataclasses import dataclass

import numpy as np
import pandas as pd


def scale_max(delay):
    shown = delay.values[np.isfinite(delay.values)]
    return max(5.0, float(np.percentile(shown, 95))) if shown.size else 5.0


@dataclass
class Timeline:
    """Bản đồ nhiệt kéo ngang: hàng = tuyến, cột = từng giờ liên tục của nhiều ngày (giờ của ngày này nối tiếp
    ngày kia), để người xem mở ra thấy một ngày rồi kéo trục ngang sang hôm qua, hôm kia..."""
    delay: pd.DataFrame   # phút chậm thêm TB; NaN = giờ không có dữ liệu
    n: pd.DataFrame       # số lần đo của ô


def timeline_grid(h, road_order, start, end, by_day=False):
    """Lưới tuyến × mỗi giờ (hoặc mỗi ngày nếu by_day) trong [start, end) từ bảng gộp theo giờ đã gắn độ dài.

    Ô theo giờ: n = số lần đo. Ô theo ngày: TB mọi lần đo trong ngày, n = số giờ có dữ liệu (ngày chỉ đo
    vài giờ buổi tối sẽ trông thông thoáng hơn thực tế, nên hiện số giờ khi rê chuột).
    """
    cols = pd.date_range(start, end, freq="D" if by_day else "h", inclusive="left")
    t = h["day"] if by_day else h["day"] + pd.to_timedelta(h["hour"], unit="h")
    g = h.assign(t=t, hours=1).groupby(["road_name", "t"])[["delay_sum", "n", "hours"]].sum()

    def grid(values):
        return values.unstack("t").reindex(index=list(road_order), columns=cols)

    if g.empty:
        empty = pd.DataFrame(index=list(road_order), columns=cols, dtype=float)
        return Timeline(empty, empty.fillna(0))
    return Timeline(grid(g["delay_sum"] / g["n"]), grid(g["hours" if by_day else "n"]).fillna(0))
