"""Nạp dữ liệu sự cố thô (traffic_incidents) vào Star Schema (dim_time, dim_location, fact_traffic).

Chạy tăng dần: bảng etl_state lưu id lớn nhất của traffic_incidents đã được xử lý,
mỗi lần chạy chỉ đọc các dòng mới hơn (range scan trên khóa chính) thay vì quét cả bảng.
Các lệnh INSERT và việc cập nhật mốc nằm trong cùng một transaction, nên nếu lỗi giữa
chừng thì không dòng nào được nạp và lần chạy sau sẽ xử lý lại đúng khoảng đó.
"""
import mysql.connector

from config import DB_CONFIG as db_config
from db_schema import ensure_map_schema

STATE_NAME = "traffic_incidents_to_fact"


def ensure_state(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS etl_state (
            name VARCHAR(100) PRIMARY KEY,
            last_id BIGINT NOT NULL,
            updated_at DATETIME NOT NULL
        )
    """)
    # Lần đầu: mọi lô sự cố có record_time <= lô mới nhất đã có trong fact_traffic coi như
    # đã xử lý (mỗi lô có chung một record_time và được transform trọn vẹn).
    cursor.execute("""
        INSERT IGNORE INTO etl_state (name, last_id, updated_at)
        SELECT %s, COALESCE(MAX(ti.id), 0), NOW()
        FROM traffic_incidents ti
        WHERE ti.record_time <= (SELECT MAX(t.record_time)
                                 FROM fact_traffic f JOIN dim_time t ON f.time_id = t.time_id)
    """, (STATE_NAME,))


def transform():
    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor()
    try:
        # Các lệnh DDL (CREATE/ALTER) tự commit trong MySQL: chạy trước khi bắt đầu transaction
        ensure_map_schema(cursor)
        ensure_state(cursor)
        conn.commit()

        conn.start_transaction()
        # Khóa dòng mốc: nếu có hai lần chạy cùng lúc, lần sau phải chờ lần trước xong
        cursor.execute("SELECT last_id FROM etl_state WHERE name = %s FOR UPDATE", (STATE_NAME,))
        last_id = cursor.fetchone()[0]
        cursor.execute("SELECT COALESCE(MAX(id), 0) FROM traffic_incidents")
        upto = cursor.fetchone()[0]
        if upto <= last_id:
            conn.rollback()
            print("Không có sự cố mới cần nạp.")
            return

        rng = (last_id, upto)

        # 1. Nạp dim_time
        cursor.execute("""
            INSERT IGNORE INTO dim_time (record_time, record_date, record_hour, day_of_week)
            SELECT DISTINCT record_time, DATE(record_time), HOUR(record_time), DAYOFWEEK(record_time)
            FROM traffic_incidents
            WHERE id > %s AND id <= %s
        """, rng)

        # 2. Nạp dim_location
        cursor.execute("""
            INSERT IGNORE INTO dim_location (from_road, to_road)
            SELECT DISTINCT from_road, to_road
            FROM traffic_incidents
            WHERE id > %s AND id <= %s
        """, rng)

        # 3. Nạp fact_traffic
        cursor.execute("""
            INSERT INTO fact_traffic (incident_id, time_id, location_id, magnitude_of_delay, length, delay, lat, lon)
            SELECT ti.incident_id, dt.time_id, dl.location_id, ti.magnitude_of_delay, ti.length, ti.delay, ti.lat, ti.lon
            FROM traffic_incidents ti
            JOIN dim_time dt ON ti.record_time = dt.record_time
            JOIN dim_location dl ON ti.from_road = dl.from_road AND ti.to_road = dl.to_road
            WHERE ti.id > %s AND ti.id <= %s
        """, rng)
        loaded = cursor.rowcount

        cursor.execute("UPDATE etl_state SET last_id = %s, updated_at = NOW() WHERE name = %s",
                       (upto, STATE_NAME))
        conn.commit()
        print(f"Đã nạp {loaded} sự cố mới (id {last_id + 1}–{upto}) vào Star Schema.")

    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


if __name__ == "__main__":
    transform()
