"""Thời tiết: giờ mưa, ảnh hưởng của mưa, job weather và phần thời tiết trong báo cáo / dự báo."""
from datetime import datetime

import pandas as pd
import pytest

from analytics import forecast as fc
from analytics import weather as wx
from pipeline import weather as job


def rain(values):
    """{"YYYY-MM-DD HH:00": mm} -> Series lượng mưa theo giờ."""
    return pd.Series(list(values.values()), index=pd.to_datetime(list(values)), dtype=float)


def test_wet_flags_floor_to_hour_and_treat_missing_as_dry():
    r = rain({"2026-12-14 08:00": 1.2, "2026-12-14 09:00": 0.2})
    ts = pd.to_datetime(["2026-12-14 08:40", "2026-12-14 09:00", "2026-12-14 10:00"])
    assert wx.wet_flags(r, ts).tolist() == [True, False, False]
    assert wx.wet_flags(None, ts).tolist() == [False, False, False]


def test_rain_effect_shrinks_toward_zero_with_few_wet_hours():
    # Tuyến A: 2 giờ mưa chậm hơn bình thường 3 phút, giờ khô lệch 0 -> 2 × 3 / (2 + RAIN_SHRINK)
    anom = pd.DataFrame({"road_name": ["A"] * 4, "anom": [3.0, 3.0, 0.0, 0.0]})
    wet = [True, True, False, False]
    assert wx.rain_effect(anom, wet)["A"] == pytest.approx(6 / (2 + wx.RAIN_SHRINK))
    t = wx.rain_table(anom, wet).iloc[0]
    assert (t.wet_hours, t.dry_hours, t.raw) == (2, 2, pytest.approx(3.0))


def test_describe():
    assert wx.describe(3, 0.0) == "nhiều mây"
    assert wx.describe(63, 2.14) == "mưa vừa (2,1 mm)"
    assert wx.describe(float("nan"), 0.6) == "mưa (0,6 mm)"


def test_days_to_fetch():
    now = datetime(2026, 12, 18, 12)
    assert job.days_to_fetch(None, now) == 92                          # bảng rỗng: lấy hết 92 ngày
    assert job.days_to_fetch(datetime(2026, 12, 18, 11), now) == 2     # chạy đều: 2 ngày
    assert job.days_to_fetch(datetime(2026, 12, 10, 11), now) == 9     # máy tắt 8 ngày: lấp lại


def series(days, y_rain, y_dry=1.0, hours=(8, 9, 10)):
    """Tuyến A các ngày `days` (thứ 2–6): giờ 9h luôn có mưa 2 mm và chậm y_rain phút, giờ khác khô, y_dry phút."""
    ts = [pd.Timestamp(d) + pd.Timedelta(hours=h) for d in days for h in hours]
    s = pd.DataFrame({"road_name": "A", "ts": ts, "hour": [t.hour for t in ts], "day_off": False,
                      "y": [y_rain if t.hour == 9 else y_dry for t in ts], "n": 6})
    return s, pd.Series([2.0 if t.hour == 9 else 0.0 for t in ts], index=pd.DatetimeIndex(ts))


def test_rain_term_only_after_enough_wet_days():
    days = pd.bdate_range("2026-11-02", periods=wx.MIN_WET_DAYS)
    s, r = series(days[:-1], y_rain=4.0)          # mới MIN_WET_DAYS - 1 ngày mưa: chưa tính mưa
    assert fc.rain_effects(s, r).empty
    s, r = series(days, y_rain=4.0)
    assert fc.rain_effects(s, r)["A"] > 0


def test_forecast_adds_rain_effect_only_for_rainy_hours():
    # Giờ 9h: ngày khô chậm 1 phút, ngày mưa chậm 4 phút -> mưa làm chậm thêm. Dự báo đứng lúc 8h30 hôm sau.
    days = pd.bdate_range("2026-11-02", periods=2 * wx.MIN_WET_DAYS)
    s, r = series(days, y_rain=4.0)
    dry_days = days[::2]
    dry9 = s["ts"].dt.normalize().isin(dry_days) & (s["hour"] == 9)
    s.loc[dry9, "y"] = 1.0
    r.loc[s.loc[dry9, "ts"].values] = 0.0
    nxt = pd.Timestamp("2026-12-01")              # thứ 3, sau mọi ngày trong `days`
    s = pd.concat([s, pd.DataFrame({"road_name": ["A"], "ts": [nxt + pd.Timedelta(hours=8)], "hour": [8],
                                    "day_off": [False], "y": [1.0], "n": [6]})], ignore_index=True)
    now = nxt + pd.Timedelta(hours=8, minutes=30)
    wet_9h = pd.concat([r, pd.Series([2.0, 0.0], index=[nxt + pd.Timedelta(hours=9), nxt + pd.Timedelta(hours=10)])])
    with_rain, plain = fc.forecast(s, now, rain=wet_9h), fc.forecast(s, now)
    assert with_rain["wet_1"].iloc[0] and not with_rain["wet_2"].iloc[0]   # 9h mưa, 10h khô
    assert with_rain["pred_1"].iloc[0] > plain["pred_1"].iloc[0] + 0.5      # giờ mưa: dự báo chậm hơn
    assert with_rain["pred_2"].iloc[0] == pytest.approx(plain["pred_2"].iloc[0])  # giờ khô: như cũ
