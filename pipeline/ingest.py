"""Vòng lặp thu thập dùng chung cho mọi nguồn tốc độ, và lần lấy sự cố.

Quy tắc lỗi (viết MỘT lần ở đây, mọi nguồn đều theo):
- Lỗi API ở một tuyến: ghi cảnh báo, bỏ qua tuyến đó, các tuyến khác vẫn được ghi.
- Lỗi ở MỌI tuyến (key hết hạn, mất mạng...): task báo lỗi để Airflow hiện đỏ và chạy lại.
- Lỗi database: dừng ngay, không ghi gì (rollback).
"""
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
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


TILE_WORKERS = 4  # số tile tải song song: đủ nhanh (49 tile trong vài giây) mà không dồn dập API


def collect_cells(source, workers=TILE_WORKERS):
    """Nguồn theo vùng (vd. TomTomTileSource): tải song song mọi vùng, cộng các ô H3 trùng nhau giữa
    các vùng (ô nằm trên ranh giới hai tile). Một vùng lỗi chỉ để lại khoảng trống, không dừng cả lần chạy.
    Trả về (list CellFlow, IngestResult theo vùng)."""
    cells, result = {}, IngestResult()
    with ThreadPoolExecutor(workers) as pool:
        futures = {pool.submit(source.fetch, area): area for area in source.tiles}
        for future in as_completed(futures):
            area = futures[future]
            try:
                part = future.result()
            except SourceError as e:
                log.warning("%s · vùng %s: %s", source.name, area, e)
                result.failed.append(area)
                continue
            for cell, flow in part.items():
                if cell in cells:
                    cells[cell].merge(flow)
                else:
                    cells[cell] = flow
            (result.saved if part else result.no_data).append(area)
    return list(cells.values()), result


def run_cell_ingest(source):
    record_time = now()
    cells, result = collect_cells(source)
    total = len(source.tiles)
    if not cells:
        raise RuntimeError(f"{source.name}: không có dữ liệu ({len(result.failed)}/{total} vùng lỗi API, "
                           f"{len(result.no_data)} vùng trống)")
    with db.connect() as (_, cur):
        db.ensure_schema(cur)
        n = repository.save_cell_flow(cur, cells, source.source, record_time)
    road_km = sum(c.road_m for c in cells) / 1000
    log.info("%s: đã ghi %d ô H3 (%.0f km đường) từ %d/%d vùng lúc %s",
             source.name, n, road_km, len(result.saved), total, record_time)
    if result.failed:
        log.warning("%s: %d vùng lỗi API, bản đồ lần này có khoảng trống: %s",
                    source.name, len(result.failed), sorted(result.failed))
    return result


def run_incident_ingest():
    record_time = now()
    incidents = tomtom.fetch_incidents()  # lỗi API -> SourceError -> task báo lỗi
    with db.connect() as (_, cur):
        db.ensure_schema(cur)
        repository.save_incidents(cur, incidents, record_time)
    log.info("TomTom: đã ghi %d sự cố lúc %s", len(incidents), record_time)
    return len(incidents)
