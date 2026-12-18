"""Số liệu của báo cáo ngày và báo cáo tuần (pandas thuần): đầu vào là các bảng mart theo giờ (pipeline/marts.py).

Kỳ so sánh luôn lùi đúng 7 ngày: báo cáo tuần so với tuần trước, báo cáo ngày so với CÙNG THỨ tuần trước
(thứ Bảy với thứ Bảy: so với hôm qua sẽ lẫn chênh lệch ngày thường / cuối tuần).

Nguyên tắc để kết luận không sai khi dữ liệu đứt quãng (máy tắt):
- Chỉ dùng những giờ có ít nhất MIN_HOUR_N/6 lần đo.
- So với kỳ trước CHỈ trên các khung giờ cả hai kỳ đều có dữ liệu (như analytics.metrics.compare_periods).
- Ghi rõ độ phủ dữ liệu; kỳ ít dữ liệu thì báo cáo ghi "chỉ để tham khảo".
"""
from dataclasses import dataclass
from datetime import date, timedelta

import h3
import numpy as np
import pandas as pd

from analytics import export, geo, holidays
from analytics import weather as wx
from analytics.metrics import compare_periods, per_road_stats, summarize, with_km

DAY, WEEK = "day", "week"
KIND_DAYS = {DAY: 1, WEEK: 7}
COMPARE_BACK = timedelta(days=7)  # kỳ so sánh: tuần trước / cùng thứ tuần trước
MAIN_FEED = "tomtom-flow"        # nguồn chính để đánh giá độ phủ

PEAK_HOURS = (7, 8, 16, 17, 18)  # giờ cao điểm: 7–9h và 16–19h
RELIABLE = 0.9                   # ngày có độ phủ nguồn chính >= 90% là ngày đủ dữ liệu
MIN_RELIABLE_DAYS = 4            # tuần có ít hơn ngần này ngày đủ dữ liệu: chỉ để tham khảo
MIN_DAY_COVERAGE = 0.75          # báo cáo ngày: dưới 75% số lần đo (vd. máy tắt cả buổi sáng) thì chỉ để tham khảo
MIN_HOUR_N = 3                   # giờ có ít hơn 3/6 lần đo thì bỏ
HOTSPOT_MIN_ROAD_M = 300         # ô có quá ít đường (vài chục mét ngõ) thì không xếp hạng
HOTSPOT_MIN_HOURS = 3            # ô phải có dữ liệu ở ít nhất ngần này giờ cao điểm trong kỳ
NEAR_ROAD_M = 500                # điểm nóng cách một tuyến theo dõi không quá ngần này mét thì ghi "gần tuyến"
TOP_HOTSPOTS = 10


def week_start(day):
    """Thứ Hai của tuần chứa `day`."""
    return day - timedelta(days=day.weekday())


def period_start(kind, day):
    return week_start(day) if kind == WEEK else day


def last_complete(kind, today):
    """Kỳ gần nhất đã kết thúc: hôm qua / tuần trước (chạy sáng thứ Hai -> tuần vừa qua)."""
    return week_start(today) - timedelta(days=7) if kind == WEEK else today - timedelta(days=1)


@dataclass
class ReportData:
    """Dữ liệu đầu vào cho một kỳ, đọc từ mart (pipeline/report.py)."""
    kind: str
    start: date
    road: pd.DataFrame            # mart_road_hourly của kỳ, dạng bảng `h` (xem analytics.metrics)
    prev_road: pd.DataFrame       # như trên, kỳ so sánh
    cells: pd.DataFrame           # mart_cell_hourly của kỳ (day, hour, h3_cell, n, *_m_sum)
    incidents: pd.DataFrame       # mart_incident_hourly của kỳ (day, hour, batches, *_sum)
    prev_incidents: pd.DataFrame
    coverage: pd.DataFrame        # v_coverage_daily của kỳ: day, feed, completeness
    lengths: pd.Series            # độ dài đoạn đo (km) theo tuyến
    paths: pd.DataFrame           # hình dạng các tuyến: road_name, path
    weather: pd.DataFrame = None  # weather_hourly của kỳ: day, hour, precipitation_mm, temperature_c


@dataclass
class Report:
    kind: str
    start: date
    end: date                     # ngày cuối của kỳ (tính cả ngày đó)
    coverage: pd.DataFrame        # nguồn × ngày, giá trị 0–1
    main_coverage: float          # độ phủ trung bình của nguồn chính trong kỳ
    good_days: int
    peak: dict | None             # summarize() giờ cao điểm: delay (phút TB mỗi tuyến), hours, n
    peak_change: float | None     # so với kỳ trước trên giờ cao điểm chung (phút)
    common_peak_hours: list
    worst_hour: tuple | None      # (giờ, phút chậm thêm TB) tệ nhất trong ngày
    hourly: pd.DataFrame          # theo giờ trong ngày: delay (phút TB mỗi tuyến), incidents (sự cố cùng lúc)
    roads: pd.DataFrame           # mỗi tuyến một dòng, tệ nhất trước
    hotspots: pd.DataFrame        # ô H3 kẹt nhiều nhất giờ cao điểm
    incidents: dict | None
    holidays: list = None         # [(date, tên)] ngày lễ trong kỳ
    prev_holidays: list = None    # như trên, kỳ so sánh
    weather: dict | None = None   # weather_summary(): giờ mưa, tổng mm, nhiệt độ thấp/cao nhất

    @property
    def prev_start(self):
        return self.start - COMPARE_BACK

    @property
    def reliable(self):
        if self.kind == WEEK:
            return self.good_days >= MIN_RELIABLE_DAYS
        return self.main_coverage >= MIN_DAY_COVERAGE


