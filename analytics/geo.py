"""Hình học trên bản đồ: đổi độ sang mét quanh Hà Nội, độ dài đoạn đường, khoảng cách điểm–đoạn thẳng."""
import json
import math

import numpy as np

from roads import HANOI_CENTER

# Số mét ứng với 1 độ kinh / vĩ quanh Hà Nội (đủ chính xác cho khoảng cách vài km)
M_PER_DEG_LON = 111_320 * math.cos(math.radians(HANOI_CENTER[0]))
M_PER_DEG_LAT = 110_540


def explode_paths(geometry):
    """Bảng road_geometry (road_name, paths JSON) -> mỗi đoạn một dòng: road_name, path (list [lon, lat])."""
    return (geometry.assign(path=geometry["paths"].map(json.loads))
            .explode("path")[["road_name", "path"]].dropna())


def path_km(path):
    """Độ dài (km) của một đường gấp khúc [[lon, lat], ...]."""
    return sum(math.hypot((b[0] - a[0]) * M_PER_DEG_LON, (b[1] - a[1]) * M_PER_DEG_LAT)
               for a, b in zip(path, path[1:])) / 1000


def road_lengths(paths):
    """Độ dài (km) đoạn đường đo của từng tuyến = tổng các đoạn của tuyến đó."""
    return paths.assign(km=paths["path"].map(path_km)).groupby("road_name")["km"].sum()


def distance_to_paths_m(lon, lat, paths):
    """Khoảng cách (m) từ mỗi điểm (mảng lon, lat) tới đường gấp khúc gần nhất trong `paths`."""
    segs = [np.hstack([a[:-1], a[1:]]) for a in map(np.asarray, paths) if len(a) >= 2]
    if not segs:
        return np.full(len(lon), np.inf)
    px, py = np.asarray(lon) * M_PER_DEG_LON, np.asarray(lat) * M_PER_DEG_LAT
    # Mỗi hàng là một đoạn thẳng (lon1, lat1, lon2, lat2) -> đổi cả 4 cột sang mét
    x1, y1, x2, y2 = (np.vstack(segs) * np.array([M_PER_DEG_LON, M_PER_DEG_LAT] * 2)).T
    dx, dy = x2 - x1, y2 - y1
    # Chiếu điểm lên từng đoạn thẳng, kẹp trong [0, 1] để không vượt quá hai đầu mút
    t = ((px[:, None] - x1) * dx + (py[:, None] - y1) * dy) / np.maximum(dx * dx + dy * dy, 1e-9)
    t = t.clip(0, 1)
    return np.hypot(px[:, None] - (x1 + t * dx), py[:, None] - (y1 + t * dy)).min(axis=1)

