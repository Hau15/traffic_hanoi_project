"""Số liệu của báo cáo tuần (pandas thuần): đầu vào là các bảng mart theo giờ (pipeline/marts.py).

Nguyên tắc để kết luận không sai khi dữ liệu đứt quãng (máy tắt):
- Chỉ dùng những giờ có ít nhất MIN_HOUR_N/6 lần đo.
- So với tuần trước CHỈ trên các khung giờ cả hai tuần đều có dữ liệu (như analytics.metrics.compare_periods).
- Ghi rõ số ngày đủ dữ liệu; dưới MIN_RELIABLE_DAYS ngày thì báo cáo chỉ để tham khảo.
"""
from dataclasses import dataclass
from datetime import date, timedelta

import h3
import numpy as np
import pandas as pd

from analytics import export, geo
from analytics.metrics import compare_periods, per_road_stats, summarize, with_km

PEAK_HOURS = (7, 8, 16, 17, 18)  # giờ cao điểm: 7–9h và 16–19h
RELIABLE = 0.9                   # ngày có độ phủ nguồn chính >= 90% là ngày đủ dữ liệu
MIN_RELIABLE_DAYS = 4            # tuần có ít hơn ngần này ngày đủ dữ liệu: chỉ để tham khảo
MIN_HOUR_N = 3                   # giờ có ít hơn 3/6 lần đo thì bỏ
HOTSPOT_MIN_ROAD_M = 300         # ô có quá ít đường (vài chục mét ngõ) thì không xếp hạng
HOTSPOT_MIN_HOURS = 3            # ô phải có dữ liệu ở ít nhất ngần này giờ cao điểm trong tuần
NEAR_ROAD_M = 500                # điểm nóng cách một tuyến theo dõi không quá ngần này mét thì ghi "gần tuyến"
TOP_HOTSPOTS = 10


def week_start(day):
    """Thứ Hai của tuần chứa `day`."""
    return day - timedelta(days=day.weekday())


def last_complete_week(today):
    """Thứ Hai của tuần gần nhất đã kết thúc (chạy sáng thứ Hai -> tuần vừa qua)."""
    return week_start(today) - timedelta(days=7)


@dataclass
class WeeklyData:
    """Dữ liệu đầu vào cho một tuần, đọc từ mart (pipeline/report.py)."""
    start: date
    road: pd.DataFrame            # mart_road_hourly của tuần, dạng bảng `h` (xem analytics.metrics)
    prev_road: pd.DataFrame       # như trên, tuần trước
    cells: pd.DataFrame           # mart_cell_hourly của tuần (day, hour, h3_cell, n, *_m_sum)
    incidents: pd.DataFrame       # mart_incident_hourly của tuần (day, hour, batches, *_sum)
    prev_incidents: pd.DataFrame
    coverage: pd.DataFrame        # v_coverage_daily của tuần: day, feed, completeness
    lengths: pd.Series            # độ dài đoạn đo (km) theo tuyến
    paths: pd.DataFrame           # hình dạng các tuyến: road_name, path


@dataclass
class WeeklyReport:
    start: date
    end: date                     # Chủ nhật (tính cả ngày đó)
    coverage: pd.DataFrame        # nguồn × 7 ngày, giá trị 0–1
    good_days: int
    peak: dict | None             # summarize() giờ cao điểm: delay (phút TB mỗi tuyến), hours, n
    peak_change: float | None     # so với tuần trước trên giờ cao điểm chung (phút)
    common_peak_hours: list
    worst_hour: tuple | None      # (giờ, phút chậm thêm TB) tệ nhất trong ngày
    roads: pd.DataFrame           # mỗi tuyến một dòng, tệ nhất trước
    hotspots: pd.DataFrame        # ô H3 kẹt nhiều nhất giờ cao điểm
    incidents: dict | None

    @property
    def reliable(self):
        return self.good_days >= MIN_RELIABLE_DAYS


def reliable_hours(h):
    return h[h["n"] >= MIN_HOUR_N]


def road_changes(cur, prev):
    """Phút chậm thêm (giờ cao điểm) tuần này trừ tuần trước, mỗi tuyến chỉ so trên khung giờ chung."""
    keys = ["road_name", "hour"]
    c = cur.groupby(keys)[["delay_sum", "n"]].sum()
    p = prev.groupby(keys)[["delay_sum", "n"]].sum()
    common = c.index.intersection(p.index)
    if common.empty:
        return pd.Series(dtype=float)
    c, p = c.loc[common].groupby(level=0).sum(), p.loc[common].groupby(level=0).sum()
    return c["delay_sum"] / c["n"] - p["delay_sum"] / p["n"]


def road_table(h, prev):
    """Mỗi tuyến: phút chậm thêm giờ cao điểm, giờ nên tránh / nên đi, số giờ ùn tắc, thay đổi so với tuần trước."""
    if h.empty:
        return pd.DataFrame()
    min_days = 2 if h["day"].nunique() >= 2 else 1
    stats = per_road_stats(h, min_days, pd.Series(dtype=float)).set_index("road_name")
    peak = h[h["hour"].isin(PEAK_HOURS)].groupby("road_name")
    stats["peak_delay"] = peak["delay_sum"].sum() / peak["n"].sum()
    stats["change"] = road_changes(h[h["hour"].isin(PEAK_HOURS)], prev[prev["hour"].isin(PEAK_HOURS)])
    cols = ["km", "peak_delay", "delay", "avoid_hour", "avoid_delay", "best_hour", "best_delay",
            "jam_hours", "hours", "change"]
    return stats[cols].sort_values(["peak_delay", "delay"], ascending=False, na_position="last").reset_index()


