"""Thời tiết Hà Nội theo giờ từ Open-Meteo (https://open-meteo.com): miễn phí, không cần API key.

Một điểm ở trung tâm (roads.HANOI_CENTER) là đủ: mưa ở nội thành thường mưa cả vùng, và ô lưới của mô hình
thời tiết (~2–11 km) cũng lớn hơn khoảng cách giữa các tuyến. Giá trị quá khứ là số phân tích lại của mô hình
(không phải trạm đo), giá trị tương lai là dự báo; mỗi lần chạy ghi đè nên giờ đã qua dần thay bằng số cuối.
"""
from datetime import datetime

from pipeline.sources.base import get_json
from roads import HANOI_CENTER

URL = "https://api.open-meteo.com/v1/forecast"
# Mưa theo khu vực cho lớp "Mưa dự báo" trên bản đồ: vùng rộng hơn khoảng Vành đai 3 một chút. Mô hình thời tiết
# chia ô ~8 × 9 km (xếp so le), nên vùng này chỉ có khoảng 15 ô. Lần đầu dò các ô bằng lưới điểm cách nhau
# DISCOVERY_STEP độ (Open-Meteo trả về tọa độ ô gần nhất của mỗi điểm); các lần sau chỉ hỏi đúng các ô đó.
AREA_BBOX = (105.70, 20.92, 105.96, 21.12)   # (tây, nam, đông, bắc)
DISCOVERY_STEP = 0.02
MAX_PAST_DAYS = 92   # giới hạn của API dự báo; xa hơn phải dùng API lưu trữ (archive-api.open-meteo.com)
FIELDS = {           # tên cột trong bảng weather_hourly -> biến của Open-Meteo
    "temperature_c": "temperature_2m",
    "precipitation_mm": "precipitation",
    "weather_code": "weather_code",
    "cloud_cover_pct": "cloud_cover",
    "humidity_pct": "relative_humidity_2m",
    "wind_kmh": "wind_speed_10m",
}


def fetch_hourly(past_days, forecast_days=2):
    """[(hour_start, {cột: giá trị})] từ `past_days` ngày trước đến hết `forecast_days` ngày (tính cả hôm nay)."""
    lat, lon = HANOI_CENTER
    body = get_json(URL, {
        "latitude": lat, "longitude": lon, "timezone": "Asia/Ho_Chi_Minh",
        "past_days": min(past_days, MAX_PAST_DAYS), "forecast_days": forecast_days,
        "hourly": ",".join(FIELDS.values()),
    })
    hourly = body["hourly"]
    rows = []
    for i, t in enumerate(hourly["time"]):
        values = {col: hourly[var][i] for col, var in FIELDS.items()}
        if values["precipitation_mm"] is not None:  # giờ mà mô hình chưa có số thì bỏ
            rows.append((datetime.fromisoformat(t), values))
    return rows


def discovery_points(bbox=AREA_BBOX, step=DISCOVERY_STEP):
    """Lưới điểm phủ `bbox` để tìm các ô của mô hình thời tiết (chỉ dùng khi chưa biết ô nào)."""
    west, south, east, north = bbox
    lats = [round(south + step * i, 4) for i in range(int(round((north - south) / step)) + 1)]
    lons = [round(west + step * j, 4) for j in range(int(round((east - west) / step)) + 1)]
    return [(lat, lon) for lat in lats for lon in lons]


def fetch_areas(points, past_days=1, forecast_days=2):
    """Lượng mưa theo giờ cho nhiều điểm trong một lần gọi -> {(vĩ độ ô, kinh độ ô): [(hour_start, mm)]}.

    Nhiều điểm rơi vào cùng một ô thì chỉ giữ một: khóa là tọa độ ô mà Open-Meteo trả về.
    """
    body = get_json(URL, {
        "latitude": ",".join(f"{lat}" for lat, _ in points),
        "longitude": ",".join(f"{lon}" for _, lon in points),
        "timezone": "Asia/Ho_Chi_Minh", "past_days": min(past_days, MAX_PAST_DAYS),
        "forecast_days": forecast_days, "hourly": "precipitation",
    })
    out = {}
    for loc in body if isinstance(body, list) else [body]:
        key = (round(loc["latitude"], 5), round(loc["longitude"], 5))
        if key in out:
            continue
        hourly = loc["hourly"]
        out[key] = [(datetime.fromisoformat(t), mm) for t, mm in zip(hourly["time"], hourly["precipitation"])
                    if mm is not None]
    return out
