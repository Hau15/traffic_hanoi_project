"""Lưới giao thông toàn nội thành (bảng fact_cell_flow, mỗi dòng một ô lục giác H3): pandas thuần.

Mỗi ô lưu tổng theo chiều dài đường (road_m, closed_m, jam_m) và tỉ lệ tốc độ trung bình trên phần
không đóng, nên số liệu toàn thành phố phải tính lại theo trọng số chiều dài, không lấy trung bình
cộng các ô (một ô chỉ có 50 m ngõ không thể nặng bằng một ô có 2 km đường lớn).
"""
from dataclasses import dataclass

import h3
import pandas as pd

DENSE_ROAD_M = 1500      # ô có từ chừng này mét đường trở lên tô đậm nhất
MIN_ALPHA, MAX_ALPHA = 60, 190  # độ đậm của ô: ít đường (dữ liệu thưa) thì nhạt hơn


@dataclass(frozen=True)
class CitySummary:
    cells: int
    road_km: float
    jam_km: float
    closed_km: float
    speed_ratio: float | None   # tốc độ hiện tại / lúc đường vắng, trung bình theo chiều dài phần không đóng
    record_time: pd.Timestamp

    @property
    def jam_share(self):
        open_km = self.road_km - self.closed_km
        return self.jam_km / open_km if open_km > 0 else 0.0


def open_m(cells):
    return cells["road_m"] - cells["closed_m"]


def city_summary(cells):
    """Tổng hợp lần đo mới nhất của cả lưới; None nếu chưa có dữ liệu."""
    if cells.empty:
        return None
    measured = cells[cells["speed_ratio"].notna()]
    weight = open_m(measured)
    ratio = (measured["speed_ratio"] * weight).sum() / weight.sum() if weight.sum() > 0 else None
    return CitySummary(
        cells=len(cells), road_km=cells["road_m"].sum() / 1000, jam_km=cells["jam_m"].sum() / 1000,
        closed_km=cells["closed_m"].sum() / 1000, speed_ratio=ratio, record_time=cells["record_time"].max(),
    )


def with_hex(cells):
    """Thêm cột hex (mã H3 dạng chuỗi, H3HexagonLayer của pydeck cần) và alpha (độ đậm theo lượng đường)."""
    out = cells.copy()
    out["hex"] = out["h3_cell"].map(lambda c: h3.int_to_str(int(c)))
    density = (out["road_m"] / DENSE_ROAD_M).clip(upper=1)
    out["alpha"] = (MIN_ALPHA + density * (MAX_ALPHA - MIN_ALPHA)).round().astype(int)
    return out