def reliable_hours(h):
    return h[h["n"] >= MIN_HOUR_N]


def road_changes(cur, prev):
    """Phút chậm thêm (giờ cao điểm) kỳ này trừ kỳ so sánh, mỗi tuyến chỉ so trên khung giờ chung."""
    keys = ["road_name", "hour"]
    c = cur.groupby(keys)[["delay_sum", "n"]].sum()
    p = prev.groupby(keys)[["delay_sum", "n"]].sum()
    common = c.index.intersection(p.index)
    if common.empty:
        return pd.Series(dtype=float)
    c, p = c.loc[common].groupby(level=0).sum(), p.loc[common].groupby(level=0).sum()
    return c["delay_sum"] / c["n"] - p["delay_sum"] / p["n"]


def road_table(h, prev):
    """Mỗi tuyến: phút chậm thêm giờ cao điểm, giờ nên tránh / nên đi, số giờ ùn tắc, thay đổi so với kỳ so sánh."""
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
    """Số sự cố đang diễn ra cùng lúc (trung bình), giờ nhiều nhất, thay đổi so với kỳ so sánh (giờ chung)."""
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


def hourly_profile(h, inc):
    """Phút chậm thêm TB mỗi tuyến và số sự cố cùng lúc, theo giờ trong ngày (chỉ giờ có dữ liệu)."""
    delay = incidents = pd.Series(dtype=float)
    if not h.empty:
        g = h.groupby("hour")[["delay_sum", "n"]].sum()
        delay = g["delay_sum"] / g["n"]
    if not inc.empty:
        i = inc.groupby("hour")[["incidents_sum", "batches"]].sum()
        incidents = i["incidents_sum"] / i["batches"]
    out = pd.concat({"delay": delay, "incidents": incidents}, axis=1)
    out.index = out.index.astype(int)
    return out.sort_index()


def weather_summary(w):
    """Mưa và nhiệt độ trong kỳ; None nếu chưa có dữ liệu thời tiết."""
    if w is None or w.empty:
        return None
    wet = w[w["precipitation_mm"] >= wx.WET_MM]
    return {"wet_hours": len(wet), "peak_wet_hours": int(wet["hour"].isin(PEAK_HOURS).sum()),
            "heavy_hours": int((w["precipitation_mm"] >= wx.HEAVY_MM).sum()),
            "total_mm": float(w["precipitation_mm"].sum()),
            "wet_by_hour": wet.groupby("hour")["precipitation_mm"].sum(),
            "t_min": float(w["temperature_c"].min()), "t_max": float(w["temperature_c"].max())}


def build(data):
    end = data.start + timedelta(days=KIND_DAYS[data.kind] - 1)
    coverage = export.coverage_matrix(data.coverage, data.start, end)
    h = with_km(reliable_hours(data.road), data.lengths)
    prev = with_km(reliable_hours(data.prev_road), data.lengths)
    peak_h, prev_peak = h[h["hour"].isin(PEAK_HOURS)], prev[prev["hour"].isin(PEAK_HOURS)]
    cmp = compare_periods(peak_h, prev_peak) if not peak_h.empty and not prev_peak.empty else None
    inc, prev_inc = reliable_batches(data.incidents), reliable_batches(data.prev_incidents)

    hourly = hourly_profile(h, inc)
    delays = hourly["delay"].dropna()
    worst = (int(delays.idxmax()), float(delays.max())) if len(delays) else None
    main = coverage.loc[MAIN_FEED] if MAIN_FEED in coverage.index else pd.Series(dtype=float)

    return Report(
        kind=data.kind, start=data.start, end=end, coverage=coverage,
        main_coverage=float(main.mean()) if len(main) else 0.0,
        good_days=export.good_days(coverage, feed=MAIN_FEED, threshold=RELIABLE),
        peak=summarize(peak_h) if not peak_h.empty else None,
        peak_change=cmp.delay_change if cmp else None,
        common_peak_hours=cmp.common_hours if cmp else [],
        worst_hour=worst, hourly=hourly, roads=road_table(h, prev),
        hotspots=hotspots(data.cells, data.paths),
        incidents=incident_stats(inc, prev_inc),
        holidays=holidays.holidays_between(data.start, end + timedelta(days=1)),
        prev_holidays=holidays.holidays_between(data.start - COMPARE_BACK, end + timedelta(days=1) - COMPARE_BACK),
        weather=weather_summary(data.weather),
    )


def reliable_batches(inc):
    return inc[inc["batches"] >= MIN_HOUR_N] if not inc.empty else inc
