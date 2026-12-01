import json
import math
import os
import unicodedata
from datetime import date, datetime, timedelta

import mysql.connector
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import pydeck as pdk
import streamlit as st

from roads import ALL_ROADS, HANOI_CENTER

st.set_page_config(page_title="Giao thông Hà Nội", layout="wide")

REFRESH = "60s"

# Trạng thái theo tỉ lệ tốc độ hiện tại / tốc độ khi đường vắng (thang 4 mức như TomTom, Google Maps)
LEVELS = [  # (ngưỡng dưới, tên, màu)
    (0.75, "Thông thoáng", "#2e9e5b"),
    (0.50, "Chậm", "#e0a100"),
    (0.25, "Ùn tắc", "#e8590c"),
    (0.00, "Tắc nghẽn", "#c92a2a"),
]
COLORS = {name: color for _, name, color in LEVELS}
CONGESTED = {"Ùn tắc", "Tắc nghẽn"}  # tỉ lệ < 0.5
INCIDENT_RGB = [124, 58, 237]  # tím: tách biệt với dải màu của tuyến đường


def vn_num(value, decimals=1):
    """29.5 -> "29,5"; 1234 -> "1.234" (dấu phẩy thập phân, dấu chấm hàng nghìn)."""
    text = f"{value:,.{decimals}f}"
    return text.replace(",", "_").replace(".", ",").replace("_", ".")


def vn_time(ts):
    return f"{pd.Timestamp(ts):%H:%M %d/%m}"


def rgb_hex(rgb):
    return "#" + "".join(f"{c:02x}" for c in rgb)


def hex_to_rgb(color):
    return [int(color[i:i + 2], 16) for i in (1, 3, 5)]


# Mốc màu cho dải màu liên tục trên bản đồ: tỉ lệ -> màu
_GRADIENT = [(0.25, hex_to_rgb("#c92a2a")), (0.50, hex_to_rgb("#e8590c")),
             (0.75, hex_to_rgb("#e0a100")), (1.00, hex_to_rgb("#2e9e5b"))]


def ratio_to_rgb(ratio):
    """Nội suy màu theo tỉ lệ tốc độ, để phân biệt cả các tuyến cùng trạng thái."""
    if ratio <= _GRADIENT[0][0]:
        return _GRADIENT[0][1]
    for (r0, c0), (r1, c1) in zip(_GRADIENT, _GRADIENT[1:]):
        if ratio <= r1:
            t = (ratio - r0) / (r1 - r0)
            return [round(a + (b - a) * t) for a, b in zip(c0, c1)]
    return _GRADIENT[-1][1]


def query(sql, params=None):
    conn = mysql.connector.connect(
        host=os.getenv("DB_HOST", "localhost"),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", "root"),
        database=os.getenv("DB_NAME", "traffic_db"),
    )
    try:
        return pd.read_sql(sql, conn, params=params)
    finally:
        conn.close()


@st.cache_data(ttl=30)
def load_current():
    return query("""
        SELECT f.road_name, f.current_speed, f.free_flow_speed, f.travel_time, f.record_time, f.api_source
        FROM fact_flow f
        JOIN (SELECT road_name, MAX(record_time) AS max_time
              FROM fact_flow GROUP BY road_name) latest
          ON f.road_name = latest.road_name AND f.record_time = latest.max_time
    """)


@st.cache_data(ttl=30)
def load_incidents():
    return query("""
        SELECT l.from_road, l.to_road, f.magnitude_of_delay, f.delay, f.length, t.record_time
        FROM fact_traffic f
        JOIN dim_location l ON f.location_id = l.location_id
        JOIN dim_time t ON f.time_id = t.time_id
        WHERE t.record_time = (SELECT MAX(record_time) FROM dim_time)
    """)


@st.cache_data(ttl=60)  # cùng chu kỳ làm mới: hình dạng đổi thì bản đồ cập nhật ngay
def load_geometry():
    return query("SELECT road_name, paths FROM road_geometry")


@st.cache_data(ttl=30)
def load_incident_points():
    return query("""
        SELECT l.from_road, l.to_road, f.delay, f.magnitude_of_delay, f.length, f.lat, f.lon
        FROM fact_traffic f
        JOIN dim_location l ON f.location_id = l.location_id
        JOIN dim_time t ON f.time_id = t.time_id
        WHERE t.record_time = (SELECT MAX(record_time) FROM dim_time)
          AND f.lat IS NOT NULL
    """)


def road_paths():
    """Mỗi đoạn của mỗi tuyến một dòng: road_name, path (list [lon, lat])."""
    geo = load_geometry()
    return geo.assign(path=geo["paths"].map(json.loads)).explode("path")[["road_name", "path"]].dropna()


INCIDENT_NEAR_M = 60  # sự cố cách đoạn đường đo không quá ngần này mét thì tính là "trên tuyến"


def incidents_per_road(paths, inc, weights=None):
    """Đếm sự cố (theo điểm giữa) nằm trên từng tuyến, dựa vào khoảng cách tới đoạn đường đo.

    weights (tùy chọn): trọng số mỗi sự cố (vd. số lần đo có mặt); khi đó trả về tổng trọng số.
    """
    if paths.empty or inc.empty:
        return pd.Series(dtype=int)
    kx, ky = 111_320 * math.cos(math.radians(HANOI_CENTER[0])), 110_540  # độ -> mét
    px_, py_ = inc["lon"].to_numpy() * kx, inc["lat"].to_numpy() * ky
    w = np.ones(len(inc)) if weights is None else np.asarray(weights, dtype=float)
    counts = {}
    for road, group in paths.groupby("road_name"):
        segs = [np.hstack([a[:-1], a[1:]]) for a in map(np.asarray, group["path"]) if len(a) >= 2]
        if not segs:
            continue
        x1, y1, x2, y2 = (np.vstack(segs) * [kx, ky, kx, ky]).T
        dx, dy = x2 - x1, y2 - y1
        t = ((px_[:, None] - x1) * dx + (py_[:, None] - y1) * dy) / np.maximum(dx * dx + dy * dy, 1e-9)
        t = t.clip(0, 1)
        dist = np.hypot(px_[:, None] - (x1 + t * dx), py_[:, None] - (y1 + t * dy)).min(axis=1)
        near = dist <= INCIDENT_NEAR_M
        counts[road] = int(near.sum()) if weights is None else float(w[near].sum())
    return pd.Series(counts)


def status_of(ratio):
    for threshold, name, _ in LEVELS:
        if ratio >= threshold:
            return name
    return LEVELS[-1][1]


def prepare(df):
    df = df.copy()
    df["ratio"] = (df["current_speed"] / df["free_flow_speed"]).where(df["free_flow_speed"] > 0, 1.0).clip(0, 1)
    df["status"] = df["ratio"].apply(status_of)
    return df


# ======================= Thời gian đi qua tuyến (dùng chung cho Tổng quan và Lịch sử) =======================

MIN_SPEED = 3  # km/h: tốc độ tối thiểu khi tính thời gian, tránh chia cho 0 khi đường bị chặn
SLOW_MIN = 3   # chậm thêm từ ngần này phút trở lên thì tính là "đang chậm"
LENGTH_NOTE = ("Thời gian tính trên đoạn đường mà API đo (độ dài ghi trong bảng). Với 4 tuyến nguồn HERE, "
               "độ dài là tổng các đoạn cùng tên nên có thể gồm cả hai chiều.")


def path_km(path):
    kx, ky = 111_320 * math.cos(math.radians(HANOI_CENTER[0])), 110_540
    return sum(math.hypot((b[0] - a[0]) * kx, (b[1] - a[1]) * ky) for a, b in zip(path, path[1:])) / 1000


def road_lengths():
    """Độ dài (km) đoạn đường đo của từng tuyến, từ hình dạng đường mới nhất."""
    paths = road_paths()
    return paths.assign(km=paths["path"].map(path_km)).groupby("road_name")["km"].sum()


