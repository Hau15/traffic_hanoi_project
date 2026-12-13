"""Kiểm tra chất lượng dữ liệu sau mỗi lần thu thập: tuyến nào không có dữ liệu mới thì task báo lỗi.

Lý do có bước này: tuyến Quốc lộ 1A từng KHÔNG CÓ MỘT LẦN ĐO NÀO suốt nhiều tuần (tọa độ sai, API trả
về rỗng) mà mọi task vẫn xanh. Một lần lỗi lẻ (mạng chập chờn) không tính: chỉ báo khi tuyến đã quá
STALE_AFTER không có dữ liệu, tức là lỡ liền nhiều lần chạy (mỗi lần cách 10 phút).
"""
import logging
from datetime import datetime, timedelta

from pipeline import db, repository
from roads import ALL_ROADS

log = logging.getLogger(__name__)
STALE_AFTER = timedelta(minutes=30)
GRID_FEED = "Lưới toàn thành phố (TomTom tiles)"


def find_problems(latest_flow, latest_feeds, now, roads=ALL_ROADS, stale_after=STALE_AFTER):
    """latest_flow: {tuyến: lần đo gần nhất}; latest_feeds: {nguồn khác (sự cố, lưới H3...): lần ghi gần
    nhất}. Trả về danh sách mô tả vấn đề (rỗng = ổn)."""
    problems = []
    for road in roads:
        last = latest_flow.get(road)
        if last is None:
            problems.append(f"{road}: chưa từng có dữ liệu (kiểm tra tọa độ/từ khóa trong roads.py)")
        elif now - last > stale_after:
            problems.append(f"{road}: không có dữ liệu mới từ {last:%H:%M %d/%m} ({_age(now - last)})")
    for feed, last in latest_feeds.items():
        if last is None:
            problems.append(f"{feed}: chưa từng có dữ liệu")
        elif now - last > stale_after:
            problems.append(f"{feed}: không có dữ liệu mới từ {last:%H:%M %d/%m} ({_age(now - last)})")
    return problems


def _age(delta):
    minutes = int(delta.total_seconds() // 60)
    return f"{minutes} phút trước" if minutes < 120 else f"{minutes // 60} giờ trước"


def run_quality_check(now=None):
    with db.connect() as (_, cur):
        db.ensure_schema(cur)  # bảng fact_cell_flow có thể chưa được tạo nếu job tomtom-tiles chưa chạy lần nào
        feeds = {"Sự cố": repository.latest_incident_time(cur),
                 GRID_FEED: repository.latest_cell_flow_time(cur, "tomtom")}
        problems = find_problems(repository.latest_flow_times(cur), feeds, now or datetime.now())
    if problems:
        for p in problems:
            log.error(p)
        raise RuntimeError(f"{len(problems)} vấn đề về dữ liệu (xem log ở trên)")
    log.info("Dữ liệu ổn: %d/%d tuyến, sự cố và lưới toàn thành phố đều có dữ liệu trong %d phút qua",
             len(ALL_ROADS), len(ALL_ROADS), STALE_AFTER.total_seconds() // 60)
