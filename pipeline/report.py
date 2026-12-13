"""Báo cáo tuần cho người phân tích: python -m pipeline report [YYYY-MM-DD | all]

  (không tham số)  tuần gần nhất đã kết thúc (DAG hanoi_traffic_weekly_report chạy mỗi sáng thứ Hai)
  YYYY-MM-DD       tuần chứa ngày đó
  all              mọi tuần đã kết thúc có dữ liệu (dùng một lần để tạo báo cáo cho các tuần cũ)

Số liệu lấy từ các bảng mart (pipeline/marts.py), tính trong analytics/weekly.py; báo cáo (Markdown) lưu vào
bảng report_weekly để dashboard hiển thị và cho tải về. Chạy lại cùng tuần thì ghi đè (số liệu mới nhất).
"""
import logging
import warnings
from datetime import date, datetime, timedelta

import mysql.connector
import pandas as pd

from analytics import geo, weekly
from analytics.export import FEED_LABELS
from config import DB_CONFIG
from pipeline import db
from pipeline.marts import ensure_marts

log = logging.getLogger(__name__)
# pandas cảnh báo khi đọc bằng kết nối mysql-connector (không phải SQLAlchemy): vẫn đúng, chỉ làm rối log
warnings.filterwarnings("ignore", message="pandas only supports SQLAlchemy")

DDL = """CREATE TABLE IF NOT EXISTS report_weekly (
    week_start DATE NOT NULL PRIMARY KEY,
    generated_at DATETIME NOT NULL,
    good_days TINYINT UNSIGNED NOT NULL,
    markdown MEDIUMTEXT NOT NULL
)"""

WEEKDAYS = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]


# ---------- Đọc dữ liệu ----------

def _query(conn, sql, params):
    df = pd.read_sql(sql, conn, params=params)
    for col in df.columns:  # DECIMAL của MySQL -> số thực
        if df[col].dtype == object and col not in ("road_name", "feed"):
            converted = pd.to_numeric(df[col], errors="coerce")
            if converted.notna().any():
                df[col] = converted.astype(float)
    if "day" in df.columns:
        df["day"] = pd.to_datetime(df["day"])
    return df


def load_week(conn, start):
    """Đọc mọi thứ báo cáo cần cho tuần bắt đầu `start` (và tuần trước để so sánh)."""
    end, prev_start = start + timedelta(days=7), start - timedelta(days=7)
    road_sql = """SELECT road_name, DATE(hour_start) AS day, HOUR(hour_start) AS hour, n, ratio_sum, speed_sum,
                         tpk_sum, fpk_sum, dpk_sum, dpk_max
                  FROM mart_road_hourly WHERE hour_start >= %s AND hour_start < %s"""
    inc_sql = """SELECT DATE(hour_start) AS day, HOUR(hour_start) AS hour, batches, incidents_sum, serious_sum,
                        closure_sum FROM mart_incident_hourly WHERE hour_start >= %s AND hour_start < %s"""
    geometry = pd.read_sql("SELECT road_name, paths FROM road_geometry", conn)
    paths = geo.explode_paths(geometry) if not geometry.empty else pd.DataFrame(columns=["road_name", "path"])
    return weekly.WeeklyData(
        start=start,
        road=_query(conn, road_sql, (start, end)),
        prev_road=_query(conn, road_sql, (prev_start, start)),
        cells=_query(conn, """SELECT DATE(hour_start) AS day, HOUR(hour_start) AS hour, h3_cell, n, road_m_sum,
                                     open_m_sum, jam_m_sum, ratio_m_sum
                              FROM mart_cell_hourly WHERE source = 'tomtom' AND hour_start >= %s AND hour_start < %s""",
                     (start, end)),
        incidents=_query(conn, inc_sql, (start, end)),
        prev_incidents=_query(conn, inc_sql, (prev_start, start)),
        coverage=_query(conn, "SELECT day, feed, completeness FROM v_coverage_daily WHERE day >= %s AND day < %s",
                        (start, end)),
        lengths=geo.road_lengths(paths) if not paths.empty else pd.Series(dtype=float),
        paths=paths,
    )


# ---------- Trình bày (Markdown) ----------

def num(x, decimals=1):
    """29.5 -> "29,5" (dấu phẩy thập phân kiểu Việt Nam)."""
    return f"{x:,.{decimals}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def pct(x):
    return f"{x * 100:.0f}%"


def hour_range(hour):
    return f"{int(hour):02d}–{int(hour) + 1:02d}h"


