"""Truy cập dữ liệu cho dashboard: MỌI câu SQL nằm ở đây, kết quả được cache theo chu kỳ làm mới.

Các tab chỉ gọi những hàm load_* này, không viết SQL. Muốn đổi schema thì chỉ sửa file này.
"""
from datetime import timedelta

import mysql.connector
import pandas as pd
import streamlit as st

from analytics import geo
from analytics.metrics import MIN_SPEED
from config import DB_CONFIG


def query(sql, params=None):
    conn = mysql.connector.connect(**DB_CONFIG)
    try:
        return pd.read_sql(sql, conn, params=params)
    finally:
        conn.close()


# ---------- Tình hình hiện tại ----------

@st.cache_data(ttl=30)
def load_current():
    """Lần đo mới nhất của từng tuyến."""
    return query("""
        SELECT f.road_name, f.current_speed, f.free_flow_speed, f.travel_time, f.record_time, f.api_source
        FROM fact_flow f
        JOIN (SELECT road_name, MAX(record_time) AS max_time
              FROM fact_flow GROUP BY road_name) latest
          ON f.road_name = latest.road_name AND f.record_time = latest.max_time
    """)


@st.cache_data(ttl=30)
def load_incidents():
    """Các sự cố của lần lấy dữ liệu mới nhất (toàn Hà Nội)."""
    return query("""
        SELECT l.from_road, l.to_road, f.magnitude_of_delay, f.delay, f.length, t.record_time
        FROM fact_traffic f
        JOIN dim_location l ON f.location_id = l.location_id
        JOIN dim_time t ON f.time_id = t.time_id
        WHERE t.record_time = (SELECT MAX(record_time) FROM dim_time)
    """)


@st.cache_data(ttl=30)
def load_incident_points():
    """Như load_incidents nhưng chỉ các sự cố có vị trí, kèm lat/lon (cho bản đồ và ghép với tuyến)."""
    return query("""
        SELECT l.from_road, l.to_road, f.delay, f.magnitude_of_delay, f.length, f.lat, f.lon
        FROM fact_traffic f
        JOIN dim_location l ON f.location_id = l.location_id
        JOIN dim_time t ON f.time_id = t.time_id
        WHERE t.record_time = (SELECT MAX(record_time) FROM dim_time)
          AND f.lat IS NOT NULL
    """)


@st.cache_data(ttl=30)
def load_latest_cells(source="tomtom"):
    """Lần đo mới nhất của lưới toàn nội thành (fact_cell_flow): mỗi ô H3 một dòng, chiều dài tính bằng mét."""
    return query("""
        SELECT h3_cell, road_m, closed_m, jam_m, speed_ratio, record_time
        FROM fact_cell_flow
        WHERE source = %s
          AND record_time = (SELECT MAX(record_time) FROM fact_cell_flow WHERE source = %s)
    """, (source, source))


@st.cache_data(ttl=60)  # cùng chu kỳ làm mới: hình dạng đổi thì bản đồ cập nhật ngay
def load_geometry():
    return query("SELECT road_name, paths FROM road_geometry")


def road_paths():
    """Mỗi đoạn của mỗi tuyến một dòng: road_name, path (list [lon, lat])."""
    return geo.explode_paths(load_geometry())


def road_lengths():
    """Độ dài (km) đoạn đường đo của từng tuyến, từ hình dạng đường mới nhất."""
    return geo.road_lengths(road_paths())


@st.cache_data(ttl=300)
def load_same_time_yesterday(ts):
    """Tốc độ trung bình từng tuyến trong ±30 phút quanh cùng giờ hôm qua; trả về (bảng, mốc giờ hôm qua)."""
    ref = pd.Timestamp(ts) - timedelta(days=1)
    df = query("""
        SELECT road_name, AVG(current_speed) AS current_speed, AVG(free_flow_speed) AS free_flow_speed
        FROM fact_flow WHERE free_flow_speed > 0 AND record_time BETWEEN %s AND %s
        GROUP BY road_name
    """, (ref - timedelta(minutes=30), ref + timedelta(minutes=30)))
    return df, ref


# ---------- Lịch sử ----------

@st.cache_data(ttl=300)
def data_range():
    """(ngày đầu tiên, ngày cuối cùng) có dữ liệu tốc độ."""
    r = query("SELECT MIN(record_time) AS lo, MAX(record_time) AS hi FROM fact_flow").iloc[0]
    return pd.Timestamp(r["lo"]).date(), pd.Timestamp(r["hi"]).date()


@st.cache_data(ttl=300)
def data_days():
    """Tập các ngày có dữ liệu tốc độ."""
    d = query("SELECT DISTINCT DATE(record_time) AS d FROM fact_flow")
    return frozenset(pd.to_datetime(d["d"]).dt.date)


@st.cache_data(ttl=300)
def load_hourly(start, end):
    """fact_flow gộp sẵn theo (tuyến, ngày, giờ) trong MySQL: cả năm cũng chỉ vài chục nghìn dòng.

    *_pk_sum = tổng số phút để đi 1 km (lúc đo / lúc đường vắng / phần chậm thêm); nhân với độ dài
    đoạn đo của tuyến (analytics.metrics.with_km) là ra số phút.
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


@st.cache_data(ttl=60)
def load_raw(start, end):
    """Từng lần đo trong khoảng (dùng cho biểu đồ đường của kỳ ngắn)."""
    return query("""
        SELECT road_name, record_time, current_speed, free_flow_speed
        FROM fact_flow
        WHERE record_time >= %s AND record_time < %s AND free_flow_speed > 0
    """, (start, end))


@st.cache_data(ttl=300)
def load_period_incident_points(start, end):
    """Mỗi sự cố (theo mã TomTom) ghi nhận trong kỳ một dòng: vị trí, mức độ nặng nhất, số lần đo có mặt.

    Dùng với analytics.incidents.concurrent_incidents (không đếm số mã: TomTom đổi mã liên tục).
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
