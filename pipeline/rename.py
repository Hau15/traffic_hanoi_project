"""Đổi tên một tuyến mà KHÔNG tách lịch sử: python -m pipeline rename-road "Tên cũ" "Tên mới"

fact_flow và road_geometry nhận diện tuyến bằng tên (road_name). Nếu chỉ sửa tên trong roads.py thì
các lần đo cũ vẫn mang tên cũ và dashboard coi đó là hai tuyến khác nhau. Job này đổi tên ở mọi bảng
trong một transaction (lỗi giữa chừng thì không đổi gì).

Thứ tự đúng: dừng DAG (hoặc chạy ngay giữa hai lần thu thập) -> sửa tên trong roads.py -> chạy job này.
"""
import logging

from pipeline import db
from roads import ALL_ROADS

log = logging.getLogger(__name__)
TABLES = ("fact_flow", "road_geometry")


def rename_road(cur, old, new):
    """Đổi tên trong mọi bảng; trả về {bảng: số dòng đã đổi}."""
    if old == new:
        raise ValueError("Tên cũ và tên mới giống nhau")
    cur.execute("SELECT COUNT(*) FROM road_geometry WHERE road_name = %s", (new,))
    if cur.fetchone()[0]:
        # road_geometry có khóa chính road_name: bản hình dạng của tên mới sẽ được ghi lại ở lần đo sau
        cur.execute("DELETE FROM road_geometry WHERE road_name = %s", (old,))
    changed = {}
    for table in TABLES:
        cur.execute(f"UPDATE {table} SET road_name = %s WHERE road_name = %s", (new, old))
        changed[table] = cur.rowcount
    return changed


def run_rename(old, new):
    if new not in ALL_ROADS:
        raise ValueError(f"'{new}' chưa có trong roads.py: hãy sửa tên trong roads.py trước")
    if old in ALL_ROADS:
        log.warning("'%s' vẫn còn trong roads.py: lần thu thập sau sẽ lại ghi dữ liệu dưới tên cũ", old)
    with db.connect() as (conn, cur):
        conn.start_transaction()
        changed = rename_road(cur, old, new)
    log.info("Đã đổi '%s' -> '%s': %s", old, new, ", ".join(f"{t} {n} dòng" for t, n in changed.items()))
    return changed