def change_text(delta, unit="phút", decimals=1):
    if delta is None or delta != delta:
        return "—"
    if abs(delta) < 0.05:
        return "không đổi"
    return f"{'+' if delta > 0 else '−'}{num(abs(delta), decimals)} {unit}"


def coverage_table(report):
    days = [report.start + timedelta(days=i) for i in range(7)]
    head = "| Nguồn | " + " | ".join(f"{WEEKDAYS[i]} {d:%d/%m}" for i, d in enumerate(days)) + " |"
    lines = [head, "|---|" + "---:|" * 7]
    for feed, row in report.coverage.iterrows():
        lines.append(f"| {FEED_LABELS.get(feed, feed)} | " + " | ".join(pct(v) for v in row.values) + " |")
    return "\n".join(lines)


def summary_lines(report):
    out = []
    if report.peak:
        change = ("" if report.peak_change is None else
                  f" ({change_text(report.peak_change)} so với tuần trước, trên "
                  f"{len(report.common_peak_hours)} khung giờ cao điểm cả hai tuần đều có dữ liệu)")
        out.append(f"- Giờ cao điểm (7–9h, 16–19h): mỗi tuyến chậm thêm trung bình "
                   f"**{num(report.peak['delay'])} phút** so với lúc đường vắng{change}.")
    if report.worst_hour:
        out.append(f"- Khung giờ tệ nhất trong ngày: **{hour_range(report.worst_hour[0])}** "
                   f"(mỗi tuyến chậm thêm {num(report.worst_hour[1])} phút).")
    if not report.roads.empty and report.roads["peak_delay"].notna().any():
        r = report.roads.iloc[0]
        out.append(f"- Tuyến tệ nhất giờ cao điểm: **{r['road_name']}** (chậm thêm {num(r['peak_delay'])} phút "
                   f"trên {num(r['km'])} km đoạn đo).")
    if not report.hotspots.empty:
        h = report.hotspots.iloc[0]
        where = f"gần {h['near_road']}" if isinstance(h["near_road"], str) else f"tọa độ {h['lat']:.4f}, {h['lon']:.4f}"
        out.append(f"- Điểm nóng toàn nội thành: khu vực {where}, **{pct(h['jam_share'])}** chiều dài đường "
                   "kẹt trong giờ cao điểm.")
    inc = report.incidents
    if inc:
        change = "" if inc["change"] is None else f", {change_text(inc['change'], 'sự cố', 0)} so với tuần trước"
        out.append(f"- Sự cố: trung bình **{num(inc['avg'], 0)}** sự cố đang diễn ra cùng lúc trên toàn Hà Nội "
                   f"({num(inc['serious'], 0)} nghiêm trọng, {num(inc['closures'], 0)} đóng đường); "
                   f"nhiều nhất lúc {hour_range(inc['peak_hour'])} ({num(inc['peak_avg'], 0)}){change}.")
    return out or ["- Tuần này không có dữ liệu đủ tin cậy để tổng hợp."]


def roads_table(roads):
    if roads.empty:
        return "_Không có dữ liệu tốc độ đủ tin cậy._"
    lines = ["| # | Tuyến | Chậm thêm giờ cao điểm | So với tuần trước | Giờ nên tránh | Giờ nên đi | Giờ ùn tắc |",
             "|---:|---|---:|---:|---|---|---:|"]
    for i, r in enumerate(roads.itertuples(), 1):
        peak = "—" if r.peak_delay != r.peak_delay else f"{num(r.peak_delay)} phút"
        avoid = "—" if r.avoid_hour != r.avoid_hour else f"{hour_range(r.avoid_hour)} (+{num(r.avoid_delay)})"
        best = "—" if r.best_hour != r.best_hour else f"{hour_range(r.best_hour)} (+{num(r.best_delay)})"
        lines.append(f"| {i} | {r.road_name} | {peak} | {change_text(r.change)} | {avoid} | {best} | "
                     f"{int(r.jam_hours)}/{int(r.hours)} |")
    return "\n".join(lines)


def hotspots_table(spots):
    if spots.empty:
        return "_Chưa có dữ liệu lưới toàn nội thành đủ tin cậy trong tuần này._"
    lines = ["| # | Vị trí (tâm ô ~0,1 km²) | Gần tuyến | Đường kẹt | Tốc độ so với lúc vắng | Giờ có dữ liệu |",
             "|---:|---|---|---:|---:|---:|"]
    for i, s in enumerate(spots.itertuples(), 1):
        link = f"[{s.lat:.4f}, {s.lon:.4f}](https://www.google.com/maps?q={s.lat:.5f},{s.lon:.5f})"
        near = f"{s.near_road} ({int(s.near_m)} m)" if isinstance(s.near_road, str) else "—"
        lines.append(f"| {i} | {link} | {near} | {pct(s.jam_share)} | {pct(s.speed_ratio)} | {int(s.hours)} |")
    return "\n".join(lines)


