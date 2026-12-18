"""Thời tiết và giao thông: giờ nào tính là mưa, mô tả thời tiết, mưa làm mỗi tuyến chậm thêm bao nhiêu."""
import math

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


# ---------- Bản đồ: dải thời tiết và lớp mưa dự báo ----------

_ICONS = [((0,), "☀️"), ((1, 2), "🌤️"), ((3,), "☁️"), ((45, 48), "🌫️"), ((51, 53, 55, 56, 57, 61, 80), "🌦️"),
          ((63, 65, 66, 67, 81, 82), "🌧️"), ((95, 96, 99), "⛈️")]
CODE_ICON = {c: icon for codes, icon in _ICONS for c in codes}

# Lượng mưa trong giờ (mm) -> (từ, tên, màu RGB); dưới mốc đầu thì không tô (để không che bản đồ khi trời khô)
RAIN_LEVELS = [(0.1, "Mưa rất nhỏ", (116, 192, 252)), (WET_MM, "Mưa nhỏ", (77, 171, 247)),
               (2.0, "Mưa vừa", (28, 126, 214)), (HEAVY_MM, "Mưa to", (24, 100, 171))]


def icon(code, precipitation=None):
    """Biểu tượng thời tiết; giờ có mưa từ WET_MM mà mã thời tiết chưa nói mưa thì vẫn hiện 🌧️."""
    base = CODE_ICON.get(int(code), "") if code == code and code is not None else ""
    if precipitation is not None and precipitation == precipitation and precipitation >= WET_MM \
            and base not in ("🌦️", "🌧️", "⛈️"):
        return "🌧️"
    return base


def rain_level(mm):
    """Lượng mưa -> (tên, màu RGB), hoặc None nếu dưới mức tô màu."""
    found = None
    for start, name, rgb in RAIN_LEVELS:
        if mm == mm and mm >= start:
            found = (name, rgb)
    return found


def area_squares(cells, bbox, step=0.005):
    """Tô vùng mưa: chia `bbox` thành ô vuông `step` độ, mỗi ô vuông lấy lượng mưa của ô thời tiết gần nhất.

    cells: DataFrame lat, lon, precipitation_mm (tâm các ô của mô hình thời tiết, xếp so le nên không vẽ thẳng
    được thành ô vuông). Open-Meteo cũng gán mỗi điểm cho ô gần nhất, nên ranh giới vẽ ra khớp với dữ liệu.
    Trả về DataFrame: polygon ([[lon, lat], ...] 4 góc), precipitation_mm; chỉ những ô vuông có mưa đủ tô.
    """
    if cells.empty:
        return pd.DataFrame(columns=["polygon", "precipitation_mm"])
    west, south, east, north = bbox
    lats = pd.Series([south + step * (i + 0.5) for i in range(int(round((north - south) / step)))])
    lons = pd.Series([west + step * (j + 0.5) for j in range(int(round((east - west) / step)))])
    grid = pd.merge(lats.rename("lat").to_frame(), lons.rename("lon").to_frame(), how="cross")
    scale = math.cos(math.radians((south + north) / 2))  # 1 độ kinh = cos(vĩ độ) độ vĩ về khoảng cách
    clat, clon = cells["lat"].to_numpy(float), cells["lon"].to_numpy(float)
    d2 = (grid["lat"].to_numpy()[:, None] - clat) ** 2 + ((grid["lon"].to_numpy()[:, None] - clon) * scale) ** 2
    grid["precipitation_mm"] = cells["precipitation_mm"].to_numpy(float)[d2.argmin(axis=1)]
    grid = grid[grid["precipitation_mm"] >= RAIN_LEVELS[0][0]]
    half = step / 2
    grid["polygon"] = [[[o - half, a - half], [o + half, a - half], [o + half, a + half], [o - half, a + half]]
                       for a, o in zip(grid["lat"], grid["lon"])]
    return grid[["polygon", "precipitation_mm"]].reset_index(drop=True)