def minutes(km, speed):
    return km / np.maximum(speed, MIN_SPEED) * 60


def fmt_min(x, signed=False):
    if x is None or x != x:
        return "—"
    return f"{'+' if signed and x > 0.05 else ''}{vn_num(x)}"


def hour_range(h):
    return f"{int(h):02d}–{int(h) + 1:02d}h"


# ======================= Tab Lịch sử: thống kê theo ngày / tuần / tháng / năm =======================

PERIOD_KINDS = ["Ngày", "Tuần", "Tháng", "Năm"]
DAY_TYPES = ["Tất cả", "Ngày thường", "Cuối tuần"]
LINE_METRICS = ["Chậm thêm (phút)", "Thời gian đi (phút)", "% tốc độ bình thường", "Tốc độ (km/h)"]
# Từ thời điểm này ingest_here.py mới lấy đủ các đoạn đúng tên của tuyến HERE
HERE_FIXED_AT = datetime(2026, 11, 30, 19, 17)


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


# Mỗi tuyến một màu cố định, dễ phân biệt (dựa trên bảng màu Kelly, bỏ các cặp màu gần giống nhau);
# bảng mặc định của Plotly chỉ 10 màu nên 17 tuyến sẽ bị trùng màu
KELLY_COLORS = ["#BE0032", "#0067A5", "#008856", "#F38400", "#875692", "#882D17", "#8DB600", "#E68FAC",
                "#17BECF", "#222222", "#848482", "#D62AD0", "#1A237E", "#C2B280", "#A1CAF1", "#F99379",
                "#2B3D26", "#C9A400"]
ROAD_COLORS = {road: KELLY_COLORS[i % len(KELLY_COLORS)] for i, road in enumerate(ALL_ROADS)}


@st.cache_data(ttl=300)
def load_hourly(start, end):
    """fact_flow gộp sẵn theo (tuyến, ngày, giờ) trong MySQL: cả năm cũng chỉ vài chục nghìn dòng.

    *_pk_sum = tổng số phút để đi 1 km (lúc đo / lúc đường vắng / phần chậm thêm); nhân với độ dài
    đoạn đo của tuyến là ra số phút.
    """
    h = query(f"""
        SELECT road_name, DATE(record_time) AS day, HOUR(record_time) AS hour,
               COUNT(*) AS n,
               SUM(LEAST(current_speed / free_flow_speed, 1)) AS ratio_sum,
               SUM(current_speed) AS speed_sum,
               SUM(60 / GREATEST(current_speed, {MIN_SPEED})) AS tpk_sum,
               SUM(60 / free_flow_speed) AS fpk_sum,
               SUM(GREATEST(60 / GREATEST(current_speed, {MIN_SPEED}) - 60 / free_flow_speed, 0)) AS dpk_sum,
               MAX(GREATEST(60 / GREATEST(current_speed, {MIN_SPEED}) - 60 / free_flow_speed, 0)) AS dpk_max
        FROM fact_flow
        WHERE record_time >= %s AND record_time < %s AND free_flow_speed > 0
        GROUP BY road_name, DATE(record_time), HOUR(record_time)
    """, (start, end))
    # Ép kiểu số rõ ràng: MySQL trả Decimal, và khi kỳ không có dòng nào pandas đoán sai kiểu cột
    h["n"] = h["n"].astype(int)
    num = ["ratio_sum", "speed_sum", "tpk_sum", "fpk_sum", "dpk_sum", "dpk_max"]
    h[num] = h[num].astype(float)
    h["hour"] = h["hour"].astype(int)
    h["day"] = pd.to_datetime(h["day"])
    h["weekend"] = h["day"].dt.day_of_week >= 5
    return h


@st.cache_data(ttl=300)
def load_period_incident_points(start, end):
    """Mỗi sự cố (theo mã TomTom) ghi nhận trong kỳ một dòng: vị trí, mức độ nặng nhất, số lần đo có mặt.

    TomTom đổi mã sự cố rất thường xuyên (một vụ ùn tắc kéo dài có thể mang nhiều mã), nên số mã khác nhau
    bị thổi phồng; dùng n_batches để tính số sự cố trung bình có mặt cùng lúc.
    """
    return query("""
        SELECT f.incident_id, MAX(f.magnitude_of_delay) AS magnitude_of_delay, AVG(f.lat) AS lat, AVG(f.lon) AS lon,
               COUNT(DISTINCT t.record_time) AS n_batches
        FROM fact_traffic f JOIN dim_time t ON f.time_id = t.time_id
        WHERE t.record_time >= %s AND t.record_time < %s AND f.incident_id <> '' AND f.lat IS NOT NULL
        GROUP BY f.incident_id
    """, (start, end))


@st.cache_data(ttl=300)
def load_incident_batch_count(start, end):
    """Số lần lấy dữ liệu sự cố trong kỳ (mỗi lần ~10 phút)."""
    return int(query("""
        SELECT COUNT(DISTINCT t.record_time) AS n FROM fact_traffic f JOIN dim_time t ON f.time_id = t.time_id
        WHERE t.record_time >= %s AND t.record_time < %s AND f.incident_id <> ''
    """, (start, end)).iloc[0]["n"])


@st.cache_data(ttl=300)
def data_range():
    r = query("SELECT MIN(record_time) AS lo, MAX(record_time) AS hi FROM fact_flow").iloc[0]
    return pd.Timestamp(r["lo"]).date(), pd.Timestamp(r["hi"]).date()


PERIOD_CHOICES = PERIOD_KINDS + ["Tùy chọn"]


@st.cache_data(ttl=300)
def data_days():
    d = query("SELECT DISTINCT DATE(record_time) AS d FROM fact_flow")
    return frozenset(pd.to_datetime(d["d"]).dt.date)


