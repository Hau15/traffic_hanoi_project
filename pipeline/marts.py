"""Bảng tổng hợp theo giờ (data mart) cho người phân tích: python -m pipeline marts

Bảng gốc (fact_flow, fact_cell_flow, traffic_incidents) lưu từng lần đo 10 phút: chi tiết nhưng to và khó
dùng. Mart gộp theo GIỜ và chỉ lưu các đại lượng CỘNG ĐƯỢC (tổng, số lần đo), để gộp tiếp theo ngày/tuần
vẫn đúng; các view v_* đổi chúng thành số dễ đọc (trung bình, tỉ lệ, độ phủ). Mô tả từng cột: DATASETS.

Làm mới tăng dần và chạy lại bao nhiêu lần cũng được: mỗi lần tính lại các giờ kể từ (giờ mới nhất đã có
trong mart - LOOKBACK), XÓA rồi GHI LẠI các giờ đó trong cùng một transaction. Lần đầu (mart trống): tính
toàn bộ lịch sử.
"""
import logging
from dataclasses import dataclass, field
from datetime import timedelta

from pipeline import db

log = logging.getLogger(__name__)
LOOKBACK = timedelta(hours=2)   # đủ cho task thử lại sau 5 phút / dữ liệu ghi muộn
BATCHES_PER_HOUR = 6            # thu thập mỗi 10 phút
MIN_SPEED = 3                   # giống analytics.metrics.MIN_SPEED: tránh chia cho 0 khi đường bị chặn
SERIOUS = 3                     # magnitudeOfDelay >= 3: nghiêm trọng (gồm cả đóng đường = 4)
CLOSURE = 4

HOUR = "TIMESTAMP(DATE(record_time), MAKETIME(HOUR(record_time), 0, 0))"

# ---------- Bảng mart (chỉ đại lượng cộng được) ----------
DDL = [
    """CREATE TABLE IF NOT EXISTS mart_road_hourly (
        hour_start DATETIME NOT NULL,
        road_name VARCHAR(255) NOT NULL,
        api_source VARCHAR(50) NOT NULL,
        n SMALLINT UNSIGNED NOT NULL,
        speed_sum DOUBLE NOT NULL,
        free_flow_sum DOUBLE NOT NULL,
        ratio_sum DOUBLE NOT NULL,
        tpk_sum DOUBLE NOT NULL,
        fpk_sum DOUBLE NOT NULL,
        dpk_sum DOUBLE NOT NULL,
        dpk_max DOUBLE NOT NULL,
        PRIMARY KEY (hour_start, road_name)
    )""",
    """CREATE TABLE IF NOT EXISTS mart_cell_hourly (
        hour_start DATETIME NOT NULL,
        source VARCHAR(16) NOT NULL,
        h3_cell BIGINT UNSIGNED NOT NULL,
        n SMALLINT UNSIGNED NOT NULL,
        road_m_sum INT UNSIGNED NOT NULL,
        open_m_sum INT UNSIGNED NOT NULL,
        closed_m_sum INT UNSIGNED NOT NULL,
        jam_m_sum INT UNSIGNED NOT NULL,
        ratio_m_sum DOUBLE NOT NULL,
        PRIMARY KEY (hour_start, source, h3_cell)
    )""",
    """CREATE TABLE IF NOT EXISTS mart_incident_hourly (
        hour_start DATETIME NOT NULL PRIMARY KEY,
        batches SMALLINT UNSIGNED NOT NULL,
        incidents_sum INT UNSIGNED NOT NULL,
        serious_sum INT UNSIGNED NOT NULL,
        closure_sum INT UNSIGNED NOT NULL,
        delay_s_sum BIGINT UNSIGNED NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS mart_coverage_hourly (
        hour_start DATETIME NOT NULL,
        feed VARCHAR(32) NOT NULL,
        batches SMALLINT UNSIGNED NOT NULL,
        PRIMARY KEY (hour_start, feed)
    )""",
]

