"""Báo cáo ngày / tuần: số liệu (analytics.report) và trình bày (pipeline.report), dữ liệu tự tạo."""
from datetime import date

import h3
import pandas as pd
import pytest

from analytics import report as stats
from pipeline import report
from tests.conftest import hourly_row, make_hourly

MON = date(2026, 12, 7)
PREV = date(2026, 11, 30)


def incidents(day, hours, per_batch, batches=6):
    return pd.DataFrame([{"day": pd.Timestamp(day), "hour": h, "batches": batches, "incidents_sum": per_batch * batches,
                          "serious_sum": batches, "closure_sum": 0} for h in hours])


def cells(day, cell, jam_m, hours=(7, 8, 17)):
    """Ô có 1 km đường (mỗi lần đo), trong đó jam_m mét kẹt; 6 lần đo mỗi giờ."""
    return pd.DataFrame([{"day": pd.Timestamp(day), "hour": h, "h3_cell": cell, "n": 6, "road_m_sum": 6000,
                          "open_m_sum": 6000, "jam_m_sum": jam_m * 6, "ratio_m_sum": 0.5 * 6000} for h in hours])


def data(road, prev_road, coverage_days=7, cell_frame=None, inc=None, prev_inc=None, kind=stats.WEEK, start=MON,
         completeness=1.0):
    cov = pd.DataFrame({"day": pd.date_range(start, periods=coverage_days), "feed": "tomtom-flow",
                        "completeness": completeness})
    return stats.ReportData(
        kind=kind, start=start, road=make_hourly(road), prev_road=make_hourly(prev_road),
        cells=cell_frame if cell_frame is not None else pd.DataFrame(),
        incidents=inc if inc is not None else pd.DataFrame(), prev_incidents=prev_inc if prev_inc is not None else
        pd.DataFrame(), coverage=cov, lengths=pd.Series({"A": 6.0, "B": 3.0}),
        paths=pd.DataFrame({"road_name": ["A"], "path": [[[105.85, 21.02], [105.86, 21.02]]]}))


def test_period_boundaries():
    assert stats.week_start(date(2026, 12, 13)) == MON                          # Chủ nhật -> thứ Hai cùng tuần
    assert stats.last_complete(stats.WEEK, date(2026, 12, 14)) == MON          # sáng thứ Hai -> tuần vừa qua
    assert stats.last_complete(stats.DAY, date(2026, 12, 14)) == date(2026, 12, 13)


def test_periods_to_build_fills_gaps_and_refreshes_latest():
    days = {date(2026, 11, 25), date(2026, 12, 8), date(2026, 12, 13), date(2026, 12, 14)}  # 14/12 = hôm nay
    existing = {("day", date(2026, 11, 25)), ("day", date(2026, 12, 13)), ("week", date(2026, 11, 23))}
    today = date(2026, 12, 14)
    # Tự động: kỳ chưa có báo cáo (08/12) + luôn làm mới kỳ gần nhất (13/12, tuần 07/12); bỏ hôm nay (chưa hết)
    assert report.periods_to_build(None, days, existing, today) == [
        ("day", date(2026, 12, 8)), ("day", date(2026, 12, 13)), ("week", MON)]
    assert report.periods_to_build("all", days, existing, today) == [
        ("day", date(2026, 11, 25)), ("day", date(2026, 12, 8)), ("day", date(2026, 12, 13)),
        ("week", date(2026, 11, 23)), ("week", MON)]
    assert report.periods_to_build("2026-12-10", days, existing, today) == [("day", date(2026, 12, 10)),
                                                                            ("week", MON)]


def test_peak_delay_and_fair_comparison_on_common_hours():
    # Tuần này: A chậm (20 km/h, bình thường 40) lúc 8h và 17h; tuần trước chỉ có 8h, nhanh hơn (30 km/h)
    road = [hourly_row("A", "2026-12-08", 8, 20, 40), hourly_row("A", "2026-12-08", 17, 20, 40),
            hourly_row("B", "2026-12-08", 8, 40, 40), hourly_row("A", "2026-12-08", 12, 40, 40, n=2)]  # n=2: bỏ
    prev = [hourly_row("A", "2026-12-01", 8, 30, 40)]
    r = stats.build(data(road, prev, coverage_days=3))
    a = r.roads.set_index("road_name").loc["A"]
    assert a["peak_delay"] == pytest.approx(6 * (60 / 20 - 60 / 40))          # 9 phút trên 6 km
    assert a["change"] == pytest.approx(9 - 6 * (60 / 30 - 60 / 40))          # chỉ so lúc 8h: 9 - 3
    assert r.roads["road_name"].iloc[0] == "A" and r.worst_hour[0] in (8, 17)
    assert r.common_peak_hours == [8] and r.good_days == 3 and not r.reliable
    assert 12 not in set(r.roads.columns)  # giờ thiếu dữ liệu không làm hỏng bảng


def test_hotspots_rank_by_jam_share_and_name_nearby_road():
    near = h3.str_to_int(h3.latlng_to_cell(21.0201, 105.855, 9))
    far = h3.str_to_int(h3.latlng_to_cell(21.08, 105.78, 9))
    spots = stats.hotspots(pd.concat([cells(MON, near, 400), cells(MON, far, 100)]),
                            data([], []).paths)
    assert spots["h3"].tolist() == [h3.int_to_str(near), h3.int_to_str(far)]
    assert spots["jam_share"].iloc[0] == pytest.approx(0.4)
    assert spots["near_road"].iloc[0] == "A" and pd.isna(spots["near_road"].iloc[1])


