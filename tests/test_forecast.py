import pandas as pd
import pytest

from analytics import forecast as fc
from analytics import metrics
from tests.conftest import hourly_row, make_hourly


def series(rows):
    """rows: (tuyến, "YYYY-MM-DD HH:00", phút chậm thêm)."""
    ts = pd.to_datetime([t for _, t, _ in rows])
    return pd.DataFrame({"road_name": [r for r, _, _ in rows], "ts": ts, "hour": ts.hour,
                         "weekend": ts.day_of_week >= 5, "y": [y for _, _, y in rows], "n": 6})


# Thứ 2 – thứ 4 (14–16/12/2026): tuyến A luôn chậm thêm 2 phút lúc 8h, 9h, 10h, 11h
USUAL = [("A", f"2026-12-{d} {h}:00", 2.0) for d in (14, 15, 16) for h in (8, 9, 10, 11)]


def test_hourly_series_from_hourly_table(lengths):
    h = metrics.with_km(make_hourly([hourly_row("A", "2026-12-13", 8, 30, 60)]), lengths)  # chủ nhật
    s = fc.hourly_series(h).iloc[0]
    assert (s.ts, s.hour, s.weekend, s.n) == (pd.Timestamp("2026-12-13 08:00"), 8, True, 6)
    assert s.y == pytest.approx(6)  # 6 km: 12 phút lúc đo, 6 phút lúc vắng


def test_expected_shrinks_few_samples_and_skips_unseen_hours():
    past = series([("A", "2026-12-14 08:00", 4.0), ("A", "2026-12-14 09:00", 2.0)])
    keys = pd.DataFrame({"road_name": ["A", "A"], "weekend": [False, False], "hour": [8, 23]})
    e = fc.expected(past, keys)
    # 1 mẫu = 4, kéo về TB tuyến = 3 với SHRINK = 2 ở cả hai cấp: (4 + 2·3)/3 = 10/3, rồi (4 + 2·10/3)/3
    assert e.loc[0, "expected"] == pytest.approx((4 + 2 * 10 / 3) / 3) and e.loc[0, "support"] == 1
    assert pd.isna(e.loc[1, "expected"])  # chưa từng có dữ liệu lúc 23h: không đoán bừa


def test_forecast_adds_decaying_anomaly_to_usual_level():
    s = series(USUAL + [("A", "2026-12-17 08:00", 6.0)])  # thứ 5 lúc 8h đang chậm hơn thường lệ 4 phút
    f = fc.forecast(s, pd.Timestamp("2026-12-17 08:40")).set_index("road_name")
    assert f.attrs["hours"][1] == pd.Timestamp("2026-12-17 09:00")
    usual = fc.expected(s, pd.DataFrame({"road_name": "A", "weekend": False, "hour": [8, 9, 11]}))["expected"]
    anomaly = 6.0 - usual[0]
    assert 2.0 < usual[1] < 2.5 and anomaly > 3  # lần đo bất thường chỉ kéo mức thường gặp lên chút ít
    assert f.loc["A", "now"] == 6.0
    assert f.loc["A", "pred_1"] == pytest.approx(usual[1] + fc.PHI * anomaly)
    assert f.loc["A", "pred_3"] == pytest.approx(usual[2] + fc.PHI ** 3 * anomaly)
    assert f.loc["A", "support_1"] == 3


def test_forecast_needs_enough_days_and_a_current_measurement():
    assert fc.forecast(series(USUAL[:8]), pd.Timestamp("2026-12-15 11:10")) is None   # mới 2 ngày
    assert fc.forecast(series(USUAL), pd.Timestamp("2026-12-17 08:10")) is None        # giờ này chưa đo


def test_backtest_beats_persistence_on_a_repeating_pattern():
    rows = [("A", f"2026-12-{d:02d} {h}:00", 6.0 if h == 9 else 1.0) for d in range(1, 6) for h in (8, 9, 10)]
    acc = fc.backtest(series(rows), horizons=(1,))
    assert acc.days == 5 and acc.cases[1] > 0
    assert acc.model[1] < acc.persist[1]
