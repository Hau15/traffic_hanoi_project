"""Thời tiết và giao thông: giờ nào tính là mưa, mô tả thời tiết, mưa làm mỗi tuyến chậm thêm bao nhiêu."""
import pandas as pd

WET_MM = 0.5        # lượng mưa trong giờ (mm) từ mức này trở lên thì tính là "giờ mưa" (mưa nhỏ trở lên)
HEAVY_MM = 4.0      # mưa to
RAIN_SHRINK = 10.0  # số "giờ ảo" kéo ảnh hưởng của mưa về 0 khi mới có ít giờ mưa (ít mẫu thì tin ít)
MIN_WET_DAYS = 10   # cần ngần này ngày có giờ mưa trùng dữ liệu giao thông mới đưa mưa vào dự báo. Thử trên dữ
                    # liệu 11–12/2026 (mới 2 ngày mưa thử được) thì lúc mưa đường lại vắng hơn: chưa đủ để kết luận

# Mã thời tiết WMO mà Open-Meteo dùng -> mô tả ngắn
_CODES = [((0,), "trời quang"), ((1, 2), "ít mây"), ((3,), "nhiều mây"), ((45, 48), "sương mù"),
          ((51, 53, 55, 56, 57), "mưa phùn"), ((61, 80), "mưa nhỏ"), ((63, 81), "mưa vừa"),
          ((65, 66, 67, 82), "mưa to"), ((95, 96, 99), "dông")]
CODE_TEXT = {c: text for codes, text in _CODES for c in codes}


def describe(code, precipitation=None):
    """Mô tả ngắn: 'mưa vừa (2,1 mm)'."""
    text = CODE_TEXT.get(int(code), "") if code == code and code is not None else ""
    if precipitation is not None and precipitation == precipitation and precipitation >= 0.1:
        amount = f"{precipitation:.1f}".replace(".", ",")
        text = f"{text or 'mưa'} ({amount} mm)"
    return text


def wet_flags(rain, ts):
    """rain: Series lượng mưa (mm) theo giờ (index = đầu giờ); ts: các thời điểm -> mảng bool giờ mưa.
    Giờ không có số liệu thời tiết coi như không mưa."""
    if rain is None or len(rain) == 0:
        return pd.Series(False, index=range(len(ts))).to_numpy()
    values = rain.reindex(pd.to_datetime(pd.Series(ts)).dt.floor("h").values)
    return (values.fillna(0.0) >= WET_MM).to_numpy()


def wet_days(ts, wet):
    """Số ngày khác nhau có giờ mưa trong các thời điểm `ts`."""
    return pd.Series(pd.to_datetime(pd.Series(ts)).dt.normalize().to_numpy()[wet]).nunique()


def rain_effect(anomaly, wet):
    """Ảnh hưởng của mưa cho từng tuyến, đã "kéo về 0" khi ít giờ mưa.

    anomaly: DataFrame road_name, anom (phút chậm hơn mức thường gặp); wet: mảng bool cùng độ dài.
    Trả về Series theo road_name: số phút chậm thêm khi mưa so với lúc khô (cùng giờ, cùng loại ngày).
    """
    d = anomaly.assign(wet=wet).dropna(subset=["anom"])
    dry = d[~d["wet"]].groupby("road_name")["anom"].mean()
    w = d[d["wet"]].assign(diff=lambda x: x["anom"] - x["road_name"].map(dry).fillna(0.0))
    g = w.groupby("road_name")["diff"].agg(["sum", "count"])
    return (g["sum"] / (g["count"] + RAIN_SHRINK)).rename("effect")


def rain_table(anomaly, wet):
    """Bảng mô tả cho dashboard: mỗi tuyến số giờ mưa, chậm hơn bình thường TB khi mưa / khi khô, ảnh hưởng."""
    d = anomaly.assign(wet=wet).dropna(subset=["anom"])
    g = d.groupby(["road_name", "wet"])["anom"].agg(["mean", "count"]).unstack("wet")
    out = pd.DataFrame({
        "wet_hours": g["count"].get(True, pd.Series(dtype=float)).reindex(g.index).fillna(0).astype(int),
        "dry_hours": g["count"].get(False, pd.Series(dtype=float)).reindex(g.index).fillna(0).astype(int),
        "wet_anom": g["mean"].get(True, pd.Series(dtype=float)).reindex(g.index),
        "dry_anom": g["mean"].get(False, pd.Series(dtype=float)).reindex(g.index),
    })
    out["raw"] = out["wet_anom"] - out["dry_anom"]
    out["effect"] = rain_effect(anomaly, wet).reindex(out.index)
    return out.reset_index().sort_values("effect", ascending=False, na_position="last")
