"""Dự báo số phút chậm thêm của từng tuyến cho vài giờ tới.

Mô hình (đơn giản, giải thích được, thử lại trên dữ liệu cũ bằng `backtest`):

    dự báo(giờ t+k) = mức thường gặp(tuyến, loại ngày, giờ t+k) + PHI^k × độ lệch lúc này
                      + ảnh hưởng của mưa(tuyến) nếu giờ t+k có mưa (theo dự báo thời tiết)

- Mức thường gặp: trung bình các giờ cùng tuyến, cùng giờ trong ngày, cùng loại ngày (ngày đi làm / ngày
  nghỉ = cuối tuần hoặc ngày lễ, xem analytics/holidays.py) trong quá khứ. Ít mẫu thì "kéo" về trung bình
  của giờ đó mọi loại ngày, rồi về trung bình cả tuyến (mỗi cấp coi như có SHRINK mẫu), để vài lần đo lẻ
  không làm dự báo nhảy lung tung.
- Độ lệch lúc này: giờ hiện tại đang chậm hơn (hay nhanh hơn) mức thường gặp bao nhiêu. Tắc bất thường
  thường kéo dài thêm một lúc rồi tan dần, nên độ lệch được nhân PHI mỗi giờ. Phần lệch do mưa lúc này
  được tách ra (mưa có tạnh hay không đã có dự báo thời tiết lo).
- Ảnh hưởng của mưa: các giờ mưa trong quá khứ chậm hơn mức thường gặp bao nhiêu so với giờ khô, kéo về 0
  khi mới có ít giờ mưa (analytics/weather.py). Chỉ bật khi quá khứ có đủ wx.MIN_WET_DAYS ngày mưa; không
  truyền `rain` thì bỏ qua phần này.

Dữ liệu vào là chuỗi theo giờ (`hourly_series`): mỗi dòng một (tuyến, giờ) với y = phút chậm thêm TB.
"""
from dataclasses import dataclass

import pandas as pd

from analytics import holidays
from analytics import weather as wx

PHI = 0.75          # độ lệch còn lại sau mỗi giờ (chọn theo backtest: 0,7–0,85 cho sai số thấp nhất)
SHRINK = 2.0        # số "mẫu ảo" kéo mức thường gặp về cấp chung hơn khi ít dữ liệu
HORIZONS = (1, 2, 3)
MIN_DAYS = 3        # cần ít nhất ngần này ngày có dữ liệu mới dự báo / mới chấm điểm


def hourly_series(h):
    """Bảng gộp theo giờ đã gắn độ dài (analytics.metrics.with_km) -> road_name, ts, hour, day_off, y, n."""
    s = pd.DataFrame({
        "road_name": h["road_name"].values,
        "ts": (h["day"] + pd.to_timedelta(h["hour"], unit="h")).values,
        "hour": h["hour"].astype(int).values,
        "day_off": h["day_off"].astype(bool).values,
        "y": (h["delay_sum"] / h["n"]).astype(float).values,
        "n": h["n"].astype(int).values,
    })
    return s.sort_values(["ts", "road_name"]).reset_index(drop=True)


def expected(past, keys):
    """Mức thường gặp cho từng dòng của `keys` (road_name, day_off, hour) theo dữ liệu `past`.

    Trả về DataFrame cùng index với keys: expected (NaN nếu tuyến chưa từng có dữ liệu ở giờ đó, vì lấy
    trung bình ban ngày cho nửa đêm thì sai), support (số giờ cùng tuyến, cùng giờ, cùng loại ngày đã có).
    """
    road = past.groupby("road_name")["y"].mean().rename("m1")
    by_hour = past.groupby(["road_name", "hour"])["y"].agg(s2="sum", c2="count")
    by_type = past.groupby(["road_name", "day_off", "hour"])["y"].agg(s3="sum", c3="count")
    k = (keys[["road_name", "day_off", "hour"]].reset_index()
         .merge(road, left_on="road_name", right_index=True, how="left")
         .merge(by_hour, left_on=["road_name", "hour"], right_index=True, how="left")
         .merge(by_type, left_on=["road_name", "day_off", "hour"], right_index=True, how="left")
         .fillna({"s2": 0.0, "c2": 0, "s3": 0.0, "c3": 0}))
    level = (k["s2"] + SHRINK * k["m1"]) / (k["c2"] + SHRINK)
    level = (k["s3"] + SHRINK * level) / (k["c3"] + SHRINK)
    out = pd.DataFrame({"expected": level.where(k["c2"] > 0), "support": k["c3"].astype(int)})
    out.index = k["index"].values
    return out.reindex(keys.index)


def _targets(origin, horizons):
    """Các dòng (road_name, ts, day_off, hour, k) cần dự báo từ các dòng gốc `origin` (road_name, ts, y)."""
    parts = []
    for k in horizons:
        t = origin["ts"] + pd.Timedelta(hours=k)
        parts.append(pd.DataFrame({"road_name": origin["road_name"].values, "ts": t.values, "k": k,
                                   "now": origin["y"].values, "now_ts": origin["ts"].values}))
    out = pd.concat(parts, ignore_index=True)
    out["hour"] = out["ts"].dt.hour
    out["day_off"] = holidays.is_day_off(out["ts"])
    return out


def rain_effects(past, rain):
    """Ảnh hưởng của mưa (phút) cho từng tuyến, học từ các giờ trong `past`. Series rỗng (= không tính mưa) nếu
    không có `rain` hoặc `past` chưa có đủ wx.MIN_WET_DAYS ngày mưa."""
    wet = wx.wet_flags(rain, past["ts"])
    if rain is None or wx.wet_days(past["ts"], wet) < wx.MIN_WET_DAYS:
        return pd.Series(dtype=float)
    anom = past[["road_name"]].assign(anom=past["y"] - expected(past, past)["expected"])
    return wx.rain_effect(anom, wet)