def render(report, generated_at):
    iso = report.start.isocalendar()
    trust = (f"**{report.good_days}/7 ngày** đủ dữ liệu (≥ {pct(weekly.RELIABLE)} số lần đo của TomTom 12 tuyến).")
    if not report.reliable:
        trust += " ⚠️ **Ít dữ liệu: chỉ nên xem như tham khảo, chưa đủ để kết luận xu hướng.**"
    return "\n\n".join([
        f"# Giao thông Hà Nội · tuần {iso.week}/{iso.year} ({report.start:%d/%m} – {report.end:%d/%m/%Y})",
        f"> **Độ tin cậy:** {trust}",
        "## Tóm tắt\n\n" + "\n".join(summary_lines(report)),
        "## Độ phủ dữ liệu theo ngày\n\n" + coverage_table(report),
        "## Xếp hạng tuyến\n\n" + roads_table(report.roads) +
        "\n\n_Chậm thêm = số phút đi hết đoạn đo lâu hơn lúc đường vắng, trung bình các lần đo giờ cao điểm. "
        "So với tuần trước chỉ tính trên khung giờ cả hai tuần đều có dữ liệu (— = không so được). "
        "Giờ nên tránh / nên đi: trung bình theo giờ trong ngày (giờ nên đi chỉ xét 6–22h). "
        "Giờ ùn tắc: số giờ tốc độ dưới 50% lúc vắng / số giờ có dữ liệu._",
        "## Điểm nóng toàn nội thành (giờ cao điểm)\n\n" + hotspots_table(report.hotspots) +
        "\n\n_Đường kẹt = tỉ lệ chiều dài đường trong ô chạy dưới 50% tốc độ lúc vắng (không tính đoạn đang đóng)._",
        "## Nguồn và cách tính\n\n"
        "- Tốc độ: TomTom Flow Segment (12 tuyến), HERE Traffic v7 (5 tuyến), TomTom Vector Flow Tiles "
        "(mọi con đường trong khoảng Vành đai 3, gom theo ô H3). Sự cố: TomTom Incident Details. Mỗi 10 phút.\n"
        f"- Chỉ dùng những giờ có ít nhất {weekly.MIN_HOUR_N}/6 lần đo. Ngày đủ dữ liệu: ≥ {pct(weekly.RELIABLE)} "
        "số lần đo trong ngày.\n"
        "- Số sự cố là số sự cố đang diễn ra CÙNG LÚC (trung bình các lần lấy), không phải tổng số mã sự cố.\n"
        "- Số liệu theo giờ để tự phân tích: tab **Dữ liệu** của dashboard (tải CSV).",
        f"_Tạo lúc {generated_at:%H:%M %d/%m/%Y} bởi `python -m pipeline report`._",
    ]) + "\n"


# ---------- Chạy ----------

def weeks_to_build(target, first_day, today):
    """Danh sách thứ Hai cần tạo báo cáo: None -> tuần vừa kết thúc; 'all' -> mọi tuần đã kết thúc có dữ liệu."""
    last = weekly.last_complete_week(today)
    if target is None:
        return [last]
    if target == "all":
        if first_day is None:
            return []
        start, weeks = weekly.week_start(first_day), []
        while start <= last:
            weeks.append(start)
            start += timedelta(days=7)
        return weeks
    return [weekly.week_start(date.fromisoformat(target))]


def run_report(target=None, today=None):
    today = today or date.today()
    with db.connect() as (conn, cur):
        db.ensure_schema(cur)
        ensure_marts(cur)
        cur.execute(DDL)
        cur.execute("SELECT MIN(day) FROM v_coverage_daily")
        first_day = cur.fetchone()[0]
    weeks = weeks_to_build(target, first_day, today)
    conn = mysql.connector.connect(**DB_CONFIG)
    try:
        for start in weeks:
            report = weekly.build(load_week(conn, start))
            now = datetime.now().replace(microsecond=0)
            with db.connect() as (_, cur):
                cur.execute("""REPLACE INTO report_weekly (week_start, generated_at, good_days, markdown)
                               VALUES (%s, %s, %s, %s)""", (start, now, report.good_days, render(report, now)))
            log.info("Báo cáo tuần %s: %d/7 ngày đủ dữ liệu%s", start, report.good_days,
                     "" if report.reliable else " (chỉ để tham khảo)")
    finally:
        conn.close()
    return weeks
