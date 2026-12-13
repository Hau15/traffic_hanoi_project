"""Mọi câu SQL ghi/đọc của pipeline. Nhận cursor từ pipeline.db.connect()."""
import json


def save_flow(cur, reading, record_time):
    cur.execute("""
        INSERT INTO fact_flow
            (road_name, record_time, current_speed, free_flow_speed, travel_time, confidence, api_source)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
    """, (reading.road_name, record_time, reading.speed_kmh, reading.free_flow_kmh, reading.travel_time_s,
          reading.confidence, reading.source))
    save_road_geometry(cur, reading.road_name, reading.source, reading.paths, record_time)


def save_road_geometry(cur, road_name, api_source, paths, updated_at):
    """paths: list các đường, mỗi đường là list [lon, lat]. Bỏ qua nếu rỗng (giữ hình dạng cũ)."""
    paths = [p for p in paths if len(p) >= 2]
    if not paths:
        return
    cur.execute("""
        INSERT INTO road_geometry (road_name, api_source, paths, updated_at)
        VALUES (%s, %s, %s, %s)
        ON DUPLICATE KEY UPDATE api_source = VALUES(api_source),
                                paths = VALUES(paths), updated_at = VALUES(updated_at)
    """, (road_name, api_source, json.dumps(paths, separators=(",", ":")), updated_at))


def save_incidents(cur, incidents, record_time):
    """Cả lô dùng chung một record_time, để dashboard lấy đủ sự cố của lần chạy mới nhất."""
    if not incidents:
        return
    cur.executemany("""
        INSERT INTO traffic_incidents
            (incident_id, magnitude_of_delay, from_road, to_road, length, delay, record_time, lat, lon)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
    """, [(i.incident_id, i.magnitude, i.from_road, i.to_road, i.length_m, i.delay_s, record_time, i.lat, i.lon)
          for i in incidents])


MAX_SMALLINT = 65_535


def save_cell_flow(cur, cells, source, record_time):
    """Mỗi ô H3 một dòng; bỏ ô chỉ có mẩu đường dưới 1 m (rìa ô)."""
    def m(value):
        return min(round(value), MAX_SMALLINT)
    rows = [(record_time, source, c.cell, m(c.road_m), m(c.closed_m), m(c.jam_m),
             None if c.speed_ratio is None else round(c.speed_ratio, 3))
            for c in cells if c.road_m >= 1]
    if rows:
        cur.executemany("""
            INSERT INTO fact_cell_flow (record_time, source, h3_cell, road_m, closed_m, jam_m, speed_ratio)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, rows)
    return len(rows)


def latest_cell_flow_time(cur, source):
    cur.execute("SELECT MAX(record_time) FROM fact_cell_flow WHERE source = %s", (source,))
    return cur.fetchone()[0]


def latest_flow_times(cur):
    """{tuyến: thời điểm đo gần nhất} trong fact_flow."""
    cur.execute("SELECT road_name, MAX(record_time) FROM fact_flow GROUP BY road_name")
    return dict(cur.fetchall())


def latest_incident_time(cur):
    cur.execute("SELECT MAX(record_time) FROM traffic_incidents")
    return cur.fetchone()[0]