def _predict(past, origin, horizons, phi, rain=None):
    """Dự báo cho mọi (dòng gốc × tầm dự báo): cột pred, persist (giữ nguyên), profile (chỉ mức thường gặp)."""
    origin = origin.assign(day_off=holidays.is_day_off(origin["ts"]), hour=origin["ts"].dt.hour)
    effect = rain_effects(past, rain)
    rain_now = origin["road_name"].map(effect).fillna(0.0) * wx.wet_flags(rain, origin["ts"])
    base = expected(past, origin)["expected"]
    anomaly = (origin["y"] - base - rain_now).fillna(0.0).set_axis(origin["road_name"].values)
    t = _targets(origin, horizons)
    e = expected(past, t)
    a = t["road_name"].map(anomaly.groupby(level=0).last()).fillna(0.0)
    rain_then = t["road_name"].map(effect).fillna(0.0) * wx.wet_flags(rain, t["ts"])
    return t.assign(profile=e["expected"], support=e["support"], persist=t["now"], wet=wx.wet_flags(rain, t["ts"]),
                    pred=(e["expected"] + phi ** t["k"] * a + rain_then).clip(lower=0))


def forecast(series, now, horizons=HORIZONS, phi=PHI, rain=None):
    """Dự báo cho các giờ trọn kế tiếp sau `now` (lần đo mới nhất), mỗi tuyến một dòng.

    Gốc là giờ đang diễn ra (trung bình các lần đo từ đầu giờ tới giờ). Trả về DataFrame: road_name, now
    (phút chậm thêm TB giờ hiện tại), và mỗi tầm k: cột pred_k, support_k, wet_k (dự báo có mưa); cùng các mốc
    giờ trong `.attrs["hours"]`.
    None nếu chưa đủ MIN_DAYS ngày dữ liệu.
    """
    origin_ts = pd.Timestamp(now).floor("h")
    past = series[series["ts"] <= origin_ts]
    if past["ts"].dt.date.nunique() < MIN_DAYS:
        return None
    origin = past[past["ts"] == origin_ts][["road_name", "ts", "y"]]
    if origin.empty:
        return None
    p = _predict(past, origin, horizons, phi, rain)
    wide = p.pivot(index="road_name", columns="k", values=["pred", "support", "wet"])
    wide.columns = [f"{a}_{k}" for a, k in wide.columns]
    out = origin.set_index("road_name")[["y"]].rename(columns={"y": "now"}).join(wide).reset_index()
    out.attrs["hours"] = {k: origin_ts + pd.Timedelta(hours=k) for k in horizons}
    return out


@dataclass(frozen=True)
class Accuracy:
    """Sai số tuyệt đối trung bình (phút) theo tầm dự báo, của mô hình và các cách so sánh."""
    model: dict      # k -> MAE của mô hình
    persist: dict    # k -> MAE nếu đoán "giữ nguyên như giờ hiện tại"
    profile: dict    # k -> MAE nếu chỉ lấy mức thường gặp
    cases: dict      # k -> số lần thử
    days: int        # số ngày dữ liệu dùng để thử
    no_rain: dict = None   # k -> MAE nếu bỏ phần mưa (None khi không truyền `rain`)
    wet_cases: int = 0     # số lần thử rơi vào giờ mưa


def backtest(series, horizons=HORIZONS, phi=PHI, rain=None):
    """Thử lại trên dữ liệu cũ: đứng ở từng giờ trong quá khứ, chỉ dùng dữ liệu tới giờ đó để dự báo các giờ
    sau, rồi so với giá trị thật đã đo. None nếu chưa có lần thử nào.

    Với `rain`, mưa của các giờ được dự báo lấy theo lượng mưa thật (coi như dự báo thời tiết đúng), nên sai số
    phần mưa ở đây hơi lạc quan hơn lúc chạy thật."""
    actual = series.set_index(["road_name", "ts"])["y"]
    days = series["ts"].dt.normalize()
    rows = []
    for t0 in series["ts"].drop_duplicates().sort_values():
        past = series[series["ts"] <= t0]
        if days[series["ts"] <= t0].nunique() < MIN_DAYS:
            continue
        origin = past[past["ts"] == t0][["road_name", "ts", "y"]]
        p = _predict(past, origin, horizons, phi, rain)
        if rain is not None:
            p = p.assign(plain=_predict(past, origin, horizons, phi)["pred"].values)
        key = pd.MultiIndex.from_frame(p[["road_name", "ts"]])
        p = p.assign(y=actual.reindex(key).values).dropna(subset=["y", "profile"])
        rows.append(p)
    if not rows:
        return None
    r = pd.concat(rows, ignore_index=True)
    r = r.assign(model=(r["y"] - r["pred"]).abs(), persist=(r["y"] - r["persist"]).abs(),
                 profile=(r["y"] - r["profile"]).abs())
    if rain is not None:
        r["plain"] = (r["y"] - r["plain"]).abs()
    err = r.groupby("k")
    mean = err[[c for c in ("model", "persist", "profile", "plain") if c in r]].mean()
    return Accuracy(model=mean["model"].to_dict(), persist=mean["persist"].to_dict(),
                    profile=mean["profile"].to_dict(), cases=err.size().to_dict(),
                    days=int(days.nunique()),
                    no_rain=mean["plain"].to_dict() if rain is not None else None,
                    wet_cases=int(r["wet"].sum()))
