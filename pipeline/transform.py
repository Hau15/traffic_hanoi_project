"""Nạp dữ liệu sự cố thô (traffic_incidents) vào Star Schema (dim_time, dim_location, fact_traffic).

Chạy tăng dần: bảng etl_state lưu id lớn nhất của traffic_incidents đã được xử lý,
mỗi lần chạy chỉ đọc các dòng mới hơn (range scan trên khóa chính) thay vì quét cả bảng.
Các lệnh INSERT và việc cập nhật mốc nằm trong cùng một transaction, nên nếu lỗi giữa
chừng thì không dòng nào được nạp và lần chạy sau sẽ xử lý lại đúng khoảng đó.
"""
import logging

from pipeline import db

log = logging.getLogger(__name__)
STATE_NAME = "traffic_incidents_to_fact"


def init_state(cur):
    """Lần đầu: mọi lô sự cố có record_time <= lô mới nhất đã có trong fact_traffic coi như đã xử lý
    (mỗi lô có chung một record_time và được transform trọn vẹn)."""
    cur.execute("""
        INSERT IGNORE INTO etl_state (name, last_id, updated_at)
        SELECT %s, COALESCE(MAX(ti.id), 0), NOW()
        FROM traffic_incidents ti
        WHERE ti.record_time <= (SELECT MAX(t.record_time)
                                 FROM fact_traffic f JOIN dim_time t ON f.time_id = t.time_id)
    """, (STATE_NAME,))


def run_transform():
    with db.connect() as (conn, cur):
        # Các lệnh DDL (CREATE/ALTER) tự commit trong MySQL: chạy trước khi bắt đầu transaction
        db.ensure_schema(cur)
        init_state(cur)
        conn.commit()

        conn.start_transaction()
        # Khóa dòng mốc: nếu có hai lần chạy cùng lúc, lần sau phải chờ lần trước xong
        cur.execute("SELECT last_id FROM etl_state WHERE name = %s FOR UPDATE", (STATE_NAME,))
        last_id = cur.fetchone()[0]
        cur.execute("SELECT COALESCE(MAX(id), 0) FROM traffic_incidents")
        upto = cur.fetchone()[0]
        if upto <= last_id:
            log.info("Không có sự cố mới cần nạp.")
            return 0
        rng = (last_id, upto)

        cur.execute("""
            INSERT IGNORE INTO dim_time (record_time, record_date, record_hour, day_of_week)
            SELECT DISTINCT record_time, DATE(record_time), HOUR(record_time), DAYOFWEEK(record_time)
            FROM traffic_incidents
            WHERE id > %s AND id <= %s
        """, rng)
        cur.execute("""
            INSERT IGNORE INTO dim_location (from_road, to_road)
            SELECT DISTINCT from_road, to_road
            FROM traffic_incidents
            WHERE id > %s AND id <= %s
        """, rng)
        cur.execute("""
            INSERT INTO fact_traffic (incident_id, time_id, location_id, magnitude_of_delay, length, delay, lat, lon)
            SELECT ti.incident_id, dt.time_id, dl.location_id, ti.magnitude_of_delay, ti.length, ti.delay,
                   ti.lat, ti.lon
            FROM traffic_incidents ti
            JOIN dim_time dt ON ti.record_time = dt.record_time
            JOIN dim_location dl ON ti.from_road = dl.from_road AND ti.to_road = dl.to_road
            WHERE ti.id > %s AND ti.id <= %s
        """, rng)
        loaded = cur.rowcount
        cur.execute("UPDATE etl_state SET last_id = %s, updated_at = NOW() WHERE name = %s", (upto, STATE_NAME))
        # db.connect() commit khi khối with kết thúc bình thường, rollback nếu có lỗi
    log.info("Đã nạp %d sự cố mới (id %d–%d) vào Star Schema.", loaded, last_id + 1, upto)
    return loaded
