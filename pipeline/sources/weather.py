"""Thời tiết Hà Nội theo giờ từ Open-Meteo (https://open-meteo.com): miễn phí, không cần API key.

Một điểm ở trung tâm (roads.HANOI_CENTER) là đủ: mưa ở nội thành thường mưa cả vùng, và ô lưới của mô hình
thời tiết (~2–11 km) cũng lớn hơn khoảng cách giữa các tuyến. Giá trị quá khứ là số phân tích lại của mô hình
(không phải trạm đo), giá trị tương lai là dự báo; mỗi lần chạy ghi đè nên giờ đã qua dần thay bằng số cuối.
"""
from datetime import datetime

from pipeline.sources.base import get_json
from roads import HANOI_CENTER

URL = "https://api.open-meteo.com/v1/forecast"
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
