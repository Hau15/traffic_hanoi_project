"""Kết nối MySQL và tạo/bổ sung schema (chạy lại nhiều lần vẫn an toàn)."""
from contextlib import contextmanager

import mysql.connector

from config import DB_CONFIG


@contextmanager
def connect():
    """with connect() as (conn, cur): ... -> tự commit khi xong, rollback khi lỗi, luôn đóng kết nối."""
    conn = mysql.connector.connect(**DB_CONFIG)
    cur = conn.cursor()
    try:
        yield conn, cur
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def _exists(cur, sql, params):
    cur.execute(sql, params)
    return cur.fetchone()[0] > 0


def _table_exists(cur, table):
    return _exists(cur, "SELECT COUNT(*) FROM information_schema.TABLES "
                        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s", (table,))


def _add_column_if_missing(cur, table, column, definition):
    if not _exists(cur, "SELECT COUNT(*) FROM information_schema.COLUMNS "
                        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s AND COLUMN_NAME = %s", (table, column)):
        cur.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def _add_index_if_missing(cur, table, index, columns):
    if not _exists(cur, "SELECT COUNT(*) FROM information_schema.STATISTICS "
                        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s AND INDEX_NAME = %s", (table, index)):
        cur.execute(f"ALTER TABLE {table} ADD INDEX {index} ({columns})")


def ensure_schema(cur):
    """Bổ sung những gì các phiên bản sau thêm vào (máy mới thì db/init.sql đã tạo đủ).

    Lưu ý: lệnh DDL trong MySQL tự commit, nên gọi hàm này TRƯỚC khi bắt đầu transaction.
    """
    cur.execute("""
        CREATE TABLE IF NOT EXISTS traffic_incidents (
            id INT AUTO_INCREMENT PRIMARY KEY,
            incident_id VARCHAR(100),
            magnitude_of_delay INT,
            from_road VARCHAR(255),
            to_road VARCHAR(255),
            length INT,
            delay INT,
            record_time DATETIME,
            lat DOUBLE NULL,
            lon DOUBLE NULL
        )
    """)
    # Hình dạng đoạn đường mà API dùng để đo tốc độ: danh sách các đường,
    # mỗi đường là danh sách [kinh độ, vĩ độ]. Mỗi tuyến chỉ giữ bản mới nhất.
    cur.execute("""
        CREATE TABLE IF NOT EXISTS road_geometry (
            road_name VARCHAR(255) PRIMARY KEY,
            api_source VARCHAR(50),
            paths JSON NOT NULL,
            updated_at DATETIME NOT NULL
        )
    """)
    # Mốc của transform tăng dần (xem pipeline/transform.py)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS etl_state (
            name VARCHAR(100) PRIMARY KEY,
            last_id BIGINT NOT NULL,
            updated_at DATETIME NOT NULL
        )
    """)
    # Giao thông toàn thành phố theo ô lục giác H3 (xem pipeline/sources/tomtom_tiles.py), mỗi lần chạy
    # một dòng cho mỗi ô có đường. Chiều dài tính bằng mét; khóa chính bắt đầu bằng record_time để lọc
    # theo khoảng thời gian nhanh.
    cur.execute("""
        CREATE TABLE IF NOT EXISTS fact_cell_flow (
            record_time DATETIME NOT NULL,
            source VARCHAR(16) NOT NULL,
            h3_cell BIGINT UNSIGNED NOT NULL,
            road_m SMALLINT UNSIGNED NOT NULL,
            closed_m SMALLINT UNSIGNED NOT NULL,
            jam_m SMALLINT UNSIGNED NOT NULL,
            speed_ratio FLOAT NULL,
            PRIMARY KEY (record_time, source, h3_cell)
        )
    """)
    # Thời tiết Hà Nội theo giờ từ Open-Meteo (pipeline/weather.py): giờ đã qua + dự báo, ghi đè theo giờ
    cur.execute("""
        CREATE TABLE IF NOT EXISTS weather_hourly (
            hour_start DATETIME PRIMARY KEY,
            temperature_c FLOAT NULL,
            precipitation_mm FLOAT NULL,
            weather_code SMALLINT NULL,
            cloud_cover_pct TINYINT UNSIGNED NULL,
            humidity_pct TINYINT UNSIGNED NULL,
            wind_kmh FLOAT NULL,
            updated_at DATETIME NOT NULL
        )
    """)
    # Mưa theo ô của mô hình thời tiết (~8 × 9 km) quanh nội thành, cho lớp "Mưa dự báo" của tab Bản đồ
    cur.execute("""
        CREATE TABLE IF NOT EXISTS weather_area_hourly (
            hour_start DATETIME NOT NULL,
            lat DECIMAL(8, 5) NOT NULL,
            lon DECIMAL(8, 5) NOT NULL,
            precipitation_mm FLOAT NOT NULL,
            updated_at DATETIME NOT NULL,
            PRIMARY KEY (hour_start, lat, lon)
        )
    """)
    # Thống kê theo ngày/tuần/tháng/năm trên dashboard lọc fact_flow theo khoảng thời gian
    if _table_exists(cur, "fact_flow"):
        _add_index_if_missing(cur, "fact_flow", "idx_flow_time", "record_time")
    # Vị trí (điểm giữa) của sự cố
    for table in ("traffic_incidents", "fact_traffic"):
        if _table_exists(cur, table):
            _add_column_if_missing(cur, table, "lat", "DOUBLE NULL")
            _add_column_if_missing(cur, table, "lon", "DOUBLE NULL")
