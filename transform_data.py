import mysql.connector

from config import DB_CONFIG as db_config
from db_schema import ensure_map_schema


def transform():
    try:
        conn = mysql.connector.connect(**db_config)
        cursor = conn.cursor()
        ensure_map_schema(cursor)

        # 1. Nạp dim_time
        cursor.execute("""
            INSERT IGNORE INTO dim_time (record_time, record_date, record_hour, day_of_week)
            SELECT DISTINCT record_time, DATE(record_time), HOUR(record_time), DAYOFWEEK(record_time)
            FROM traffic_incidents;
        """)

        # 2. Nạp dim_location
        cursor.execute("""
            INSERT IGNORE INTO dim_location (from_road, to_road)
            SELECT DISTINCT from_road, to_road FROM traffic_incidents;
        """)

        # 3. Nạp fact_traffic
        cursor.execute("""
            INSERT INTO fact_traffic (incident_id, time_id, location_id, magnitude_of_delay, length, delay, lat, lon)
            SELECT ti.incident_id, dt.time_id, dl.location_id, ti.magnitude_of_delay, ti.length, ti.delay, ti.lat, ti.lon
            FROM traffic_incidents ti
            JOIN dim_time dt ON ti.record_time = dt.record_time
            JOIN dim_location dl ON ti.from_road = dl.from_road AND ti.to_road = dl.to_road
            WHERE NOT EXISTS (
                SELECT 1 FROM fact_traffic ft 
                WHERE ft.incident_id = ti.incident_id AND ft.time_id = dt.time_id
            );
        """)
        
        conn.commit()
        print("Đã làm sạch và nạp dữ liệu vào Star Schema thành công!")

    except Exception:
        if 'conn' in locals():
            conn.rollback()
        raise
    finally:
        if 'cursor' in locals(): cursor.close()
        if 'conn' in locals(): conn.close()

if __name__ == "__main__":
    transform()