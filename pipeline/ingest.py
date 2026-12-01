"""Vòng lặp thu thập dùng chung cho mọi nguồn tốc độ, và lần lấy sự cố.

Quy tắc lỗi (viết MỘT lần ở đây, mọi nguồn đều theo):
- Lỗi API ở một tuyến: ghi cảnh báo, bỏ qua tuyến đó, các tuyến khác vẫn được ghi.
- Lỗi ở MỌI tuyến (key hết hạn, mất mạng...): task báo lỗi để Airflow hiện đỏ và chạy lại.
- Lỗi database: dừng ngay, không ghi gì (rollback).
"""
import logging
from dataclasses import dataclass, field
from datetime import datetime

from pipeline import db, repository
from pipeline.models import NoData, SourceError
from pipeline.sources import tomtom

log = logging.getLogger(__name__)


def now():
    # DATETIME không lưu phần lẻ giây (MySQL làm tròn), nên cắt luôn cho mọi nguồn giống nhau
    return datetime.now().replace(microsecond=0)


@dataclass
class IngestResult:
    saved: list = field(default_factory=list)
    no_data: list = field(default_factory=list)
    failed: list = field(default_factory=list)


def collect(source):
    """Đo mọi tuyến của nguồn (chưa ghi DB): (danh sách FlowReading, IngestResult)."""
    readings, result = [], IngestResult()
    for road_name in source.roads:
        try:
            reading = source.fetch(road_name)
        except NoData as e:
            log.warning("%s · %s: không có dữ liệu (%s)", source.name, road_name, e)
            result.no_data.append(road_name)
            continue
        except SourceError as e:
            log.warning("%s · %s: %s", source.name, road_name, e)
            result.failed.append(road_name)
            continue
        readings.append(reading)
        result.saved.append(road_name)
        log.info("%s · %s: %s/%s km/h%s", source.name, road_name, reading.speed_kmh, reading.free_flow_kmh,
                 f" ({reading.note})" if reading.note else "")
    return readings, result


def run_flow_ingest(source):
    record_time = now()
    readings, result = collect(source)
    with db.connect() as (_, cur):
        db.ensure_schema(cur)
        for reading in readings:
            repository.save_flow(cur, reading, record_time)

    total = len(source.roads)
    log.info("%s: đã ghi %d/%d tuyến lúc %s", source.name, len(result.saved), total, record_time)
    if result.failed or result.no_data:
        log.warning("%s: lỗi API %s · không có dữ liệu %s", source.name, result.failed or "-", result.no_data or "-")
    if not result.saved:
        raise RuntimeError(f"{source.name}: không lấy được tuyến nào ({len(result.failed)} lỗi API, "
                           f"{len(result.no_data)} không có dữ liệu)")
    return result


def run_incident_ingest():
    record_time = now()
    incidents = tomtom.fetch_incidents()  # lỗi API -> SourceError -> task báo lỗi
    with db.connect() as (_, cur):
        db.ensure_schema(cur)
        repository.save_incidents(cur, incidents, record_time)
    log.info("TomTom: đã ghi %d sự cố lúc %s", len(incidents), record_time)
    return len(incidents)