def period_options(kind, lo, today, days):
    """Các kỳ (tuần/tháng/năm) từ kỳ chứa hôm nay lùi về kỳ chứa ngày dữ liệu đầu tiên, mới nhất trước.

    Mỗi phần tử: (ngày bắt đầu kỳ, nhãn kèm số ngày có dữ liệu).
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
    """Khoảng tùy chọn được xử lý (độ chi tiết biểu đồ, cột bản đồ nhiệt...) như kỳ có độ dài tương đương."""
    return "Ngày" if n_days <= 1 else "Tuần" if n_days <= 7 else "Tháng" if n_days <= 62 else "Năm"


def by_day_type(h, day_type):
    if day_type == "Ngày thường":
        return h[~h["weekend"]]
    if day_type == "Cuối tuần":
        return h[h["weekend"]]
    return h


def hours_text(hours):
    """{11, 12, ..., 23} -> "11h–23h"; nhiều khoảng rời nhau thì nối bằng dấu phẩy."""
    hours, parts, i = sorted(set(int(x) for x in hours)), [], 0
    while i < len(hours):
        j = i
        while j + 1 < len(hours) and hours[j + 1] == hours[j] + 1:
            j += 1
        parts.append(f"{hours[i]}h" if i == j else f"{hours[i]}h–{hours[j]}h")
        i = j + 1
    return ", ".join(parts)


def with_km(h, lengths):
    """Gắn độ dài tuyến và đổi các tổng phút/km thành tổng phút."""
    km = h["road_name"].map(lengths).astype(float)
    h = h[km.notna()].assign(km=km)
    return h.assign(travel_sum=h["tpk_sum"] * h["km"], normal_sum=h["fpk_sum"] * h["km"],
                    delay_sum=h["dpk_sum"] * h["km"], delay_max=h["dpk_max"] * h["km"])


def summarize(h):
    """Chỉ số tổng hợp (trung bình theo lần đo) từ bảng gộp theo giờ đã gắn độ dài."""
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


TRAVEL_HOURS = range(6, 22)  # khung 6h–22h để chọn "giờ nên đi"


def per_road_stats(h, min_days, incidents):
    g = h.groupby("road_name")
    out = pd.DataFrame({
        "km": g["km"].first(),
        "travel": g["travel_sum"].sum() / g["n"].sum(),
        "normal": g["normal_sum"].sum() / g["n"].sum(),
        "delay": g["delay_sum"].sum() / g["n"].sum(),
        "delay_max": g["delay_max"].max(),
        "n": g["n"].sum(),
    })
    # Giờ ùn tắc: giờ (một tuyến, một ngày, một khung giờ) có tốc độ TB dưới 50% bình thường
    bucket_ratio = h["ratio_sum"] / h["n"]
    out["jam_hours"] = h[bucket_ratio < 0.5].groupby("road_name").size().reindex(out.index).fillna(0).astype(int)
    out["hours"] = g.size()
    # Giờ nên tránh / nên đi: chỉ xét khung giờ có dữ liệu ở ít nhất min_days ngày
    hourly = h.groupby(["road_name", "hour"]).agg(delay_sum=("delay_sum", "sum"), n=("n", "sum"),
                                                   days=("day", "nunique")).reset_index()
    hourly = hourly[hourly["days"] >= min_days].assign(d=lambda x: x["delay_sum"] / x["n"])
    for col, pick in (("avoid", "idxmax"), ("best", "idxmin")):
        # Giờ nên đi chỉ xét giờ người ta thực sự đi lại (nửa đêm thì đường nào cũng vắng)
        cand = hourly[hourly["hour"].isin(TRAVEL_HOURS)] if col == "best" else hourly
        sel = cand.loc[getattr(cand.groupby("road_name")["d"], pick)()].set_index("road_name") \
            if len(cand) else cand
        out[col] = [f"{hour_range(sel.at[r, 'hour'])} ({fmt_min(sel.at[r, 'd'], True)} phút)"
                    if r in sel.index else "—" for r in out.index]
    out["incidents"] = out.index.map(incidents).fillna(0) if len(incidents) else 0.0
    return out.reset_index().sort_values("delay", ascending=False)


@st.cache_data(ttl=60)
def load_raw(start, end):
    """Từng lần đo trong khoảng (dùng cho biểu đồ đường của Ngày/Tuần)."""
    return query("""
        SELECT road_name, record_time, current_speed, free_flow_speed
        FROM fact_flow
        WHERE record_time >= %s AND record_time < %s AND free_flow_speed > 0
    """, (start, end))


def break_gaps(df, step):
    """Chèn điểm trống khi hai điểm liền nhau cách quá 1,5 bước, để đường không nối qua khoảng mất dữ liệu."""
    out = []
    for _, g in df.sort_values("t").groupby("road_name", sort=False):
        gaps = g[g["t"].diff() > step * 1.5]
        out += [g, pd.DataFrame({"road_name": gaps["road_name"], "t": gaps["t"] - step / 2})]
    return pd.concat(out).sort_values("t") if out else df


def line_series(h, kind, start, end, day_type, lengths):
    """Giá trị từng tuyến theo độ chi tiết của kỳ (kèm điểm trống để ngắt đường) và bước thời gian."""
    if kind in ("Ngày", "Tuần"):
        r = load_raw(start, end)
        r = r.assign(t=pd.to_datetime(r["record_time"]).dt.floor("10min"))  # TomTom/HERE lệch nhau vài giây
        if day_type != "Tất cả":
            r = r[(r["t"].dt.day_of_week >= 5) == (day_type == "Cuối tuần")]
        tpk = 60 / r["current_speed"].clip(lower=MIN_SPEED)
        fpk = 60 / r["free_flow_speed"]
        g = r.assign(ratio_sum=(r["current_speed"] / r["free_flow_speed"]).clip(upper=1),
                     speed_sum=r["current_speed"], tpk_sum=tpk, dpk_sum=(tpk - fpk).clip(lower=0), n=1)
        step = timedelta(minutes=10)
    elif kind == "Tháng":
        g, step = h.assign(t=h["day"] + pd.to_timedelta(h["hour"], unit="h")), timedelta(hours=1)
    else:
        g, step = h.assign(t=h["day"]), timedelta(days=1)
    cols = ["ratio_sum", "speed_sum", "tpk_sum", "dpk_sum", "n"]
    g = g.groupby(["road_name", "t"])[cols].sum().reset_index()
    km = g["road_name"].map(lengths)
    g = g.assign(**{
        "% tốc độ bình thường": g["ratio_sum"] / g["n"] * 100,
        "Tốc độ (km/h)": g["speed_sum"] / g["n"],
        "Thời gian đi (phút)": g["tpk_sum"] / g["n"] * km,
        "Chậm thêm (phút)": g["dpk_sum"] / g["n"] * km,
    })
    return break_gaps(g, step), step


# Bản đồ nhiệt: hàng luôn là tuyến, phạm vi luôn đúng kỳ đang chọn. Chỉ đưa ra các kiểu cột có nghĩa
# với kỳ đó (vd. kỳ 1 tuần thì không chia cột theo tuần/tháng vì chỉ ra 1 cột).
HEAT_COLUMNS = ["Giờ", "Ngày", "Tuần", "Tháng", "Thứ trong tuần"]
HEAT_MAX_DAY_COLUMNS = 62  # quá số ngày này thì cột theo ngày quá dày, không đọc được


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
# So sánh giữa các ngày/tuần/tháng chỉ công bằng khi cùng khung giờ trong ngày
TIME_WINDOWS = {"Cả ngày": list(range(24)), "Cao điểm sáng (7–9h)": [7, 8],
                "Cao điểm chiều (16–19h)": [16, 17, 18], "Thấp điểm ban ngày (10–15h)": list(range(10, 16))}
MIN_CELL_HOURS = 2  # ô (tuyến × ngày/tuần/tháng/thứ) có ít hơn ngần này giờ đo thì không hiện số
WEEKDAY_SHORT = ["Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật"]
HEAT_COLORS = [[0, "#ffffff"], [0.25, "#fdd0a2"], [0.5, "#fd8d3c"], [0.75, "#d94801"], [1, "#7f2704"]]


def heat_columns(h, column, start, end):
    """Cột (khóa, nhãn) theo kiểu cột và kỳ; trả về (khóa cho từng dòng của h, danh sách khóa, nhãn)."""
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


def heatmap_figure(h, column, window, road_order, start, end):
    """Bản đồ nhiệt phút chậm thêm: hàng = tuyến, cột = giờ/ngày/tuần/tháng/thứ.

    Ô xám nhạt = không có dữ liệu; ô xám đậm = có dưới MIN_CELL_HOURS giờ đo (không đủ để so sánh).
    """
    if column != "Giờ":
        h = h[h["hour"].isin(TIME_WINDOWS[window])]
    key, keys, labels = heat_columns(h, column, start, end)
    g = h.assign(col=key).groupby(["road_name", "col"]).agg(
        delay_sum=("delay_sum", "sum"), n=("n", "sum"), days=("day", "nunique"),
        hours=("hour", "size"))  # mỗi dòng của h là một giờ đo (tuyến, ngày, giờ)
    full = pd.MultiIndex.from_product([list(road_order), keys], names=["road_name", "col"])
    g = g.reindex(full)
    z = (g["delay_sum"] / g["n"]).unstack("col").reindex(index=road_order, columns=keys)
    hours = g["hours"].unstack("col").reindex(index=road_order, columns=keys).fillna(0)
    days = g["days"].unstack("col").reindex(index=road_order, columns=keys).fillna(0)
    low = (hours > 0) & (hours < MIN_CELL_HOURS) if column != "Giờ" else hours < 0
    z_ok = z.where(~low)
    shown = z_ok.values[np.isfinite(z_ok.values)]
    zmax = max(5.0, float(np.percentile(shown, 95))) if shown.size else 5.0
    many = len(keys) > 31
    info = np.dstack([hours.values, days.values])
    fig = go.Figure(go.Heatmap(
        z=z_ok.values, x=labels, y=z.index, zmin=0, zmax=zmax, colorscale=HEAT_COLORS,
        text=[[fmt_min(v) if v == v else "" for v in row] for row in z_ok.values],
        texttemplate="" if many else "%{text}", textfont=dict(size=10), xgap=1, ygap=1, hoverongaps=False,
        colorbar=dict(title="phút"), customdata=info,
        hovertemplate="<b>%{y}</b> · %{x}<br>chậm thêm %{z:.1f} phút<br>"
                      "%{customdata[0]:.0f} giờ đo · %{customdata[1]:.0f} ngày<extra></extra>",
    ))
    if low.values.any():  # lớp riêng cho ô có quá ít giờ đo: xám đậm, vẫn rê chuột xem được lý do
        fig.add_trace(go.Heatmap(
            z=np.where(low.values, 1, np.nan), x=labels, y=z.index, colorscale=[[0, "#adb5bd"], [1, "#adb5bd"]],
            showscale=False, xgap=1, ygap=1, hoverongaps=False, customdata=info,
            hovertemplate="<b>%{y}</b> · %{x}<br>chỉ có %{customdata[0]:.0f} giờ đo: chưa đủ để so sánh"
                          "<extra></extra>"))
    fig.update_layout(height=110 + 24 * len(z), margin=dict(t=40, b=10, l=0, r=0), separators=",.",
                      plot_bgcolor="#e9ecef", yaxis=dict(autorange="reversed", type="category"),
                      xaxis=dict(type="category", tickangle=0))
    return fig, int(low.values.sum())


def tab_history():
    lo, hi = data_range()
    today, days_with_data = date.today(), data_days()
    # Một hàng điều khiển, mỗi ô vừa đủ rộng; ô không dùng được với kỳ đang chọn thì ẩn hẳn
    row = st.container(horizontal=True, gap="large", vertical_alignment="bottom")
    with row:
        choice = st.segmented_control("Thống kê theo", PERIOD_CHOICES, default="Ngày", key="period_kind",
                                      width="content") or "Ngày"
        custom = choice == "Tùy chọn"
        if choice == "Ngày":
            day = st.date_input("Chọn ngày", value=hi, min_value=lo, max_value=today, format="DD/MM/YYYY",
                                key="period_day", width=190, help=f"Có dữ liệu từ {lo:%d/%m/%Y} đến {hi:%d/%m/%Y}")
            kind = "Ngày"
        elif custom:
            picked = st.date_input("Từ ngày – đến ngày", value=(max(lo, hi - timedelta(days=6)), hi),
                                   min_value=lo, max_value=today, format="DD/MM/YYYY", key="period_range",
                                   width=270, help="Chọn ngày bắt đầu rồi ngày kết thúc trên lịch")
            d_from, d_to = (picked[0], picked[-1]) if picked else (hi, hi)
            day, kind = d_from, effective_kind((d_to - d_from).days + 1)
        else:
            kind = choice
            opts = period_options(kind, lo, today, days_with_data)
            default = next((i for i, (_, text) in enumerate(opts) if "có dữ liệu" in text), 0)
            day = st.selectbox(f"Chọn {kind.lower()}", [d for d, _ in opts], index=default,
                               format_func=dict(opts).get, key=f"period_pick_{kind}", width=360,
                               help="Mặc định là kỳ gần nhất có dữ liệu")
        day_type = "Tất cả"
        if kind != "Ngày":  # một ngày thì chỉ là ngày thường hoặc cuối tuần, không cần lọc
            day_type = st.segmented_control("Loại ngày", DAY_TYPES, default="Tất cả", key="period_day_type",
                                            width="content",
                                            help="Giao thông ngày thường và cuối tuần khác nhau nhiều, "
                                                 "nên tách ra khi xem tuần/tháng/năm") or "Tất cả"
    if custom:
        start = datetime.combine(d_from, datetime.min.time())
        end = datetime.combine(d_to, datetime.min.time()) + timedelta(days=1)
        n_days = (d_to - d_from).days + 1
        label = f"từ {d_from:%d/%m/%Y} đến {d_to:%d/%m/%Y}" if n_days > 1 else f"ngày {d_from:%d/%m/%Y}"
        prev_start, prev_end = start - (end - start), start
        prev_label = (f"{n_days} ngày liền trước ({prev_start:%d/%m} – {prev_end - timedelta(days=1):%d/%m/%Y})"
                      if n_days > 1 else f"ngày {prev_start:%d/%m/%Y}")
    else:
        start, end, label = period_bounds(kind, day)
        prev_start, prev_end, prev_label = period_bounds(kind, (start - timedelta(days=1)).date())
    suffix = "" if day_type == "Tất cả" else f" ({day_type.lower()})"
    min_days = 1 if kind == "Ngày" else 2
    lengths = road_lengths()

    raw = load_hourly(start, end)
    h = with_km(by_day_type(raw, day_type), lengths)
    cur = summarize(h)
    st.markdown(f"#### Thống kê {label}{suffix}")
    if cur is None:
        if len(raw):  # kỳ có dữ liệu, nhưng không có ngày nào thuộc loại ngày đang lọc
            have = sorted(raw["day"].dt.date.unique())
            st.info(f"Kỳ này chưa có dữ liệu vào {day_type.lower()}: các ngày có dữ liệu ("
                    + ", ".join(f"{WEEKDAY_SHORT[d.weekday()].lower()} {d:%d/%m}" for d in have)
                    + f") đều là {'cuối tuần' if day_type == 'Ngày thường' else 'ngày thường'}. "
                      f"Hãy chọn loại ngày «Tất cả» hoặc một kỳ khác.")
        else:
            st.info(f"Không có dữ liệu tốc độ trong kỳ này. "
                    f"Dữ liệu hiện có từ {lo:%d/%m/%Y} đến {hi:%d/%m/%Y}.")
        return
    prev_h = with_km(by_day_type(load_hourly(prev_start, prev_end), day_type), lengths)

    # Độ phủ: số giờ có dữ liệu / số giờ (đúng loại ngày) của kỳ đã trôi qua
    slots = pd.date_range(start, min(end, datetime.now()), freq="h", inclusive="left")
    if day_type != "Tất cả":
        slots = slots[(slots.day_of_week >= 5) == (day_type == "Cuối tuần")]
    coverage = cur["hours"] / max(len(slots), 1)
    # So sánh công bằng: chỉ trên các khung giờ trong ngày có dữ liệu ở CẢ hai kỳ
    common = sorted(set(h["hour"]) & set(prev_h["hour"]))
    cur_c = summarize(h[h["hour"].isin(common)]) if common else None
    prev_c = summarize(prev_h[prev_h["hour"].isin(common)]) if common else None
    if prev_c:
        compare = f"so với {prev_label}{suffix} trên khung {hours_text(common)} (khung cả hai kỳ đều có dữ liệu)"
    elif prev_h.empty:
        compare = f"{prev_label}{suffix} không có dữ liệu để so sánh"
    else:
        compare = f"không so sánh được với {prev_label} (hai kỳ không có khung giờ nào cùng có dữ liệu)"
    st.caption(f"Có dữ liệu {cur['hours']}/{len(slots)} giờ ({vn_num(coverage * 100, 0)}%), trong khung "
               f"**{hours_text(h['hour'])}** · {compare}"
               + (" · :orange[**ít dữ liệu, các con số chỉ mang tính tham khảo**]" if coverage < 0.5 else ""))

    inc_pts = load_period_incident_points(start, end)
    paths = road_paths()
    # TomTom đổi mã sự cố liên tục nên không đếm số mã: tính số sự cố TRUNG BÌNH CÓ MẶT CÙNG LÚC
    # = tổng (số lần đo mỗi sự cố có mặt) / số lần đo trong kỳ
    n_batches = load_incident_batch_count(start, end)
    if len(inc_pts) and n_batches:
        serious = inc_pts[inc_pts["magnitude_of_delay"] == 3]
        inc_on_road = incidents_per_road(paths, inc_pts, inc_pts["n_batches"]) / n_batches
        serious_on_road = incidents_per_road(paths, serious, serious["n_batches"]) / n_batches
        city_avg = inc_pts["n_batches"].sum() / n_batches
    else:
        inc_on_road = serious_on_road = pd.Series(dtype=float)
    roads = per_road_stats(h, min_days, inc_on_road)
    worst = roads.iloc[0]
    by_hour = hourly_delay(h, min_days)

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Chậm thêm trung bình mỗi lượt đi", f"{fmt_min(cur['delay'])} phút",
              f"{fmt_min(cur_c['delay'] - prev_c['delay'], True)} phút so với kỳ trước" if prev_c else None,
              delta_color="inverse",
              help="Trung bình mỗi lần đi hết đoạn đo của một tuyến, mất thêm bao nhiêu phút so với lúc đường vắng")
    if len(by_hour):
        m2.metric("Giờ tệ nhất (mọi tuyến)", hour_range(by_hour.idxmax()),
                  f"chậm thêm {fmt_min(by_hour.max())} phút/tuyến", delta_color="off", delta_arrow="off",
                  help="Khung giờ trong ngày có số phút chậm thêm trung bình cao nhất"
                       + ("" if kind == "Ngày" else ", chỉ xét khung giờ có dữ liệu ở ít nhất 2 ngày"))
    else:
        m2.metric("Giờ tệ nhất (mọi tuyến)", "—", help="Chưa có khung giờ nào đủ dữ liệu ở ít nhất 2 ngày")
    m3.metric(f"Tuyến tệ nhất: {worst['road_name']}", f"+{fmt_min(worst['delay'])} phút",
              f"đi TB {fmt_min(worst['travel'])} phút / {vn_num(worst['km'])} km", delta_color="off", delta_arrow="off",
              help="Tuyến có số phút chậm thêm trung bình cao nhất trong kỳ")
    if len(inc_on_road):
        m4.metric("Sự cố cùng lúc trên các tuyến (TB)", vn_num(inc_on_road.sum()),
                  f"{vn_num(serious_on_road.sum())} nghiêm trọng", delta_color="off", delta_arrow="off",
                  help=f"Trung bình mỗi lần đo (10 phút) có bao nhiêu sự cố TomTom nằm trên đoạn đo của các tuyến "
                       f"(mọi loại ngày). Toàn Hà Nội: trung bình {vn_num(city_avg, 0)} sự cố cùng lúc. Không đếm "
                       f"số mã sự cố vì TomTom đổi mã liên tục (một vụ ùn tắc có thể mang nhiều mã). Dữ liệu sự cố "
                       f"trước 29/11/2026 không có mã nên không tính.")
    else:
        m4.metric("Sự cố cùng lúc trên các tuyến (TB)", "—",
                  help="Kỳ này không có dữ liệu sự cố (dữ liệu trước 29/11/2026 không có mã nên không tính)")

    # ---- Diễn biến (biểu đồ đường)
    st.markdown("##### Diễn biến theo thời gian")
    c1, c2 = st.columns([1, 3])
    metric = c1.radio("Chỉ số", LINE_METRICS, key="history_metric")
    # Không đặt key: đổi kỳ thì danh sách tuyến và lựa chọn mặc định được tính lại theo kỳ mới
    # Mặc định chọn tất cả, xếp theo mức chậm thêm (tuyến tệ nhất đứng đầu, màu nổi bật nhất)
    all_roads = roads["road_name"].tolist()
    picked = c2.multiselect("Tuyến đường", all_roads, default=all_roads,
                            help="Mặc định chọn tất cả các tuyến, xếp từ tuyến chậm thêm nhiều nhất. Bấm × để bỏ "
                                 "bớt tuyến; rê chuột lên biểu đồ để xem từng đường")
    series, step = line_series(h, kind, start, end, day_type, lengths)
    unit = {"% tốc độ bình thường": "%", "Tốc độ (km/h)": " km/h"}.get(metric, " phút")
    fig = go.Figure()
    for road in picked:
        d = series[series["road_name"] == road]
        fig.add_trace(go.Scatter(
            x=d["t"], y=d[metric], name=road, mode="lines+markers", marker=dict(size=3), connectgaps=False,
            line=dict(color=ROAD_COLORS.get(road)),
            hovertemplate=f"<b>{road}</b><br>%{{x|%H:%M %d/%m}}: %{{y:.1f}}{unit}<extra></extra>"))
    # Trung bình các tuyến tại mỗi thời điểm (bỏ các điểm trống chèn để ngắt đường)
    avg = series[series["n"] > 0].groupby("t")[metric].mean().reset_index().assign(road_name="_")
    avg = break_gaps(avg, step)
    fig.add_trace(go.Scatter(
        x=avg["t"], y=avg[metric], name="Trung bình các tuyến", mode="lines", connectgaps=False,
        line=dict(color="#555", width=3, dash="dot"),
        hovertemplate=f"<b>Trung bình các tuyến</b><br>%{{x|%H:%M %d/%m}}: %{{y:.1f}}{unit}<extra></extra>"))
    if metric == "% tốc độ bình thường":
        fig.add_hline(y=50, line_dash="dot", line_color="#bbb", annotation_text="50% ùn tắc",
                      annotation_position="bottom left")
    resolution = {"Ngày": "mỗi lần đo (10 phút)", "Tuần": "mỗi lần đo (10 phút)",
                  "Tháng": "trung bình theo giờ", "Năm": "trung bình theo ngày"}[kind]
    fig.update_layout(
        height=460, margin=dict(t=30, b=0, l=0, r=0), separators=",.",
        title=dict(text=f"Mỗi điểm = {resolution}; đường bị ngắt ở khoảng không có dữ liệu", font=dict(size=13)),
        xaxis=dict(tickformat="%H:%M\n%d/%m", title=""),
        yaxis=dict(range=[0, 100] if unit == "%" else None, rangemode="tozero",
                   ticksuffix="%" if unit == "%" else "", title=metric),
        legend=dict(orientation="h", yanchor="top", y=-0.15, title_text=""))
    st.plotly_chart(fig, width="stretch")

    # ---- Bản đồ nhiệt: hàng = tuyến, cột = giờ / ngày / tuần / tháng / thứ trong tuần
    st.markdown("##### Bản đồ nhiệt: số phút chậm thêm của từng tuyến")
    c1, c2 = st.columns([3, 2])
    options = heat_column_options(start, end)
    if len(options) == 1:
        column = options[0]
        c1.markdown(f"Chia cột theo: **{column.lower()}** (0h – 23h)")
        c1.caption("Muốn chia theo ngày/tuần/tháng, hãy chọn kỳ dài hơn ở đầu trang.")
    else:
        # Key theo bộ lựa chọn: đổi kỳ làm đổi danh sách thì không giữ lựa chọn không còn hợp lệ
        column = c1.segmented_control(
            "Chia cột theo", options, default=options[0], key="heat_col_" + "|".join(options),
            help=f"Bản đồ nhiệt luôn dùng đúng {label}{suffix}. Chỉ hiện các kiểu chia cột cho ra từ 2 cột trở "
                 f"lên với kỳ này; muốn kiểu khác (vd. theo tuần, theo tháng) hãy chọn kỳ dài hơn ở đầu trang."
        ) or options[0]
    # Cột giờ thì mỗi cột đã là một giờ, không cần chọn khung giờ (ẩn hẳn thay vì để mờ).
    # Mặc định cao điểm chiều: so các ngày/tuần trên cùng khung giờ người đi đường quan tâm nhất
    window = "Cả ngày"
    if column != "Giờ":
        window = c2.selectbox(
            "Khung giờ so sánh", list(TIME_WINDOWS), index=2, key="heat_window",
            help="Chỉ tính các lần đo trong khung giờ này để so sánh công bằng (ngày chỉ đo buổi tối sẽ trông "
                 "'thông thoáng' hơn ngày đo cả giờ tan tầm)")
    order = list(roads["road_name"]) + sorted(set(h["road_name"]) - set(roads["road_name"]))
    if column != "Giờ" and not h["hour"].isin(TIME_WINDOWS[window]).any():
        st.info(f"Chưa có lần đo nào trong khung {window.lower()} "
                f"(dữ liệu kỳ này chỉ có trong khung {hours_text(h['hour'])}). Hãy chọn khung giờ khác.")
    fig, n_low = heatmap_figure(h, column, window, order, start, end)
    st.plotly_chart(fig, width="stretch")
    notes = ["Xám nhạt = không có dữ liệu."]
    if column != "Giờ":
        notes.append(f"Xám đậm = có dưới {MIN_CELL_HOURS} giờ đo trong khung giờ đã chọn, chưa đủ để so sánh"
                     + (f" ({n_low} ô)." if n_low else "."))
        notes.append(f"Đang so sánh trong khung: {window.lower()}. Rê chuột vào ô để xem số giờ đo.")
    st.caption(" ".join(notes))

    # ---- Bảng từng tuyến
    table = roads.assign(
        km_text=roads["km"].map(lambda x: vn_num(x)),
        travel_text=[f"{fmt_min(t)} (vắng {fmt_min(n)})" for t, n in zip(roads["travel"], roads["normal"])],
        delay_text=[f"{fmt_min(d, True)} (tệ nhất {fmt_min(m, True)})"
                    for d, m in zip(roads["delay"], roads["delay_max"])],
        jam_text=[f"{j}/{t} giờ" for j, t in zip(roads["jam_hours"], roads["hours"])],
        inc_text=roads["incidents"].map(lambda x: vn_num(x) if len(inc_on_road) else "—"),
    )
    st.dataframe(
        table[["road_name", "km_text", "travel_text", "delay_text", "avoid", "best", "jam_text", "inc_text"]],
        hide_index=True, width="stretch", height=35 * (len(table) + 1) + 3,  # đủ mọi tuyến, không cuộn trong bảng
        column_config={
            "road_name": "Tuyến đường",
            "km_text": st.column_config.TextColumn("Dài (km)", help="Độ dài đoạn đường mà API đo"),
            "travel_text": st.column_config.TextColumn(
                "Đi mất TB (phút)", help="Thời gian đi hết đoạn đo, trong ngoặc là lúc đường vắng"),
            "delay_text": st.column_config.TextColumn(
                "Chậm thêm TB (phút)", help="Số phút mất thêm so với lúc đường vắng, trong ngoặc là lần đo tệ nhất"),
            "avoid": st.column_config.TextColumn(
                "Giờ nên tránh", help="Khung giờ chậm thêm nhiều nhất"
                                      + ("" if kind == "Ngày" else ", chỉ xét khung giờ có dữ liệu ở ít nhất 2 ngày")),
            "best": st.column_config.TextColumn(
                "Giờ nên đi", help=f"Khung giờ chậm thêm ít nhất trong {TRAVEL_HOURS.start}h–{TRAVEL_HOURS.stop}h "
                                   "(không tính đêm khuya), trong các giờ có dữ liệu"),
            "jam_text": st.column_config.TextColumn(
                "Giờ ùn tắc", help="Số giờ có tốc độ trung bình dưới 50% bình thường / số giờ có dữ liệu"),
            "inc_text": st.column_config.TextColumn(
                "Sự cố cùng lúc (TB)", help="Trung bình mỗi lần đo có bao nhiêu sự cố trên đoạn đo của tuyến"),
        },
    )
    st.caption(LENGTH_NOTE + f" Giờ nên đi/nên tránh chỉ xét các khung giờ có dữ liệu ({hours_text(h['hour'])}); "
               f"giờ nên đi chỉ xét {TRAVEL_HOURS.start}h–{TRAVEL_HOURS.stop}h. "
               f"Tổng {vn_num(cur['n'], 0)} lần đo trên {h['road_name'].nunique()} tuyến.")
    if start < HERE_FIXED_AT:
        st.caption("Lưu ý: số liệu các tuyến nguồn HERE trước 19:17 ngày 30/11/2026 đo trên đoạn đường chưa đúng "
                   "(xem README), nên so sánh các tuyến này qua các kỳ cần thận trọng.")


# ======================= Tab Tổng quan: tình hình hiện tại =======================

@st.cache_data(ttl=300)
def load_same_time_yesterday(ts):
    """Tốc độ trung bình từng tuyến trong ±30 phút quanh cùng giờ hôm qua."""
    ref = pd.Timestamp(ts) - timedelta(days=1)
    df = query("""
        SELECT road_name, AVG(current_speed) AS current_speed, AVG(free_flow_speed) AS free_flow_speed
        FROM fact_flow WHERE free_flow_speed > 0 AND record_time BETWEEN %s AND %s
        GROUP BY road_name
    """, (ref - timedelta(minutes=30), ref + timedelta(minutes=30)))
    return df, ref


def with_minutes(df, lengths):
    km = df["road_name"].map(lengths)
    travel = minutes(km, df["current_speed"])
    normal = minutes(km, df["free_flow_speed"])
    return df.assign(km=km, travel=travel, normal=normal, delay=(travel - normal).clip(lower=0))


def tab_overview(df):
    lengths = road_lengths()
    inc = load_incident_points()
    paths = road_paths()
    per_road = incidents_per_road(paths, inc)
    serious_road = incidents_per_road(paths, inc[inc["magnitude_of_delay"] == 3]) if not inc.empty else per_road
    df = with_minutes(df, lengths).assign(
        incidents=lambda d: d["road_name"].map(per_road).fillna(0).astype(int),
        pct=lambda d: (d["ratio"] * 100).round(0)).sort_values("delay", ascending=False)
    timed = df[df["km"].notna()]

    st.caption(f"Phạm vi: {len(df)} tuyến đường chính được theo dõi. Số phút = thời gian đi hết đoạn đường mà API đo "
               "(độ dài ở cột Dài), so với lúc đường vắng.")
    yesterday, ref = load_same_time_yesterday(df["record_time"].max().floor("10min"))
    if not yesterday.empty:
        y = with_minutes(yesterday, lengths)
        both = timed.merge(y[["road_name", "delay"]], on="road_name", suffixes=("", "_y"))
        if len(both):
            diff = both["delay"].mean() - both["delay_y"].mean()
            trend = "nhiều hơn" if diff > 0.05 else "ít hơn" if diff < -0.05 else "tương đương"
            st.caption(f"So với cùng giờ hôm qua ({vn_time(ref)}, {len(both)} tuyến có dữ liệu): mỗi tuyến đang chậm thêm "
                       f"trung bình {fmt_min(both['delay'].mean())} phút, {trend} hôm qua "
                       f"({fmt_min(both['delay_y'].mean())} phút). Xem thống kê theo kỳ ở tab Lịch sử.")

    worst = timed.iloc[0] if len(timed) else None
    slow = int((timed["delay"] >= SLOW_MIN).sum())
    c1, c2, c3, c4 = st.columns(4)
    if worst is not None:
        c1.metric(f"Chậm nhất: {worst['road_name']}", f"+{fmt_min(worst['delay'])} phút",
                  f"đi {fmt_min(worst['travel'])} phút / {vn_num(worst['km'])} km "
                  f"(lúc vắng {fmt_min(worst['normal'])})", delta_color="off", delta_arrow="off",
                  help="Tuyến đang mất thêm nhiều phút nhất so với lúc đường vắng")
    c2.metric(f"Tuyến đang chậm thêm ≥ {SLOW_MIN} phút", f"{slow}/{len(timed)}",
              help=f"Số tuyến mà đi hết đoạn đo đang mất thêm từ {SLOW_MIN} phút trở lên so với lúc đường vắng")
    c3.metric("Chậm thêm trung bình mỗi tuyến", f"{fmt_min(timed['delay'].mean())} phút",
              help="Trung bình số phút chậm thêm của các tuyến lúc này")
    on_road = df[df["incidents"] > 0]
    c4.metric("Sự cố trên các tuyến theo dõi", int(df["incidents"].sum()),
              help=(("Đang có sự cố trên: " + ", ".join(f"{r} ({n})" for r, n in
                                                         zip(on_road["road_name"], on_road["incidents"])) + ". ")
                    if len(on_road) else "")
                   + f"Trong đó {int(serious_road.sum())} sự cố nghiêm trọng. Toàn Hà Nội đang có {len(inc)} sự cố "
                     "(xem tab Sự cố).")

    # Biểu đồ: số phút chậm thêm của từng tuyến (nhiều nhất ở trên), màu theo mức như bản đồ
    chart = timed.sort_values("delay")
    labels = [f"+{fmt_min(d)} phút · đi {fmt_min(t)} (lúc vắng {fmt_min(n)}) · {vn_num(k)} km"
              for d, t, n, k in zip(chart["delay"], chart["travel"], chart["normal"], chart["km"])]
    fig = go.Figure(go.Bar(
        x=chart["delay"], y=chart["road_name"], orientation="h",
        marker_color=[rgb_hex(ratio_to_rgb(r)) for r in chart["ratio"]],
        text=labels, textposition="outside", cliponaxis=False,
        customdata=chart[["status", "pct", "current_speed", "free_flow_speed"]],
        hovertemplate="<b>%{y}</b><br>Chậm thêm %{x:.1f} phút<br>%{customdata[0]} · %{customdata[1]:.0f}% "
                      "tốc độ bình thường (%{customdata[2]}/%{customdata[3]} km/h)<extra></extra>",
    ))
    fig.add_vline(x=SLOW_MIN, line_dash="dot", line_color="#999", annotation_text=f"{SLOW_MIN} phút",
                  annotation_position="top")
    fig.update_layout(
        height=36 + 26 * len(chart), margin=dict(t=30, b=10, l=0, r=330), bargap=0.3, separators=",.",
        xaxis=dict(title="Chậm thêm so với lúc đường vắng (phút)", rangemode="tozero"), yaxis=dict(title=""))
    st.plotly_chart(fig, width="stretch")

    st.dataframe(
        df.assign(
            km_text=df["km"].map(lambda x: vn_num(x) if x == x else "—"),
            travel_text=df["travel"].map(fmt_min), normal_text=df["normal"].map(fmt_min),
            delay_text=df["delay"].map(lambda x: fmt_min(x, True)),
            updated=df["record_time"].map(vn_time),
            source=df["api_source"].map({"here": "HERE"}).fillna("TomTom"))[
            ["road_name", "travel_text", "normal_text", "delay_text", "km_text", "pct", "status",
             "current_speed", "free_flow_speed", "incidents", "source", "updated"]],
        hide_index=True, width="stretch",
        column_config={
            "road_name": "Tuyến đường",
            "status": st.column_config.TextColumn(
                "Mức (theo % tốc độ)",
                help="Xếp mức theo % tốc độ bình thường. Tuyến dài có thể chậm thêm nhiều phút dù vẫn 'thông thoáng'"),
            "travel_text": st.column_config.TextColumn("Đi mất (phút)"),
            "normal_text": st.column_config.TextColumn("Lúc vắng (phút)", help="Thời gian đi khi đường vắng"),
            "delay_text": st.column_config.TextColumn("Chậm thêm (phút)"),
            "km_text": st.column_config.TextColumn("Dài (km)", help="Độ dài đoạn đường mà API đo"),
            "current_speed": st.column_config.NumberColumn("Tốc độ hiện tại (km/h)", format="%d"),
            "free_flow_speed": st.column_config.NumberColumn("Tốc độ lúc vắng (km/h)", format="%d"),
            "pct": st.column_config.NumberColumn("% tốc độ bình thường", format="%d%%"),
            "incidents": st.column_config.NumberColumn(
                "Sự cố trên tuyến", format="%d",
                help=f"Số sự cố TomTom nằm cách đoạn đường đo không quá {INCIDENT_NEAR_M} m"),
            "source": "Nguồn",
            "updated": "Cập nhật",
        },
    )
    st.caption(LENGTH_NOTE)


# Streamlit hiển thị giá trị trong tooltip dưới dạng chữ thuần (HTML bị escape), nên
# định dạng nằm trong khuôn TOOLTIP còn mỗi lớp chỉ cung cấp các trường chữ chung tên.
TIP_FIELDS = ["tip_title", "tip_1", "tip_2", "tip_3"]
TOOLTIP = {
    "html": "<b style='font-size:14px'>{tip_title}</b><br/>{tip_1}<br/>{tip_2}"
            "<br/><span style='opacity:.65'>{tip_3}</span>",
    "style": {"backgroundColor": "white", "color": "#222", "fontSize": "13px", "lineHeight": "1.5",
              "padding": "8px 12px", "borderRadius": "6px", "maxWidth": "340px",
              "boxShadow": "0 2px 10px rgba(0,0,0,.25)"},
}

# Mức độ ảnh hưởng của sự cố theo TomTom (magnitudeOfDelay), theo thứ tự hiển thị:
# các sự cố đang gây kẹt xe (3 > 2 > 1) trước, rồi tới 4 = đóng đường / công trình
# kéo dài (TomTom không ước tính thời gian trễ, thường kéo dài nhiều ngày), cuối cùng 0.
MAGNITUDE = {3: "Nghiêm trọng", 2: "Vừa", 1: "Nhẹ", 4: "Đóng đường / kéo dài", 0: "Chưa rõ"}
SEVERITY_RANK = {m: i for i, m in enumerate(MAGNITUDE)}


def road_tooltip(row):
    source = {"here": "HERE", "tomtom": "TomTom"}.get(row["api_source"], "TomTom")
    return pd.Series({
        "tip_title": row["road_name"],
        "tip_1": f"{row['status']} · đạt {row['ratio']:.0%} tốc độ bình thường",
        "tip_2": f"Tốc độ hiện tại {row['current_speed']} km/h (bình thường {row['free_flow_speed']} km/h)",
        "tip_3": f"Nguồn {source} · cập nhật {vn_time(row['record_time'])}",
    })


def incident_tooltip(row):
    delay = f"Làm chậm thêm khoảng {max(1, round(row['delay'] / 60))} phút" if row["delay"] else "Chưa ước tính thời gian trễ"
    return pd.Series({
        "tip_title": f"Sự cố · {MAGNITUDE.get(row['magnitude_of_delay'], 'Chưa rõ')}",
        "tip_1": f"{row['from_road'] or '?'} → {row['to_road'] or '?'}",
        "tip_2": delay,
        "tip_3": f"Đoạn ảnh hưởng dài {int(row['length'] or 0):,} m".replace(",", "."),
    })


def map_legend():
    stops = ", ".join(f"rgb({r},{g},{b}) {(ratio - 0.25) / 0.75:.0%}" for ratio, (r, g, b) in _GRADIENT)
    swatch = "display:inline-block;width:12px;height:12px;border-radius:50%;vertical-align:middle;margin-right:4px"
    st.markdown(f"""
