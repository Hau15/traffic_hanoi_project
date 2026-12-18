"""Job weather: ghi thời tiết theo giờ (đã qua + dự báo 2 ngày) vào bảng weather_hourly, và lượng mưa theo
từng ô của mô hình thời tiết quanh nội thành vào weather_area_hourly (lớp "Mưa dự báo" của tab Bản đồ).

Lần đầu (bảng rỗng) lấy lùi MAX_PAST_DAYS ngày để có thời tiết cho dữ liệu giao thông cũ; các lần sau lấy lùi
từ giờ đã qua cuối cùng có trong bảng (ít nhất RECENT_DAYS ngày), nên máy tắt vài hôm thì lần chạy sau tự lấp.
Ghi đè theo giờ nên chạy mỗi 10 phút vẫn an toàn.
"""
import logging
from datetime import datetime, timedelta

from pipeline import db
from pipeline.sources import weather

log = logging.getLogger(__name__)
RECENT_DAYS = 2


def days_to_fetch(last_past, now):
    """Số ngày cần lấy lùi: last_past = giờ đã qua cuối cùng có trong bảng (None nếu bảng rỗng)."""
    if last_past is None:
        return weather.MAX_PAST_DAYS
    return min(max(RECENT_DAYS, (now - last_past).days + 1), weather.MAX_PAST_DAYS)


def run_weather(now=None):
    now = now or datetime.now()
    with db.connect() as (_, cur):
        db.ensure_schema(cur)
        cur.execute("SELECT MAX(hour_start) FROM weather_hourly WHERE hour_start <= %s", (now,))
        past = days_to_fetch(cur.fetchone()[0], now)
    rows = weather.fetch_hourly(past)
    cols = list(weather.FIELDS)
    sql = (f"INSERT INTO weather_hourly (hour_start, {', '.join(cols)}, updated_at) "
           f"VALUES (%s, {', '.join(['%s'] * len(cols))}, %s) ON DUPLICATE KEY UPDATE "
           + ", ".join(f"{c} = VALUES({c})" for c in cols) + ", updated_at = VALUES(updated_at)")
    stamp = now.replace(microsecond=0)
    with db.connect() as (_, cur):
        cur.executemany(sql, [(t, *(v[c] for c in cols), stamp) for t, v in rows])
    log.info("Thời tiết: ghi %d giờ (%s → %s), lấy lùi %d ngày", len(rows), rows[0][0], rows[-1][0], past)
    run_areas(stamp)
    return len(rows)


def run_areas(stamp):
    """Mưa theo ô: lần đầu dò ô bằng lưới điểm, sau đó chỉ hỏi các ô đã biết (mô hình đổi ô thì tự nhận ô mới)."""
    with db.connect() as (_, cur):
        cur.execute("SELECT DISTINCT lat, lon FROM weather_area_hourly WHERE hour_start >= %s",
                    (stamp - timedelta(days=3),))
        known = [(float(lat), float(lon)) for lat, lon in cur.fetchall()]
    areas = weather.fetch_areas(known or weather.discovery_points())
    with db.connect() as (_, cur):
        cur.executemany(
            "INSERT INTO weather_area_hourly (hour_start, lat, lon, precipitation_mm, updated_at) "
            "VALUES (%s, %s, %s, %s, %s) ON DUPLICATE KEY UPDATE precipitation_mm = VALUES(precipitation_mm), "
            "updated_at = VALUES(updated_at)",
            [(t, lat, lon, mm, stamp) for (lat, lon), hours in areas.items() for t, mm in hours])
    log.info("Mưa theo khu vực: %d ô%s", len(areas), "" if known else " (dò lần đầu)")