# ---------- View dễ đọc cho người phân tích ----------
VIEWS = {
    "v_road_hourly": f"""
        SELECT hour_start, DATE(hour_start) AS day, HOUR(hour_start) AS hour, road_name, api_source,
               n AS measurements, LEAST(n / {BATCHES_PER_HOUR}, 1) AS completeness,
               speed_sum / n AS avg_speed_kmh, free_flow_sum / n AS free_flow_kmh, ratio_sum / n AS speed_ratio,
               tpk_sum / n AS min_per_km, fpk_sum / n AS free_flow_min_per_km,
               dpk_sum / n AS delay_min_per_km, dpk_max AS max_delay_min_per_km
        FROM mart_road_hourly""",
    "v_cell_hourly": f"""
        SELECT hour_start, DATE(hour_start) AS day, HOUR(hour_start) AS hour, source, h3_cell,
               n AS measurements, LEAST(n / {BATCHES_PER_HOUR}, 1) AS completeness,
               road_m_sum / n / 1000 AS road_km,
               IF(open_m_sum > 0, ratio_m_sum / open_m_sum, NULL) AS speed_ratio,
               IF(open_m_sum > 0, jam_m_sum / open_m_sum, NULL) AS jam_share,
               IF(road_m_sum > 0, closed_m_sum / road_m_sum, 0) AS closed_share
        FROM mart_cell_hourly""",
    "v_incident_hourly": f"""
        SELECT hour_start, DATE(hour_start) AS day, HOUR(hour_start) AS hour,
               batches, LEAST(batches / {BATCHES_PER_HOUR}, 1) AS completeness,
               incidents_sum / batches AS avg_incidents, serious_sum / batches AS avg_serious,
               closure_sum / batches AS avg_closures, delay_s_sum / batches / 60 AS avg_total_delay_min
        FROM mart_incident_hourly""",
    "v_coverage_daily": f"""
        SELECT DATE(hour_start) AS day, feed, SUM(batches) AS batches,
               LEAST(SUM(batches) / {24 * BATCHES_PER_HOUR}, 1) AS completeness
        FROM mart_coverage_hourly GROUP BY DATE(hour_start), feed""",
}

# ---------- Cách tính mỗi mart từ bảng gốc, cho các giờ >= %(since)s ----------
REFRESH = {
    "mart_road_hourly": f"""
        INSERT INTO mart_road_hourly
        SELECT {HOUR}, road_name, MAX(api_source), COUNT(*),
               SUM(current_speed), SUM(free_flow_speed), SUM(LEAST(current_speed / free_flow_speed, 1)),
               SUM(60 / GREATEST(current_speed, {MIN_SPEED})), SUM(60 / free_flow_speed),
               SUM(GREATEST(60 / GREATEST(current_speed, {MIN_SPEED}) - 60 / free_flow_speed, 0)),
               MAX(GREATEST(60 / GREATEST(current_speed, {MIN_SPEED}) - 60 / free_flow_speed, 0))
        FROM fact_flow
        WHERE record_time >= %(since)s AND free_flow_speed > 0 AND road_name IS NOT NULL
        GROUP BY 1, road_name""",
    "mart_cell_hourly": f"""
        INSERT INTO mart_cell_hourly
        SELECT {HOUR}, source, h3_cell, COUNT(*), SUM(road_m), SUM(road_m - closed_m), SUM(closed_m),
               SUM(jam_m), SUM(COALESCE(speed_ratio, 0) * (road_m - closed_m))
        FROM fact_cell_flow
        WHERE record_time >= %(since)s
        GROUP BY 1, source, h3_cell""",
    "mart_incident_hourly": f"""
        INSERT INTO mart_incident_hourly
        SELECT {HOUR}, COUNT(DISTINCT record_time), COUNT(*),
               SUM(magnitude_of_delay >= {SERIOUS}), SUM(magnitude_of_delay = {CLOSURE}), SUM(COALESCE(delay, 0))
        FROM traffic_incidents
        WHERE record_time >= %(since)s
        GROUP BY 1""",
    "mart_coverage_hourly": f"""
        INSERT INTO mart_coverage_hourly
        SELECT h, feed, COUNT(DISTINCT record_time) FROM (
            SELECT {HOUR} AS h, CONCAT(api_source, '-flow') AS feed, record_time
              FROM fact_flow WHERE record_time >= %(since)s
            UNION ALL
            SELECT {HOUR}, CONCAT(source, '-tiles'), record_time FROM fact_cell_flow WHERE record_time >= %(since)s
            UNION ALL
            SELECT {HOUR}, 'incidents', record_time FROM traffic_incidents WHERE record_time >= %(since)s
        ) AS t
        GROUP BY h, feed""",
}


def ensure_marts(cur):
    """Tạo bảng mart và view (DDL tự commit trong MySQL: gọi trước khi bắt đầu transaction)."""
    for ddl in DDL:
        cur.execute(ddl)
    for name, sql in VIEWS.items():
        cur.execute(f"CREATE OR REPLACE VIEW {name} AS {sql}")


def refresh_start(latest_hour, lookback=LOOKBACK):
    """Giờ bắt đầu cần tính lại: None (mart trống) -> tính toàn bộ lịch sử."""
    return None if latest_hour is None else latest_hour - lookback


def run_marts():
    with db.connect() as (conn, cur):
        db.ensure_schema(cur)
        ensure_marts(cur)
        conn.commit()

        conn.start_transaction()
        result = {}
        for table, insert in REFRESH.items():
            cur.execute(f"SELECT MAX(hour_start) FROM {table}")
            since = refresh_start(cur.fetchone()[0])
            since = since or "1970-01-01"
            cur.execute(f"DELETE FROM {table} WHERE hour_start >= %s", (since,))
            cur.execute(insert, {"since": since})
            result[table] = (since, cur.rowcount)
    for table, (since, rows) in result.items():
        log.info("%s: tính lại từ %s, %d dòng", table, since, rows)
    return result