def test_incidents_are_concurrent_counts_compared_on_common_hours():
    inc = pd.concat([incidents("2026-12-08", [8], 100), incidents("2026-12-08", [3], 10)])
    s = stats.incident_stats(inc, incidents("2026-12-01", [8], 80))
    assert s["avg"] == pytest.approx(55) and s["peak_hour"] == 8 and s["change"] == pytest.approx(20)


def test_render_marks_unreliable_weeks_and_lists_every_road():
    road = [hourly_row("A", "2026-12-08", 8, 20, 40), hourly_row("B", "2026-12-08", 17, 30, 40)]
    md = report.render(stats.build(data(road, [], coverage_days=2, inc=incidents("2026-12-08", [8], 50))),
                       pd.Timestamp("2026-12-14 07:00"))
    assert md.startswith("# Giao thông Hà Nội · tuần 50/2026 (07/12 – 13/12/2026)")
    assert "2/7 ngày" in md and "chỉ nên xem như tham khảo" in md
    assert "| 1 | A | 9,0 phút | — |" in md and "| 2 | B |" in md
    assert "| TomTom · 12 tuyến | 100% | 100% | 0% |" in md
    assert "Chưa có dữ liệu lưới" in md


def test_empty_week_still_renders():
    md = report.render(stats.build(data([], [], coverage_days=0)), pd.Timestamp("2026-12-14 07:00"))
    assert "0/7 ngày" in md and "không có dữ liệu đủ tin cậy" in md


def test_daily_report_compares_same_weekday_and_shows_hours():
    tue, prev_tue = date(2026, 12, 8), "2026-12-01"
    road = [hourly_row("A", "2026-12-08", 8, 20, 40), hourly_row("A", "2026-12-08", 17, 30, 40)]
    prev = [hourly_row("A", prev_tue, 8, 30, 40)]
    r = stats.build(data(road, prev, coverage_days=1, kind=stats.DAY, start=tue, completeness=0.8,
                         inc=incidents("2026-12-08", [8], 40)))
    assert r.end == tue and r.prev_start == date(2026, 12, 1) and r.reliable          # 80% >= 75%
    assert r.hourly.index.tolist() == [8, 17] and r.hourly.loc[8, "incidents"] == pytest.approx(40)
    assert r.roads.set_index("road_name").loc["A", "change"] == pytest.approx(9 - 3)  # chỉ so giờ 8 chung
    md = report.render(r, pd.Timestamp("2026-12-09 00:20"))
    assert md.startswith("# Giao thông Hà Nội · Thứ 3 08/12/2026")
    assert "## Diễn biến trong ngày" in md and "| **08–09h** | 9,0 phút ████████████ |" in md
    assert "So với thứ 3 tuần trước (01/12)" in md and "| TomTom · 12 tuyến | 80% |" in md
    assert "chỉ nên xem như tham khảo" not in md


def test_daily_report_with_little_data_is_marked():
    r = stats.build(data([hourly_row("A", "2026-12-08", 8, 20, 40)], [], coverage_days=1, kind=stats.DAY,
                         start=date(2026, 12, 8), completeness=0.3))
    assert not r.reliable and "chỉ nên xem như tham khảo" in report.render(r, pd.Timestamp("2026-12-09"))


def test_hourly_profile_with_incidents_but_no_speed_hours():
    r = stats.build(data([], [], coverage_days=1, kind=stats.DAY, start=date(2026, 12, 8),
                         inc=incidents("2026-12-08", [3, 4], 10)))
    assert r.hourly["delay"].isna().all() and r.hourly.index.tolist() == [3, 4] and r.worst_hour is None
    assert "Không có giờ nào đủ dữ liệu tốc độ" in report.render(r, pd.Timestamp("2026-12-09"))


def test_daily_report_names_holiday_and_rain():
    new_year = date(2027, 1, 1)  # Tết Dương lịch
    d = data([hourly_row("A", "2027-01-01", 8, 20, 40)], [], coverage_days=1, kind=stats.DAY, start=new_year)
    d.weather = pd.DataFrame({"day": pd.Timestamp("2027-01-01"), "hour": [7, 8, 9],
                              "precipitation_mm": [0.0, 1.5, 5.0], "temperature_c": [14.0, 15.0, 17.0]})
    r = stats.build(d)
    md = report.render(r, pd.Timestamp("2027-01-02 00:20"))
    assert md.startswith("# Giao thông Hà Nội · Thứ 6 01/01/2027 (Tết Dương lịch)")
    assert "- Ngày lễ: **Tết Dương lịch (01/01)**" in md
    assert "mưa **2 giờ** (tổng 6,5 mm, 1 giờ cao điểm có mưa, 1 giờ mưa to), nhiệt độ 14–17°C" in md
    assert "| **08–09h** | 9,0 phút ████████████ | — | 1,5 mm |" in md


def test_report_warns_when_comparison_day_was_holiday():
    d = data([hourly_row("A", "2027-01-08", 8, 20, 40)], [], coverage_days=1, kind=stats.DAY,
             start=date(2027, 1, 8))  # thứ 6 tuần trước là 1/1
    assert "có ngày lễ (Tết Dương lịch (01/01))" in report.render(stats.build(d), pd.Timestamp("2027-01-09"))
