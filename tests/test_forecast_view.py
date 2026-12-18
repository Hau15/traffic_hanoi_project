"""Cách trình bày bảng "Dự báo 3 giờ tới" (dashboard/tabs/forecast.py): mức màu, chữ trong ô, câu tóm tắt."""
import pandas as pd

from dashboard.tabs import forecast as view

HOURS = {1: pd.Timestamp("2026-12-18 16:00"), 2: pd.Timestamp("2026-12-18 17:00"), 3: pd.Timestamp("2026-12-18 18:00")}


def frame(rows):
    """rows: (tuyến, bây giờ, dự báo 16h, 17h, 18h); đủ dữ liệu cũ trừ khi dự báo là NaN."""
    f = pd.DataFrame(rows, columns=["road_name", "now", "pred_1", "pred_2", "pred_3"])
    for k in HOURS:
        f[f"support_{k}"] = 5
    return f


def test_levels_and_cell_text():
    assert [view.level(x)[0] for x in (0.2, 1.5, 3.0, 7.0, float("nan"))] == [
        "Thông thoáng", "Hơi chậm", "Chậm", "Rất chậm", "Chưa đủ dữ liệu"]
    assert view.minutes_text(0.3) == "< 1 phút" and view.minutes_text(4.4) == "+4 phút"
    # màu theo số hiện trong ô: 2,96 và 3,02 đều hiện "+3 phút" nên cùng mức "Chậm"
    assert view.level(2.96) == view.level(3.02) and view.minutes_text(2.96) == view.minutes_text(3.02)
    assert view.minutes_text(2.0, rough=True) == "~+2 phút" and view.minutes_text(float("nan")) == "chưa đủ dữ liệu"


def test_trend_compares_last_hour_as_shown():
    assert view.trend(2.0, 5.0) == "↗ Đông hơn" and view.trend(4.0, 2.0) == "↘ Vắng hơn"
    assert view.trend(7.6, 7.6) == "→ Như bây giờ"           # +8 -> +8 dù các giờ giữa thấp hơn
    assert view.trend(2.4, 2.6) == "↗ Đông hơn"             # hiện +2 -> +3: chữ khớp với số
    assert view.trend(0.4, 0.9) == "→ Như bây giờ"          # cùng "< 1 phút"
    assert view.trend(2.0, float("nan")) == "—"


def test_outlook_names_worst_spots_and_rain():
    f = frame([("Tây Sơn", 4.0, 6.0, 9.2, 8.0), ("Minh Khai", 2.0, 3.5, 4.0, 3.0), ("Láng", 0.5, 0.5, 0.6, 0.4)])
    lines = view.outlook(f, HOURS, [HOURS[2]])
    assert "**đông dần lên**" in lines[0]
    assert lines[1] == "Nên tránh: **Tây Sơn** lúc 17h (+9 phút), **Minh Khai** lúc 17h (+4 phút)."
    assert lines[2].startswith("🌧 Dự báo có mưa lúc 17h")


def test_outlook_when_nothing_is_slow():
    lines = view.outlook(frame([("Láng", 0.5, 0.4, 0.3, 0.2)]), HOURS)
    assert "**gần như bây giờ**" in lines[0] and lines[1].startswith("Chưa thấy tuyến nào")


def test_table_frame_marks_rough_and_unknown_cells():
    f = frame([("Láng", 0.5, 2.0, float("nan"), 7.0)])
    f.loc[0, "support_1"] = 1
    text, css = view.table_frame(f, HOURS)
    assert text.iloc[0].tolist() == ["Láng", "< 1 phút", "~+2 phút", "chưa đủ dữ liệu", "+7 phút", "↗ Đông hơn"]
    assert "#ffc9c9" in css.loc[0, "h3"] and "#f1f3f5" in css.loc[0, "h2"]