@dataclass(frozen=True)
class Dataset:
    """Một bộ dữ liệu cho người phân tích: view nguồn, độ chi tiết, mô tả từng cột (dashboard và docs dùng)."""
    key: str
    title: str
    view: str
    grain: str
    description: str
    columns: dict = field(default_factory=dict)


COMMON = {
    "hour_start": "Đầu giờ (giờ Việt Nam), ví dụ 2026-12-13 17:00 là khung 17:00–17:59",
    "day": "Ngày",
    "hour": "Giờ trong ngày (0–23)",
    "completeness": f"Độ phủ của giờ đó: số lần đo / {BATCHES_PER_HOUR} (1 = đủ). Lọc ≥ 0,5 khi so sánh",
}

DATASETS = [
    Dataset("road", "Tốc độ 17 tuyến theo giờ", "v_road_hourly", "1 dòng = 1 tuyến × 1 giờ",
            "Tốc độ, thời gian đi 1 km và phần chậm thêm so với lúc đường vắng của các tuyến trong roads.py.",
            {**COMMON, "road_name": "Tên tuyến", "api_source": "Nguồn: tomtom hoặc here",
             "measurements": "Số lần đo trong giờ (tối đa 6)",
             "avg_speed_kmh": "Tốc độ trung bình (km/h)", "free_flow_kmh": "Tốc độ lúc đường vắng (km/h)",
             "speed_ratio": "Tốc độ / tốc độ lúc vắng, trung bình các lần đo (0–1; < 0,5 là ùn tắc)",
             "min_per_km": "Số phút để đi 1 km", "free_flow_min_per_km": "Số phút đi 1 km lúc đường vắng",
             "delay_min_per_km": "Số phút chậm thêm mỗi km", "max_delay_min_per_km": "Lần đo tệ nhất trong giờ",
             "length_km": "Chiều dài đoạn đo (km, từ hình dạng đường mới nhất)",
             "delay_min": "Số phút chậm thêm khi đi hết đoạn đo = delay_min_per_km × length_km"}),
    Dataset("cell", "Lưới toàn nội thành theo giờ", "v_cell_hourly", "1 dòng = 1 ô H3 (~0,1 km²) × 1 giờ",
            "Mọi con đường trong khoảng Vành đai 3 (TomTom Vector Flow Tiles), gom theo ô lục giác H3 độ phân giải 9.",
            {**COMMON, "source": "Nguồn dữ liệu", "h3_cell": "Mã ô H3 dạng số (cột h3 là dạng chuỗi)",
             "h3": "Mã ô H3 dạng chuỗi, dùng được với thư viện h3 / kepler.gl",
             "lat": "Vĩ độ tâm ô", "lon": "Kinh độ tâm ô",
             "measurements": "Số lần đo trong giờ (tối đa 6)", "road_km": "Chiều dài đường có dữ liệu trong ô (km)",
             "speed_ratio": "Tốc độ / tốc độ lúc vắng, trung bình theo chiều dài đường không bị đóng",
             "jam_share": "Tỉ lệ chiều dài đường đang chạy dưới 50% tốc độ lúc vắng",
             "closed_share": "Tỉ lệ chiều dài đường đang bị đóng"}),
    Dataset("incident", "Sự cố toàn Hà Nội theo giờ", "v_incident_hourly", "1 dòng = 1 giờ",
            "Số sự cố TomTom đang diễn ra CÙNG LÚC (trung bình các lần lấy trong giờ). Không đếm số mã sự cố "
            "vì TomTom đổi mã liên tục.",
            {**COMMON, "batches": "Số lần lấy dữ liệu trong giờ (tối đa 6)",
             "avg_incidents": "Số sự cố đang diễn ra cùng lúc (trung bình)",
             "avg_serious": "Trong đó nghiêm trọng (mức 3–4)", "avg_closures": "Trong đó đóng đường (mức 4)",
             "avg_total_delay_min": "Tổng thời gian trễ TomTom ước tính của mọi sự cố đang diễn ra (phút)"}),
    Dataset("coverage", "Độ phủ dữ liệu theo ngày", "v_coverage_daily", "1 dòng = 1 nguồn × 1 ngày",
            "Mỗi nguồn thu được bao nhiêu lần trong ngày. Dùng để biết ngày nào đủ tin cậy để phân tích.",
            {"day": "Ngày", "feed": "Nguồn: tomtom-flow, here-flow, tomtom-tiles, incidents",
             "batches": f"Số lần thu được (tối đa {24 * BATCHES_PER_HOUR})",
             "completeness": "Độ phủ = batches / 144"}),
]
