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


def find_problems(latest_flow, latest_incident, now, roads=ALL_ROADS, stale_after=STALE_AFTER):
    """latest_flow: {tuyến: lần đo gần nhất}. Trả về danh sách mô tả vấn đề (rỗng = ổn)."""
    problems = []
    for road in roads:
        last = latest_flow.get(road)
        if last is None:
            problems.append(f"{road}: chưa từng có dữ liệu (kiểm tra tọa độ/từ khóa trong roads.py)")
        elif now - last > stale_after:
            problems.append(f"{road}: không có dữ liệu mới từ {last:%H:%M %d/%m} ({_age(now - last)})")
    if latest_incident is None:
        problems.append("Sự cố: chưa từng có dữ liệu")
    elif now - latest_incident > stale_after:
        problems.append(f"Sự cố: không có dữ liệu mới từ {latest_incident:%H:%M %d/%m} ({_age(now - latest_incident)})")
    return problems


def _age(delta):
    minutes = int(delta.total_seconds() // 60)
    return f"{minutes} phút trước" if minutes < 120 else f"{minutes // 60} giờ trước"


def run_quality_check(now=None):
    with db.connect() as (_, cur):
        problems = find_problems(repository.latest_flow_times(cur), repository.latest_incident_time(cur),
                                 now or datetime.now())
    if problems:
        for p in problems:
            log.error(p)
        raise RuntimeError(f"{len(problems)} vấn đề về dữ liệu (xem log ở trên)")
    log.info("Dữ liệu ổn: %d/%d tuyến và sự cố đều có dữ liệu trong %d phút qua",
             len(ALL_ROADS), len(ALL_ROADS), STALE_AFTER.total_seconds() // 60)