<div style="display:flex;flex-wrap:wrap;gap:24px;align-items:center;font-size:0.85rem">
  <div>
    <div style="width:260px;height:10px;border-radius:5px;background:linear-gradient(to right, {stops})"></div>
    <div style="display:flex;justify-content:space-between;width:260px;opacity:.75">
      <span>≤25%</span><span>50%</span><span>75%</span><span>100%</span>
    </div>
    <div style="opacity:.75">Tốc độ hiện tại so với khi đường vắng</div>
  </div>
  <div><span style="{swatch};background:rgb({','.join(map(str, INCIDENT_RGB))})"></span>Sự cố (to = trễ nhiều)</div>
</div>""", unsafe_allow_html=True)


def tab_map(df):
    df = df.copy()
    df["color"] = df["ratio"].map(ratio_to_rgb)
    df[TIP_FIELDS] = df.apply(road_tooltip, axis=1)

    # Mỗi tuyến có thể gồm nhiều đoạn (HERE trả về nhiều link) -> mỗi đoạn một dòng
    geo = road_paths()
    paths = df.merge(geo, on="road_name")
    no_shape = df[~df["road_name"].isin(geo["road_name"])]
    known = no_shape["road_name"].isin(ALL_ROADS)
    unknown = no_shape[~known]
    no_shape = no_shape[known].copy()
    no_shape["lat"] = no_shape["road_name"].map(lambda r: ALL_ROADS[r][0])
    no_shape["lon"] = no_shape["road_name"].map(lambda r: ALL_ROADS[r][1])

    show_incidents = st.toggle("Hiện sự cố giao thông", value=True)

    # Viền tối dưới đường màu giúp tuyến đường nổi trên nền bản đồ
    # Chỉ gửi các cột cần vẽ sang trình duyệt (pydeck hiểu chuỗi là biểu thức, nên
    # độ rộng đặt bằng mét + width_min_pixels thay cho width_units="pixels").
    paths = paths[["path", "color"] + TIP_FIELDS]
    no_shape = no_shape[["lat", "lon", "color"] + TIP_FIELDS]
    layers = [
        pdk.Layer("PathLayer", paths, get_path="path", get_color=[40, 40, 40, 160],
                  get_width=40, width_min_pixels=9, cap_rounded=True, joint_rounded=True),
        pdk.Layer("PathLayer", paths, get_path="path", get_color="color", get_width=25,
                  width_min_pixels=6, cap_rounded=True, joint_rounded=True, pickable=True,
                  auto_highlight=True, highlight_color=[255, 255, 255, 90]),
        # Tuyến chưa có hình dạng đoạn đường: vẽ tạm bằng chấm tại điểm đo
        pdk.Layer("ScatterplotLayer", no_shape, get_position=["lon", "lat"], get_fill_color="color",
                  get_line_color=[40, 40, 40], stroked=True, line_width_min_pixels=1,
                  get_radius=250, radius_min_pixels=6, pickable=True),
    ]
    if show_incidents:
        inc = load_incident_points()
        if not inc.empty:
            inc[TIP_FIELDS] = inc.apply(incident_tooltip, axis=1)
            inc["radius"] = (inc["delay"].fillna(0).clip(lower=0) ** 0.5 * 12).clip(60, 600)
            inc = inc[["lat", "lon", "radius"] + TIP_FIELDS]
            # Vẽ dưới cùng để chấm sự cố không che mất màu tuyến đường
            layers.insert(0, pdk.Layer(
                "ScatterplotLayer", inc, get_position=["lon", "lat"], get_radius="radius",
                radius_min_pixels=3, radius_max_pixels=14, get_fill_color=INCIDENT_RGB + [110],
                get_line_color=[255, 255, 255], stroked=True, line_width_min_pixels=1, pickable=True))

    deck = pdk.Deck(
        layers=layers,
        initial_view_state=pdk.ViewState(latitude=HANOI_CENTER[0], longitude=HANOI_CENTER[1], zoom=11.5),
        map_style="light",
        tooltip=TOOLTIP,
    )
    st.pydeck_chart(deck, width="stretch", height=560)
    map_legend()
    if not unknown.empty:
        st.caption("Chưa có tọa độ trong roads.py: " + ", ".join(unknown["road_name"]))


def fold(text):
    """Chữ thường, bỏ dấu: để tìm "giai phong" vẫn ra "Giải Phóng"."""
    text = unicodedata.normalize("NFD", str(text or "").lower().replace("đ", "d"))
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def tab_incidents(inc):
    if inc.empty:
        st.success("Hiện không ghi nhận sự cố giao thông nào.")
        return

    inc = inc.copy()
    inc["magnitude_of_delay"] = inc["magnitude_of_delay"].fillna(0).astype(int)
    inc["delay"] = inc["delay"].fillna(0)
    inc["level"] = inc["magnitude_of_delay"].map(MAGNITUDE).fillna("Chưa rõ")
    inc["rank"] = inc["magnitude_of_delay"].map(SEVERITY_RANK).fillna(len(MAGNITUDE))
    # 0 giây nghĩa là TomTom chưa ước tính -> hiện "—" thay vì "0 phút"/"None"
    inc["delay_text"] = inc["delay"].map(lambda d: f"{d / 60:.1f}".replace(".", ",") if d > 0 else "—")

    st.caption("Phạm vi: toàn khu vực Hà Nội theo TomTom (kinh độ 105,50–106,20, vĩ độ 20,80–21,30), "
               "không chỉ các tuyến đang theo dõi ở tab Tổng quan.")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Tổng sự cố", len(inc))
    c2.metric("Đóng đường / kéo dài", int((inc["magnitude_of_delay"] == 4).sum()))
    c3.metric("Nghiêm trọng", int((inc["magnitude_of_delay"] == 3).sum()))
    c4.metric("Tổng thời gian trễ", f"{vn_num(inc['delay'].sum() / 60, 0)} phút",
              help="Cộng dồn thời gian trễ TomTom ước tính cho từng sự cố (không gồm đóng đường).")

    counts = inc["level"].value_counts()
    levels = [name for name in MAGNITUDE.values() if name in counts]
    chosen = st.pills("Mức độ", levels, selection_mode="multi", default=levels, key="incident_levels",
                      format_func=lambda name: f"{name} ({counts[name]})")
    keyword = st.text_input("Tìm theo tên đường", key="incident_search",
                            placeholder="vd: Giải Phóng, la thanh…")

    view = inc[inc["level"].isin(chosen or [])]
    if keyword.strip():
        needle = fold(keyword.strip())
        view = view[(view["from_road"].map(fold) + " " + view["to_road"].map(fold)).str.contains(needle, regex=False)]
    view = view.sort_values(["rank", "delay", "length"], ascending=[True, False, False])

    st.caption(f"Hiển thị {len(view)}/{len(inc)} sự cố · cập nhật lúc {vn_time(inc['record_time'].max())}")
    if view.empty:
        st.info("Không có sự cố nào khớp bộ lọc.")
        return
    st.dataframe(
        view[["level", "from_road", "to_road", "delay_text", "length"]],
        hide_index=True, width="stretch", height=min(38 + 35 * len(view), 560),
        column_config={
            "level": "Mức độ",
            "from_road": "Từ đường",
            "to_road": "Đến đường",
            "delay_text": st.column_config.TextColumn(
                "Trễ (phút)", help="—: TomTom chưa ước tính (thường là đóng đường / công trình)"),
            "length": st.column_config.NumberColumn("Dài (m)", format="%d"),
        },
    )


@st.fragment(run_every=REFRESH)
def dashboard():
    current = load_current()
    if current.empty:
        st.warning("Chưa có dữ liệu trong cơ sở dữ liệu.")
        return
    current = prepare(current)
    st.caption(f"Cập nhật lúc {vn_time(current['record_time'].max())} · tự làm mới mỗi 60 giây")

    t1, t2, t3, t4 = st.tabs(["Tổng quan", "Lịch sử", "Bản đồ", "Sự cố"])
    with t1:
        tab_overview(current)
    with t2:
        tab_history()
    with t3:
        tab_map(current)
    with t4:
        tab_incidents(load_incidents())


st.title("Giám sát giao thông Hà Nội")
dashboard()