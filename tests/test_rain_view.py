"""Mục "Mưa ảnh hưởng thế nào tới từng tuyến?" của tab Lịch sử: câu kết luận, chữ trong bảng, độ tin cậy."""
import pandas as pd

from analytics import weather as wx
from dashboard.tabs import history as view


def table(rows):
    """rows: (tuyến, chênh khi mưa, số giờ mưa)."""
    return pd.DataFrame(rows, columns=["road_name", "raw", "wet_hours"])


def test_verdict_words():
    assert view.rain_verdict(1.1)[0] == "Chậm hơn 1,1 phút"
    assert view.rain_verdict(-0.6)[0] == "Nhanh hơn 0,6 phút"
    assert view.rain_verdict(0.2)[0] == "Gần như không đổi" and view.rain_verdict(-0.4)[0] == "Gần như không đổi"
    assert view.rain_verdict(float("nan"))[0] == "Chưa có giờ mưa"


def test_trust_by_wet_hours():
    assert view.rain_trust(2)[0] == "Rất ít dữ liệu (2 giờ mưa)"
    assert view.rain_trust(11)[0] == "Ít dữ liệu (11 giờ mưa)"
    assert view.rain_trust(25)[0] == "Khá (25 giờ mưa)"


def test_summary_names_worst_roads_and_warns_when_few_days():
    t = table([("Vành Đai 3", 1.1, 11), ("Nguyễn Trãi", 0.8, 11), ("Láng", 0.1, 11), ("Cầu Nhật Tân", -0.3, 4)])
    lines = view.rain_summary(t, 4, pd.Timestamp("2026-11-06"))
    assert lines[0].startswith("Trong **11 giờ mưa** (4 ngày, từ 06/11)")
    # trung bình có trọng số giờ mưa: (1,1·11 + 0,8·11 + 0,1·11 − 0,3·4) / 37 ≈ 0,56
    assert "**chậm hơn** bình thường trung bình khoảng **0,6 phút**" in lines[0]
    assert lines[1] == ("Bị ảnh hưởng nhiều nhất: **Vành Đai 3** (chậm hơn 1,1 phút), "
                        "**Nguyễn Trãi** (chậm hơn 0,8 phút).")
    assert lines[2].startswith(f"⚠️ Mới có 4 ngày mưa, cần khoảng {wx.MIN_WET_DAYS} ngày")


def test_summary_when_rain_barely_matters():
    lines = view.rain_summary(table([("Láng", 0.1, 30)]), wx.MIN_WET_DAYS, pd.Timestamp("2026-11-06"))
    assert "**gần như không chậm thêm**" in lines[0] and len(lines) == 1
