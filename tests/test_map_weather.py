"""Dải thời tiết và lớp mưa trên tab Bản đồ (dashboard/tabs/traffic_map.py)."""
import pandas as pd

from dashboard.tabs import traffic_map as tm

NOW = pd.Timestamp("2026-12-18 13:00")


def rain_hours(wet):
    """{giờ (int, tính từ 13h): số khu vực mưa} cho 25 giờ tới, 15 khu vực."""
    idx = [NOW + pd.Timedelta(hours=k) for k in range(25)]
    return pd.DataFrame({"wet": [wet.get(k, 0) for k in range(25)], "areas": 15,
                         "max_mm": [0.3 if wet.get(k) else 0.0 for k in range(25)]}, index=idx)


def test_strip_adds_next_rain_when_next_hours_are_dry():
    hours, nxt = tm.strip_hours(NOW, rain_hours({8: 3, 9: 7}))          # mưa từ 21h
    assert nxt == pd.Timestamp("2026-12-18 21:00") and hours[-1] == nxt and len(hours) == tm.RAIN_HOURS + 1
    hours, nxt = tm.strip_hours(NOW, rain_hours({2: 4, 8: 3}))          # 15h đã mưa: không thêm
    assert nxt is None and len(hours) == tm.RAIN_HOURS
    assert tm.strip_hours(NOW, rain_hours({}))[1] is None


def test_rain_status_points_to_next_rain():
    r = rain_hours({8: 3})
    kind, text = tm.rain_status(NOW + pd.Timedelta(hours=2), r, pd.Timestamp("2026-12-18 21:00"))
    assert kind == "info" and "**không mưa**" in text and "khoảng **21h**" in text
    kind, text = tm.rain_status(pd.Timestamp("2026-12-18 21:00"), r, None)
    assert kind == "rain" and "**3/15 khu vực**" in text
    assert "Trong 24 giờ tới cũng chưa thấy mưa" in tm.rain_status(NOW, rain_hours({}), None)[1]


def test_strip_labels():
    w = pd.DataFrame({"temperature_c": [19.0], "precipitation_mm": [0.0], "weather_code": [3.0]}, index=[NOW])
    r = rain_hours({8: 3})
    assert tm.strip_label(NOW, w, NOW, r) == "Bây giờ ☁️ 19°C"
    nine = pd.Timestamp("2026-12-18 21:00")
    assert tm.strip_label(nine, w, NOW, r, nine) == "21h · mưa tới 💧"
    assert tm.strip_label(pd.Timestamp("2026-12-19 01:00"), w, NOW, r).startswith("01h ngày mai")
