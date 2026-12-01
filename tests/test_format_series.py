from datetime import timedelta

import pandas as pd

from analytics.series import average_series, break_gaps
from dashboard.format import fmt_min, fold, hour_with_delay, hours_text, vn_num


def test_vietnamese_numbers():
    assert vn_num(1234.56) == "1.234,6"
    assert vn_num(29.5, 0) == "30"
    assert fmt_min(float("nan")) == "—" and fmt_min(None) == "—"
    assert fmt_min(2.0, signed=True) == "+2,0" and fmt_min(0.0, signed=True) == "0,0"


def test_hours_text_merges_consecutive_hours():
    assert hours_text([0, 10, 11, 12, 20, 23, 22, 21]) == "0h, 10h–12h, 20h–23h"


def test_hour_with_delay():
    assert hour_with_delay(17, 15.06) == "17–18h (+15,1 phút)"
    assert hour_with_delay(float("nan"), float("nan")) == "—"


def test_search_ignores_accents():
    assert fold("Giải Phóng") == "giai phong" and fold("Đường Láng") == "duong lang"
    assert fold(None) == ""


def test_line_breaks_at_missing_data():
    t = pd.to_datetime(["2026-12-01 10:00", "2026-12-01 10:10", "2026-12-01 13:00"])
    df = pd.DataFrame({"road_name": "A", "t": t, "v": [1, 2, 3], "n": 1})
    out = break_gaps(df, timedelta(minutes=10))
    assert len(out) == 4 and out["v"].isna().sum() == 1  # một điểm trống chèn trước 13:00
    avg = average_series(out, "v", timedelta(minutes=10))
    assert avg["v"].isna().sum() == 1
