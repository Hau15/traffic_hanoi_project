"""Dọn dữ liệu chi tiết cũ để database không phình mãi: python -m pipeline cleanup

- fact_cell_flow (lưới toàn nội thành, mỗi 10 phút ~1.100 ô): giữ CELL_KEEP_DAYS ngày gần nhất. Ngày cũ hơn
  được xuất ra file Parquet (archive/fact_cell_flow/YYYY-MM/YYYY-MM-DD.parquet, nén theo cột, nhỏ hơn nhiều
  lần) rồi mới xóa khỏi MySQL. Số theo giờ vẫn còn mãi trong mart_cell_hourly.
- traffic_incidents (bản thô của sự cố): giữ STAGING_KEEP_DAYS ngày. Chỉ xóa dòng đã được transform chép sang
  fact_traffic (id <= etl_state), nên không mất sự cố nào; fact_traffic giữ mãi.

An toàn khi chạy lại: chỉ xóa những giờ mart đã tổng hợp xong (mart tăng dần, không tính lại từ đầu), xóa từng
đợt nhỏ, và chỉ xóa một ngày sau khi file Parquet của ngày đó đã ghi xong và đọc lại đủ số dòng.
Lưu ý: vì vậy đừng xóa các bảng mart_*: tính lại từ đầu sẽ thiếu những ngày đã dọn (xem README).
"""
import logging
import os
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

from pipeline import db
from pipeline.transform import STATE_NAME

log = logging.getLogger(__name__)
CELL_KEEP_DAYS = 60
STAGING_KEEP_DAYS = 7
CHUNK = 20_000          # xóa từng đợt nhỏ: không khóa bảng lâu, không làm binlog một lần quá to
PROJECT_DIR = Path(__file__).resolve().parents[1]
CELL_COLUMNS = ["record_time", "source", "h3_cell", "road_m", "closed_m", "jam_m", "speed_ratio"]


def archive_dir():
    return Path(os.getenv("TRAFFIC_ARCHIVE_DIR", PROJECT_DIR / "archive"))


def purge_before(today, keep_days, covered_until):
    """Mốc (đầu ngày) mà dữ liệu trước đó được xóa: giữ keep_days ngày, và không vượt quá ngày mart đã tổng hợp
    trọn (covered_until: giờ mới nhất trong mart; None = mart trống -> không xóa gì)."""
    if covered_until is None:
        return None
    return min(datetime.combine(today - timedelta(days=keep_days), datetime.min.time()),
               pd.Timestamp(covered_until).normalize().to_pydatetime())


def cell_archive_path(root, day):
    return Path(root) / "fact_cell_flow" / f"{day:%Y-%m}" / f"{day:%Y-%m-%d}.parquet"


def write_parquet(df, path):
    """Ghi file tạm rồi đổi tên (máy tắt giữa chừng không để lại file dở), đọc lại để chắc đủ số dòng."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".parquet.tmp")
    df.to_parquet(tmp, index=False, compression="zstd")
    if len(pd.read_parquet(tmp, columns=["record_time"])) != len(df):
        tmp.unlink()
        raise RuntimeError(f"File lưu trữ {path.name} không đủ số dòng, không xóa dữ liệu ngày này")
    tmp.replace(path)
    path.chmod(0o664)


def _delete_chunks(conn, cur, sql, params):
    total = 0
    while True:
        cur.execute(sql + f" LIMIT {CHUNK}", params)
        conn.commit()
        total += cur.rowcount
        if cur.rowcount < CHUNK:
            return total


def _max(cur, sql, params=()):
    cur.execute(sql, params)
    return cur.fetchone()[0]


def archive_old_cells(conn, cur, today):
    cutoff = purge_before(today, CELL_KEEP_DAYS, _max(cur, "SELECT MAX(hour_start) FROM mart_cell_hourly"))
    if cutoff is None:
        return 0
    cur.execute("SELECT DISTINCT DATE(record_time) FROM fact_cell_flow WHERE record_time < %s ORDER BY 1", (cutoff,))
    days, root, deleted = [r[0] for r in cur.fetchall()], archive_dir(), 0
    for day in days:
        start, end = datetime.combine(day, datetime.min.time()), datetime.combine(day + timedelta(days=1),
                                                                                 datetime.min.time())
        cur.execute(f"SELECT {', '.join(CELL_COLUMNS)} FROM fact_cell_flow "
                    "WHERE record_time >= %s AND record_time < %s", (start, end))
        df = pd.DataFrame(cur.fetchall(), columns=CELL_COLUMNS)
        path = cell_archive_path(root, day)
        if path.exists():  # lần trước đã ghi file nhưng chưa xóa xong: ghép để không mất dòng nào
            df = pd.concat([pd.read_parquet(path), df]).drop_duplicates(["record_time", "source", "h3_cell"])
        write_parquet(df, path)
        n = _delete_chunks(conn, cur, "DELETE FROM fact_cell_flow WHERE record_time >= %s AND record_time < %s",
                           (start, end))
        deleted += n
        log.info("Lưu trữ lưới ngày %s: %d dòng -> %s (%.1f MB), đã xóa %d dòng khỏi MySQL",
                 day, len(df), path, path.stat().st_size / 1e6, n)
    return deleted


def purge_old_staging(conn, cur, today):
    cutoff = purge_before(today, STAGING_KEEP_DAYS, _max(cur, "SELECT MAX(hour_start) FROM mart_incident_hourly"))
    done = _max(cur, "SELECT last_id FROM etl_state WHERE name = %s", (STATE_NAME,))
    if cutoff is None or not done:
        return 0
    n = _delete_chunks(conn, cur, "DELETE FROM traffic_incidents WHERE id <= %s AND record_time < %s "
                       # thiếu tên đường thì transform không JOIN được dim_location: dòng đó không có trong fact
                       "AND from_road IS NOT NULL AND to_road IS NOT NULL ORDER BY id",
                       (done, cutoff))
    log.info("Đã xóa %d dòng sự cố thô trước %s (đã có trong fact_traffic)", n, cutoff)
    return n


def run_cleanup(today=None):
    today = today or date.today()
    with db.connect() as (conn, cur):
        cells = archive_old_cells(conn, cur, today)
        staging = purge_old_staging(conn, cur, today)
    log.info("Dọn xong: %d dòng lưới (đã lưu Parquet), %d dòng sự cố thô", cells, staging)
