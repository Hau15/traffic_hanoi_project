"""Chỉ số giao thông tính bằng phút: thời gian đi hết đoạn đo của tuyến và số phút chậm thêm.

Hai dạng dữ liệu đầu vào:
- Ảnh chụp hiện tại: mỗi tuyến một dòng (current_speed, free_flow_speed km/h).
- Bảng gộp theo giờ `h` (từ dashboard.data.load_hourly): mỗi dòng là (tuyến, ngày, giờ) với
  n = số lần đo và các tổng *_pk_sum = số phút để đi 1 km. Nhân với độ dài tuyến (with_km) ra số phút.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

MIN_SPEED = 3        # km/h: tốc độ tối thiểu khi tính thời gian, tránh chia cho 0 khi đường bị chặn
SLOW_MIN = 3         # chậm thêm từ ngần này phút trở lên thì tính là "đang chậm"
JAM_RATIO = 0.5      # giờ có tốc độ TB dưới 50% bình thường là giờ ùn tắc
TRAVEL_HOURS = range(6, 22)  # "giờ nên đi" chỉ xét 6h–22h (nửa đêm thì đường nào cũng vắng)

# Mức theo tỉ lệ tốc độ hiện tại / tốc độ lúc vắng (thang 4 mức như TomTom, Google Maps)
LEVELS = [(0.75, "Thông thoáng"), (0.50, "Chậm"), (0.25, "Ùn tắc"), (0.00, "Tắc nghẽn")]


def status_of(ratio):
    for threshold, name in LEVELS:
        if ratio >= threshold:
            return name
    return LEVELS[-1][1]


def add_status(df):
    """Thêm ratio (tốc độ / tốc độ lúc vắng, kẹp trong [0, 1]) và status (tên mức)."""
    df = df.copy()
    df["ratio"] = (df["current_speed"] / df["free_flow_speed"]).where(df["free_flow_speed"] > 0, 1.0).clip(0, 1)
    df["status"] = df["ratio"].apply(status_of)
    return df


def minutes(km, speed):
    return km / np.maximum(speed, MIN_SPEED) * 60


def with_minutes(df, lengths):
    """Ảnh chụp tốc độ -> km, travel (phút đi hết đoạn đo), normal (lúc vắng), delay (chậm thêm)."""
    km = df["road_name"].map(lengths)
    travel = minutes(km, df["current_speed"])
    normal = minutes(km, df["free_flow_speed"])
    return df.assign(km=km, travel=travel, normal=normal, delay=(travel - normal).clip(lower=0))


def with_km(h, lengths):
    """Bảng gộp theo giờ: gắn độ dài tuyến (bỏ tuyến chưa biết độ dài) và đổi các tổng phút/km thành phút."""
    km = h["road_name"].map(lengths).astype(float)
    h = h[km.notna()].assign(km=km)
    return h.assign(travel_sum=h["tpk_sum"] * h["km"], normal_sum=h["fpk_sum"] * h["km"],
                    delay_sum=h["dpk_sum"] * h["km"], delay_max=h["dpk_max"] * h["km"])


def summarize(h):
    """Chỉ số tổng hợp (trung bình theo lần đo) của bảng gộp theo giờ đã gắn độ dài; None nếu rỗng."""
    n = h["n"].sum()
    if not n:
        return None
    return {"delay": h["delay_sum"].sum() / n, "travel": h["travel_sum"].sum() / n,
            "hours": len(h[["day", "hour"]].drop_duplicates()), "n": int(n)}


def hourly_delay(h, min_days):
    """Phút chậm thêm trung bình theo giờ trong ngày (chỉ giờ có dữ liệu ở >= min_days ngày)."""
    g = h.groupby("hour").agg(delay_sum=("delay_sum", "sum"), n=("n", "sum"), days=("day", "nunique"))
    g = g[g["days"] >= min_days]
    return g["delay_sum"] / g["n"]


def per_road_stats(h, min_days, incidents):
    """Mỗi tuyến một dòng, tuyến chậm thêm nhiều nhất trước.

    Cột: km, travel, normal, delay (phút TB), delay_max, n (số lần đo), jam_hours / hours (số giờ ùn tắc /
    số giờ có dữ liệu), avoid_hour / avoid_delay (giờ chậm thêm nhiều nhất), best_hour / best_delay (giờ
    chậm thêm ít nhất trong TRAVEL_HOURS; NaN nếu không có), incidents (theo Series `incidents`).
    Giờ nên tránh / nên đi chỉ xét khung giờ có dữ liệu ở ít nhất min_days ngày.
    """
    g = h.groupby("road_name")
    out = pd.DataFrame({
        "km": g["km"].first(),
        "travel": g["travel_sum"].sum() / g["n"].sum(),
        "normal": g["normal_sum"].sum() / g["n"].sum(),
        "delay": g["delay_sum"].sum() / g["n"].sum(),
        "delay_max": g["delay_max"].max(),
        "n": g["n"].sum(),
    })
    # Giờ ùn tắc: giờ (một tuyến, một ngày, một khung giờ) có tốc độ TB dưới JAM_RATIO bình thường
    bucket_ratio = h["ratio_sum"] / h["n"]
    out["jam_hours"] = h[bucket_ratio < JAM_RATIO].groupby("road_name").size().reindex(out.index).fillna(0).astype(int)
    out["hours"] = g.size()
    hourly = h.groupby(["road_name", "hour"]).agg(delay_sum=("delay_sum", "sum"), n=("n", "sum"),
                                                   days=("day", "nunique")).reset_index()
    hourly = hourly[hourly["days"] >= min_days].assign(d=lambda x: x["delay_sum"] / x["n"])
    for col, pick, cand in (("avoid", "idxmax", hourly),
                            ("best", "idxmin", hourly[hourly["hour"].isin(TRAVEL_HOURS)])):
        sel = cand.loc[getattr(cand.groupby("road_name")["d"], pick)()].set_index("road_name") \
            if len(cand) else cand.set_index("road_name")
        out[f"{col}_hour"] = sel["hour"].reindex(out.index)
        out[f"{col}_delay"] = sel["d"].reindex(out.index)
    out["incidents"] = out.index.map(incidents).fillna(0) if len(incidents) else 0.0
    return out.reset_index().sort_values("delay", ascending=False)


@dataclass
class Comparison:
    """So sánh công bằng giữa hai kỳ: chỉ trên các khung giờ trong ngày cả hai kỳ đều có dữ liệu."""
    common_hours: list
    current: dict | None   # summarize() của kỳ này trên common_hours
    previous: dict | None  # summarize() của kỳ trước trên common_hours

    @property
    def delay_change(self):
        """Số phút chậm thêm của kỳ này hơn kỳ trước (None nếu không so được)."""
        return self.current["delay"] - self.previous["delay"] if self.previous else None


def compare_periods(h, prev_h):
    """Kỳ đo giờ cao điểm so với kỳ chỉ đo buổi tối sẽ chênh giả tạo, nên chỉ so trên giờ chung."""
    common = sorted(set(h["hour"]) & set(prev_h["hour"]))
    if not common:
        return Comparison(common, None, None)
    return Comparison(common, summarize(h[h["hour"].isin(common)]), summarize(prev_h[prev_h["hour"].isin(common)]))
