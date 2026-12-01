"""Phần schema phục vụ bản đồ, tự tạo/bổ sung khi script chạy (chạy lại nhiều lần vẫn an toàn)."""
import json


def _add_column_if_missing(cursor, table, column, definition):
    cursor.execute(
        """SELECT COUNT(*) FROM information_schema.COLUMNS
           WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s AND COLUMN_NAME = %s""",
        (table, column),
    )
    if cursor.fetchone()[0] == 0:
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def _add_index_if_missing(cursor, table, index, columns):
    cursor.execute(
        """SELECT COUNT(*) FROM information_schema.STATISTICS
           WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s AND INDEX_NAME = %s""",
        (table, index),
    )
    if cursor.fetchone()[0] == 0:
        cursor.execute(f"ALTER TABLE {table} ADD INDEX {index} ({columns})")


def _table_exists(cursor, table):
    cursor.execute(
        "SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s",
        (table,),
    )
    return cursor.fetchone()[0] > 0


def ensure_map_schema(cursor):
    # Hình dạng đoạn đường mà API dùng để đo tốc độ: danh sách các đường,
    # mỗi đường là danh sách [kinh độ, vĩ độ]. Mỗi tuyến chỉ giữ bản mới nhất.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS road_geometry (
            road_name VARCHAR(255) PRIMARY KEY,
            api_source VARCHAR(50),
            paths JSON NOT NULL,
            updated_at DATETIME NOT NULL
        )
    """)
    # Thống kê theo ngày/tuần/tháng/năm trên dashboard lọc fact_flow theo khoảng thời gian
    if _table_exists(cursor, "fact_flow"):
        _add_index_if_missing(cursor, "fact_flow", "idx_flow_time", "record_time")
    # Vị trí (điểm giữa) của sự cố
    for table in ("traffic_incidents", "fact_traffic"):
        if _table_exists(cursor, table):
            _add_column_if_missing(cursor, table, "lat", "DOUBLE NULL")
            _add_column_if_missing(cursor, table, "lon", "DOUBLE NULL")


def save_road_geometry(cursor, road_name, api_source, paths, updated_at):
    """paths: list các đường, mỗi đường là list [lon, lat]. Bỏ qua nếu rỗng."""
    paths = [p for p in paths if len(p) >= 2]
    if not paths:
        return
    cursor.execute(
        """INSERT INTO road_geometry (road_name, api_source, paths, updated_at)
           VALUES (%s, %s, %s, %s)
           ON DUPLICATE KEY UPDATE api_source = VALUES(api_source),
                                   paths = VALUES(paths), updated_at = VALUES(updated_at)""",
        (road_name, api_source, json.dumps(paths, separators=(",", ":")), updated_at),
    )
