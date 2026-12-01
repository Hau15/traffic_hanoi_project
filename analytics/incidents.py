"""Sự cố TomTom: mức độ, ghép sự cố với tuyến theo vị trí, số sự cố trung bình có mặt cùng lúc."""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from analytics.geo import distance_to_paths_m

INCIDENT_NEAR_M = 60  # sự cố cách đoạn đường đo không quá ngần này mét thì tính là "trên tuyến"
SERIOUS = 3  # magnitudeOfDelay của TomTom: 3 = nghiêm trọng

# Mức độ ảnh hưởng của sự cố theo TomTom (magnitudeOfDelay), theo thứ tự hiển thị:
# các sự cố đang gây kẹt xe (3 > 2 > 1) trước, rồi tới 4 = đóng đường / công trình
# kéo dài (TomTom không ước tính thời gian trễ, thường kéo dài nhiều ngày), cuối cùng 0.
MAGNITUDE = {3: "Nghiêm trọng", 2: "Vừa", 1: "Nhẹ", 4: "Đóng đường / kéo dài", 0: "Chưa rõ"}
SEVERITY_RANK = {m: i for i, m in enumerate(MAGNITUDE)}


def incidents_per_road(paths, inc, weights=None):
    """Đếm sự cố (theo điểm giữa lat/lon) nằm trên từng tuyến, dựa vào khoảng cách tới đoạn đường đo.

    paths: mỗi đoạn một dòng (road_name, path). weights (tùy chọn): trọng số mỗi sự cố
    (vd. số lần đo có mặt); khi đó trả về tổng trọng số thay vì số sự cố.
    """
    if paths.empty or inc.empty:
        return pd.Series(dtype=int)
    w = np.ones(len(inc)) if weights is None else np.asarray(weights, dtype=float)
    counts = {}
    for road, group in paths.groupby("road_name"):
        if not any(len(p) >= 2 for p in group["path"]):
            continue
        near = distance_to_paths_m(inc["lon"].to_numpy(), inc["lat"].to_numpy(), group["path"]) <= INCIDENT_NEAR_M
        counts[road] = int(near.sum()) if weights is None else float(w[near].sum())
    return pd.Series(counts)


@dataclass
class ConcurrentIncidents:
    """Số sự cố trung bình có mặt cùng lúc trong một kỳ."""
    per_road: pd.Series         # tuyến -> số sự cố TB cùng lúc trên tuyến
    serious_per_road: pd.Series  # như trên, chỉ tính sự cố nghiêm trọng
    city: float                  # toàn Hà Nội


def concurrent_incidents(paths, points, n_batches):
    """Số sự cố TRUNG BÌNH CÓ MẶT CÙNG LÚC = tổng (số lần đo mỗi sự cố có mặt) / số lần đo trong kỳ.

    TomTom đổi mã sự cố liên tục (một vụ ùn tắc kéo dài có thể mang nhiều mã) nên KHÔNG đếm số mã khác
    nhau: con số đó bị thổi phồng nhiều lần. points: mỗi mã một dòng, có cột n_batches (số lần đo có mặt).
    Trả về None khi kỳ không có dữ liệu sự cố.
    """
    if points.empty or not n_batches:
        return None
    serious = points[points["magnitude_of_delay"] == SERIOUS]
    return ConcurrentIncidents(
        per_road=incidents_per_road(paths, points, points["n_batches"]) / n_batches,
        serious_per_road=incidents_per_road(paths, serious, serious["n_batches"]) / n_batches,
        city=points["n_batches"].sum() / n_batches,
    )
