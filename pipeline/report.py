"""Báo cáo ngày và báo cáo tuần cho người phân tích: python -m pipeline report [YYYY-MM-DD | all]

  (không tham số)  mọi ngày / tuần đã kết thúc mà chưa có báo cáo, và luôn làm mới hôm qua + tuần vừa qua
                   (DAG hanoi_traffic_reports chạy mỗi đêm; máy tắt nhiều ngày thì lần chạy sau tạo bù đủ)
  YYYY-MM-DD       ngày đó và tuần chứa ngày đó
  all              tạo lại mọi báo cáo (vd. sau khi đổi cách tính)

Chỉ tạo báo cáo cho kỳ có dữ liệu. Số liệu lấy từ các bảng mart (pipeline/marts.py), tính trong
analytics/report.py; báo cáo (Markdown) lưu vào bảng reports để dashboard hiển thị và cho tải về.
"""
import logging
import warnings
from datetime import date, datetime, timedelta

import mysql.connector
import pandas as pd

from analytics import geo
from analytics import report as stats
from analytics.export import FEED_LABELS
from analytics.periods import WEEKDAY_SHORT
from config import DB_CONFIG
from pipeline import db
from pipeline.marts import ensure_marts

log = logging.getLogger(__name__)
# pandas cảnh báo khi đọc bằng kết nối mysql-connector (không phải SQLAlchemy): vẫn đúng, chỉ làm rối log
warnings.filterwarnings("ignore", message="pandas only supports SQLAlchemy")

DDL = """CREATE TABLE IF NOT EXISTS reports (
    kind VARCHAR(8) NOT NULL,              -- day | week
    period_start DATE NOT NULL,            -- ngày (báo cáo ngày) hoặc thứ Hai (báo cáo tuần)
    generated_at DATETIME NOT NULL,
    coverage FLOAT NOT NULL,               -- độ phủ TB của nguồn chính trong kỳ (0–1)
    good_days TINYINT UNSIGNED NOT NULL,   -- số ngày có độ phủ >= 90%
    reliable BOOLEAN NOT NULL,
    markdown MEDIUMTEXT NOT NULL,
    PRIMARY KEY (kind, period_start)
)"""
# Bảng của phiên bản chỉ có báo cáo tuần: nội dung tạo lại được hoàn toàn từ mart
DROP_OLD = "DROP TABLE IF EXISTS report_weekly"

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