def hotspots(cells, paths, top=TOP_HOTSPOTS):
    """Ô H3 có tỉ lệ đường kẹt cao nhất trong giờ cao điểm, kèm tâm ô và tuyến theo dõi gần nhất."""
    columns = ["h3", "lat", "lon", "jam_share", "speed_ratio", "road_km", "hours", "near_road", "near_m"]
    if cells.empty:
        return pd.DataFrame(columns=columns)
    peak = cells[cells["hour"].isin(PEAK_HOURS) & (cells["n"] >= MIN_HOUR_N)]
    g = peak.groupby("h3_cell").agg(n=("n", "sum"), road=("road_m_sum", "sum"), open=("open_m_sum", "sum"),
                                    jam=("jam_m_sum", "sum"), ratio=("ratio_m_sum", "sum"), hours=("hour", "size"))
    g = g[(g["hours"] >= HOTSPOT_MIN_HOURS) & (g["road"] / g["n"] >= HOTSPOT_MIN_ROAD_M) & (g["open"] > 0)]
    if g.empty:
        return pd.DataFrame(columns=columns)
    g = g.assign(jam_share=g["jam"] / g["open"], speed_ratio=g["ratio"] / g["open"], road_km=g["road"] / g["n"] / 1000)
    g = g.sort_values(["jam_share", "speed_ratio"], ascending=[False, True]).head(top).reset_index()
    g["h3"] = g["h3_cell"].map(lambda c: h3.int_to_str(int(c)))
    centers = g["h3"].map(h3.cell_to_latlng)
    g["lat"], g["lon"] = centers.map(lambda p: p[0]), centers.map(lambda p: p[1])
    g["near_road"], g["near_m"] = None, np.nan
    if not paths.empty:
        dist = pd.DataFrame({road: geo.distance_to_paths_m(g["lon"], g["lat"], grp["path"].tolist())
                             for road, grp in paths.groupby("road_name")})
        nearest, near_m = dist.idxmin(axis=1), dist.min(axis=1)
        g["near_road"] = nearest.where(near_m <= NEAR_ROAD_M)
        g["near_m"] = near_m.where(near_m <= NEAR_ROAD_M)
    return g[columns]


def incident_stats(inc, prev):
    """Số sự cố đang diễn ra cùng lúc (trung bình), giờ nhiều nhất, thay đổi so với tuần trước (giờ chung)."""
    if inc.empty or inc["batches"].sum() == 0:
        return None
    b = inc["batches"].sum()
    by_hour = inc.groupby("hour")[["incidents_sum", "batches"]].sum()
    per_hour = by_hour["incidents_sum"] / by_hour["batches"]
    out = {"avg": inc["incidents_sum"].sum() / b, "serious": inc["serious_sum"].sum() / b,
           "closures": inc["closure_sum"].sum() / b, "peak_hour": int(per_hour.idxmax()),
           "peak_avg": float(per_hour.max()), "change": None}
    if not prev.empty:
        common = sorted(set(inc["hour"]) & set(prev["hour"]))
        if common:
            c, p = inc[inc["hour"].isin(common)], prev[prev["hour"].isin(common)]
            out["change"] = (c["incidents_sum"].sum() / c["batches"].sum()
                             - p["incidents_sum"].sum() / p["batches"].sum())
    return out


def build(data):
    end = data.start + timedelta(days=6)
    coverage = export.coverage_matrix(data.coverage, data.start, end)
    h = with_km(reliable_hours(data.road), data.lengths)
    prev = with_km(reliable_hours(data.prev_road), data.lengths)
    peak_h, prev_peak = h[h["hour"].isin(PEAK_HOURS)], prev[prev["hour"].isin(PEAK_HOURS)]
    cmp = compare_periods(peak_h, prev_peak) if not peak_h.empty and not prev_peak.empty else None

    worst = None
    if not h.empty:
        hourly = h.groupby("hour").agg(d=("delay_sum", "sum"), n=("n", "sum"))
        hourly = hourly["d"] / hourly["n"]
        worst = (int(hourly.idxmax()), float(hourly.max()))

    return WeeklyReport(
        start=data.start, end=end, coverage=coverage,
        good_days=export.good_days(coverage, threshold=RELIABLE),
        peak=summarize(peak_h) if not peak_h.empty else None,
        peak_change=cmp.delay_change if cmp else None,
        common_peak_hours=cmp.common_hours if cmp else [],
        worst_hour=worst, roads=road_table(h, prev),
        hotspots=hotspots(data.cells, data.paths),
        incidents=incident_stats(reliable_batches(data.incidents), reliable_batches(data.prev_incidents)),
    )


def reliable_batches(inc):
    return inc[inc["batches"] >= MIN_HOUR_N] if not inc.empty else inc
