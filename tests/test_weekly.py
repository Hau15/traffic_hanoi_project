"""Báo cáo tuần: số liệu (analytics.weekly) và trình bày (pipeline.report), dữ liệu tự tạo."""
from datetime import date

import h3
import pandas as pd
import pytest

from analytics import weekly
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


def data(road, prev_road, coverage_days=7, cell_frame=None, inc=None, prev_inc=None):
    cov = pd.DataFrame({"day": pd.date_range(MON, periods=coverage_days), "feed": "tomtom-flow", "completeness": 1.0})
    return weekly.WeeklyData(
        start=MON, road=make_hourly(road), prev_road=make_hourly(prev_road),
        cells=cell_frame if cell_frame is not None else pd.DataFrame(),
        incidents=inc if inc is not None else pd.DataFrame(), prev_incidents=prev_inc if prev_inc is not None else
        pd.DataFrame(), coverage=cov, lengths=pd.Series({"A": 6.0, "B": 3.0}),
        paths=pd.DataFrame({"road_name": ["A"], "path": [[[105.85, 21.02], [105.86, 21.02]]]}))


def test_week_boundaries():
    assert weekly.week_start(date(2026, 12, 13)) == MON            # Chủ nhật -> thứ Hai cùng tuần
    assert weekly.last_complete_week(date(2026, 12, 14)) == MON    # sáng thứ Hai -> tuần vừa qua
    assert report.weeks_to_build("all", date(2026, 11, 25), date(2026, 12, 14)) == [
        date(2026, 11, 23), PREV, MON]
    assert report.weeks_to_build("2026-12-10", None, date(2026, 12, 14)) == [MON]


def test_peak_delay_and_fair_comparison_on_common_hours():
    # Tuần này: A chậm (20 km/h, bình thường 40) lúc 8h và 17h; tuần trước chỉ có 8h, nhanh hơn (30 km/h)
    road = [hourly_row("A", "2026-12-08", 8, 20, 40), hourly_row("A", "2026-12-08", 17, 20, 40),
            hourly_row("B", "2026-12-08", 8, 40, 40), hourly_row("A", "2026-12-08", 12, 40, 40, n=2)]  # n=2: bỏ
    prev = [hourly_row("A", "2026-12-01", 8, 30, 40)]
    r = weekly.build(data(road, prev, coverage_days=3))
    a = r.roads.set_index("road_name").loc["A"]
    assert a["peak_delay"] == pytest.approx(6 * (60 / 20 - 60 / 40))          # 9 phút trên 6 km
    assert a["change"] == pytest.approx(9 - 6 * (60 / 30 - 60 / 40))          # chỉ so lúc 8h: 9 - 3
    assert r.roads["road_name"].iloc[0] == "A" and r.worst_hour[0] in (8, 17)
    assert r.common_peak_hours == [8] and r.good_days == 3 and not r.reliable
    assert 12 not in set(r.roads.columns)  # giờ thiếu dữ liệu không làm hỏng bảng


def test_hotspots_rank_by_jam_share_and_name_nearby_road():
    near = h3.str_to_int(h3.latlng_to_cell(21.0201, 105.855, 9))
    far = h3.str_to_int(h3.latlng_to_cell(21.08, 105.78, 9))
    spots = weekly.hotspots(pd.concat([cells(MON, near, 400), cells(MON, far, 100)]),
                            data([], []).paths)
    assert spots["h3"].tolist() == [h3.int_to_str(near), h3.int_to_str(far)]
    assert spots["jam_share"].iloc[0] == pytest.approx(0.4)
    assert spots["near_road"].iloc[0] == "A" and pd.isna(spots["near_road"].iloc[1])


def test_incidents_are_concurrent_counts_compared_on_common_hours():
    inc = pd.concat([incidents("2026-12-08", [8], 100), incidents("2026-12-08", [3], 10)])
    s = weekly.incident_stats(inc, incidents("2026-12-01", [8], 80))
    assert s["avg"] == pytest.approx(55) and s["peak_hour"] == 8 and s["change"] == pytest.approx(20)


def test_render_marks_unreliable_weeks_and_lists_every_road():
    road = [hourly_row("A", "2026-12-08", 8, 20, 40), hourly_row("B", "2026-12-08", 17, 30, 40)]
    md = report.render(weekly.build(data(road, [], coverage_days=2, inc=incidents("2026-12-08", [8], 50))),
                       pd.Timestamp("2026-12-14 07:00"))
    assert md.startswith("# Giao thông Hà Nội · tuần 50/2026 (07/12 – 13/12/2026)")
    assert "2/7 ngày" in md and "chỉ nên xem như tham khảo" in md
    assert "| 1 | A | 9,0 phút | — |" in md and "| 2 | B |" in md
    assert "| TomTom · 12 tuyến | 100% | 100% | 0% |" in md
    assert "Chưa có dữ liệu lưới" in md


def test_empty_week_still_renders():
    md = report.render(weekly.build(data([], [], coverage_days=0)), pd.Timestamp("2026-12-14 07:00"))
    assert "0/7 ngày" in md and "không có dữ liệu đủ tin cậy" in md