def load_period(conn, kind, start, paths):
    """Đọc mọi thứ báo cáo cần cho kỳ bắt đầu `start` (và kỳ so sánh lùi 7 ngày)."""
    length = timedelta(days=stats.KIND_DAYS[kind])
    end, prev_start = start + length, start - stats.COMPARE_BACK
    prev_end = prev_start + length
    road_sql = """SELECT road_name, DATE(hour_start) AS day, HOUR(hour_start) AS hour, n, ratio_sum, speed_sum,
                         tpk_sum, fpk_sum, dpk_sum, dpk_max
                  FROM mart_road_hourly WHERE hour_start >= %s AND hour_start < %s"""
    inc_sql = """SELECT DATE(hour_start) AS day, HOUR(hour_start) AS hour, batches, incidents_sum, serious_sum,
                        closure_sum FROM mart_incident_hourly WHERE hour_start >= %s AND hour_start < %s"""
    return stats.ReportData(
        kind=kind, start=start,
        road=_query(conn, road_sql, (start, end)),
        prev_road=_query(conn, road_sql, (prev_start, prev_end)),
        cells=_query(conn, """SELECT DATE(hour_start) AS day, HOUR(hour_start) AS hour, h3_cell, n, road_m_sum,
                                     open_m_sum, jam_m_sum, ratio_m_sum
                              FROM mart_cell_hourly WHERE source = 'tomtom' AND hour_start >= %s AND hour_start < %s""",
                     (start, end)),
        incidents=_query(conn, inc_sql, (start, end)),
        prev_incidents=_query(conn, inc_sql, (prev_start, prev_end)),
        coverage=_query(conn, "SELECT day, feed, completeness FROM v_coverage_daily WHERE day >= %s AND day < %s",
                        (start, end)),
        lengths=geo.road_lengths(paths) if not paths.empty else pd.Series(dtype=float),
        paths=paths,
        weather=_query(conn, """SELECT DATE(hour_start) AS day, HOUR(hour_start) AS hour, precipitation_mm,
                                       temperature_c FROM weather_hourly
                                WHERE hour_start >= %s AND hour_start < LEAST(%s, NOW())""",  # bỏ giờ còn là dự báo
                       (start, end)),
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


def day_name(d):
    return f"{WEEKDAY_SHORT[d.weekday()]} {d:%d/%m/%Y}"


def compare_label(report):
    """Kỳ so sánh, vd. "tuần trước" / "Thứ 7 tuần trước (05/12)"."""
    if report.kind == stats.WEEK:
        return "tuần trước"
    return f"{WEEKDAY_SHORT[report.start.weekday()].lower()} tuần trước ({report.prev_start:%d/%m})"


def title(report):
    if report.kind == stats.WEEK:
        iso = report.start.isocalendar()
        return f"Giao thông Hà Nội · tuần {iso.week}/{iso.year} ({report.start:%d/%m} – {report.end:%d/%m/%Y})"
    names = {name for _, name in report.holidays or []}
    return f"Giao thông Hà Nội · {day_name(report.start)}" + (f" ({', '.join(sorted(names))})" if names else "")


def trust_text(report):
    if report.kind == stats.WEEK:
        text = (f"**{report.good_days}/7 ngày** đủ dữ liệu (≥ {pct(stats.RELIABLE)} số lần đo của TomTom 12 tuyến).")
    else:
        text = f"có **{pct(report.main_coverage)}** số lần đo trong ngày (TomTom 12 tuyến)."
    if not report.reliable:
        text += " ⚠️ **Ít dữ liệu: chỉ nên xem như tham khảo, chưa đủ để kết luận.**"
    return text


def coverage_table(report):
    days = [report.start + timedelta(days=i) for i in range(stats.KIND_DAYS[report.kind])]
    head = "| Nguồn | " + " | ".join(f"{WEEKDAYS[d.weekday()]} {d:%d/%m}" for d in days) + " |"
    lines = [head, "|---|" + "---:|" * len(days)]
    for feed, row in report.coverage.iterrows():
        lines.append(f"| {FEED_LABELS.get(feed, feed)} | " + " | ".join(pct(v) for v in row.values) + " |")
    return "\n".join(lines)


def context_lines(report):
    """Ngày lễ và thời tiết: giúp đọc đúng các con số (ngày lễ đường vắng, mưa có thể làm chậm hơn)."""
    out, versus = [], compare_label(report)
    if report.holidays:
        days = ", ".join(f"{name} ({d:%d/%m})" for d, name in report.holidays)
        out.append(f"- Ngày lễ: **{days}**. Ngày lễ đường thường vắng hơn ngày đi làm, nên so với {versus} "
                   "chỉ để tham khảo.")
    if report.prev_holidays and not report.holidays:
        days = ", ".join(f"{name} ({d:%d/%m})" for d, name in report.prev_holidays)
        out.append(f"- {versus[0].upper() + versus[1:]} có ngày lễ ({days}), nên phần so sánh chỉ để tham khảo.")
    w = report.weather
    if w:
        rain = "không mưa" if not w["wet_hours"] else (
            f"mưa **{w['wet_hours']} giờ** (tổng {num(w['total_mm'])} mm"
            + (f", {w['peak_wet_hours']} giờ cao điểm có mưa" if w["peak_wet_hours"] else "")
            + (f", {w['heavy_hours']} giờ mưa to" if w["heavy_hours"] else "") + ")")
        out.append(f"- Thời tiết: {rain}, nhiệt độ {w['t_min']:.0f}–{w['t_max']:.0f}°C (Open-Meteo).")
    return out


def summary_lines(report):
    out, versus = context_lines(report), compare_label(report)
    if report.peak:
        change = ("" if report.peak_change is None else
                  f" ({change_text(report.peak_change)} so với {versus}, trên "
                  f"{len(report.common_peak_hours)} khung giờ cao điểm cả hai kỳ đều có dữ liệu)")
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
        change = "" if inc["change"] is None else f", {change_text(inc['change'], 'sự cố', 0)} so với {versus}"
        out.append(f"- Sự cố: trung bình **{num(inc['avg'], 0)}** sự cố đang diễn ra cùng lúc trên toàn Hà Nội "
                   f"({num(inc['serious'], 0)} nghiêm trọng, {num(inc['closures'], 0)} đóng đường); "
                   f"nhiều nhất lúc {hour_range(inc['peak_hour'])} ({num(inc['peak_avg'], 0)}){change}.")
    return out or ["- Kỳ này không có dữ liệu đủ tin cậy để tổng hợp."]


def hourly_table(hourly, weather=None):
    """Báo cáo ngày: mỗi giờ có dữ liệu một dòng, kèm thanh độ dài theo số phút chậm thêm (và mưa nếu có)."""
    if hourly["delay"].notna().sum() == 0:
        return "_Không có giờ nào đủ dữ liệu tốc độ._"
    top = hourly["delay"].max()
    wet = weather["wet_by_hour"] if weather and weather["wet_hours"] else None
    lines = ["| Giờ | Chậm thêm TB mỗi tuyến | Sự cố cùng lúc |" + (" Mưa |" if wet is not None else ""),
             "|---|---|---:|" + ("---:|" if wet is not None else "")]
    for hour, r in hourly.iterrows():
        delay = "—" if r["delay"] != r["delay"] else f"{num(r['delay'])} phút"
        bar = "" if r["delay"] != r["delay"] or top <= 0 else "█" * max(1, round(r["delay"] / top * 12))
        label = f"**{hour_range(hour)}**" if hour in stats.PEAK_HOURS else hour_range(hour)
        incidents = "—" if r["incidents"] != r["incidents"] else num(r["incidents"], 0)
        rain = "" if wet is None else (f" {num(wet[hour])} mm |" if hour in wet.index else " |")
        lines.append(f"| {label} | {delay} {bar} | {incidents} |{rain}")
    return "\n".join(lines) + ("\n\n_Thanh dài = chậm thêm nhiều (so với giờ tệ nhất trong ngày). "
                               "Giờ in đậm là giờ cao điểm. Giờ không có trong bảng: không có dữ liệu._")


def roads_table(roads, versus):
    if roads.empty:
        return "_Không có dữ liệu tốc độ đủ tin cậy._"
    lines = [f"| # | Tuyến | Chậm thêm giờ cao điểm | So với {versus} | Giờ nên tránh | Giờ nên đi | Giờ ùn tắc |",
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
        return "_Chưa có dữ liệu lưới toàn nội thành đủ tin cậy trong kỳ này._"
    lines = ["| # | Vị trí (tâm ô ~0,1 km²) | Gần tuyến | Đường kẹt | Tốc độ so với lúc vắng | Giờ có dữ liệu |",
             "|---:|---|---|---:|---:|---:|"]
    for i, s in enumerate(spots.itertuples(), 1):
        link = f"[{s.lat:.4f}, {s.lon:.4f}](https://www.google.com/maps?q={s.lat:.5f},{s.lon:.5f})"
        near = f"{s.near_road} ({int(s.near_m)} m)" if isinstance(s.near_road, str) else "—"
        lines.append(f"| {i} | {link} | {near} | {pct(s.jam_share)} | {pct(s.speed_ratio)} | {int(s.hours)} |")
    return "\n".join(lines)


def render(report, generated_at):
    is_day, versus = report.kind == stats.DAY, compare_label(report)
    rules = (f"Ngày đủ dữ liệu: ≥ {pct(stats.RELIABLE)} số lần đo trong ngày; tuần có dưới "
             f"{stats.MIN_RELIABLE_DAYS} ngày như vậy thì chỉ để tham khảo." if not is_day else
             f"Ngày có dưới {pct(stats.MIN_DAY_COVERAGE)} số lần đo thì chỉ để tham khảo.")
    sections = [
        f"# {title(report)}",
        f"> **Độ tin cậy:** {trust_text(report)}",
        "## Tóm tắt\n\n" + "\n".join(summary_lines(report)),
    ]
    if is_day:
        sections.append("## Diễn biến trong ngày\n\n" + hourly_table(report.hourly, report.weather))
    sections += [
        ("## Độ phủ dữ liệu\n\n" if is_day else "## Độ phủ dữ liệu theo ngày\n\n") + coverage_table(report),
        "## Xếp hạng tuyến\n\n" + roads_table(report.roads, versus) +
        "\n\n_Chậm thêm = số phút đi hết đoạn đo lâu hơn lúc đường vắng, trung bình các lần đo giờ cao điểm. "
        f"So với {versus} chỉ tính trên khung giờ cả hai kỳ đều có dữ liệu (— = không so được). "
        "Giờ nên tránh / nên đi: trung bình theo giờ trong ngày (giờ nên đi chỉ xét 6–22h). "
        "Giờ ùn tắc: số giờ tốc độ dưới 50% lúc vắng / số giờ có dữ liệu._",
        "## Điểm nóng toàn nội thành (giờ cao điểm)\n\n" + hotspots_table(report.hotspots) +
        "\n\n_Đường kẹt = tỉ lệ chiều dài đường trong ô chạy dưới 50% tốc độ lúc vắng (không tính đoạn đang đóng)._",
        "## Nguồn và cách tính\n\n"
        "- Tốc độ: TomTom Flow Segment (12 tuyến), HERE Traffic v7 (5 tuyến), TomTom Vector Flow Tiles "
        "(mọi con đường trong khoảng Vành đai 3, gom theo ô H3). Sự cố: TomTom Incident Details. Mỗi 10 phút.\n"
        f"- Chỉ dùng những giờ có ít nhất {stats.MIN_HOUR_N}/6 lần đo. {rules}\n"
        + ("- So với cùng thứ tuần trước (không so với hôm qua, vì ngày thường và cuối tuần khác nhau nhiều).\n"
           if is_day else "") +
        "- Số sự cố là số sự cố đang diễn ra CÙNG LÚC (trung bình các lần lấy), không phải tổng số mã sự cố.\n"
        "- Số liệu theo giờ để tự phân tích: tab **Dữ liệu** của dashboard (tải CSV).",
        f"_Tạo lúc {generated_at:%H:%M %d/%m/%Y} bởi `python -m pipeline report`._",
    ]
    return "\n\n".join(sections) + "\n"


# ---------- Chạy ----------

def periods_to_build(target, data_days, existing, today):
    """Các kỳ (kind, ngày bắt đầu) cần tạo báo cáo, chỉ những kỳ đã kết thúc và có dữ liệu.

    target: None -> kỳ chưa có báo cáo + luôn làm mới kỳ gần nhất; "all" -> mọi kỳ; "YYYY-MM-DD" -> ngày đó và
    tuần chứa nó. data_days: các ngày có dữ liệu; existing: tập (kind, ngày bắt đầu) đã có báo cáo.
    """
    if target not in (None, "all"):
        day = date.fromisoformat(target)
        return [(stats.DAY, day), (stats.WEEK, stats.week_start(day))]
    out = []
    for kind in (stats.DAY, stats.WEEK):
        last = stats.last_complete(kind, today)
        starts = sorted({stats.period_start(kind, d) for d in data_days})
        out += [(kind, s) for s in starts
                if s <= last and (target == "all" or s == last or (kind, s) not in existing)]
    return out


def run_report(target=None, today=None):
    today = today or date.today()
    with db.connect() as (conn, cur):
        db.ensure_schema(cur)
        ensure_marts(cur)
        cur.execute(DROP_OLD)
        cur.execute(DDL)
        cur.execute("SELECT DISTINCT day FROM v_coverage_daily WHERE batches > 0")
        data_days = {row[0] for row in cur.fetchall()}
        cur.execute("SELECT kind, period_start FROM reports")
        existing = set(cur.fetchall())
    periods = periods_to_build(target, data_days, existing, today)
    conn = mysql.connector.connect(**DB_CONFIG)
    try:
        geometry = pd.read_sql("SELECT road_name, paths FROM road_geometry", conn)
        paths = geo.explode_paths(geometry) if not geometry.empty else pd.DataFrame(columns=["road_name", "path"])
        for kind, start in periods:
            report = stats.build(load_period(conn, kind, start, paths))
            now = datetime.now().replace(microsecond=0)
            with db.connect() as (_, cur):
                cur.execute("""REPLACE INTO reports (kind, period_start, generated_at, coverage, good_days, reliable,
                                                     markdown) VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                            (kind, start, now, report.main_coverage, report.good_days, report.reliable,
                             render(report, now)))
            log.info("Báo cáo %s %s: độ phủ %s%s", "ngày" if kind == stats.DAY else "tuần", start,
                     pct(report.main_coverage), "" if report.reliable else " (chỉ để tham khảo)")
    finally:
        conn.close()
    log.info("Đã tạo %d báo cáo", len(periods))
    return periods
