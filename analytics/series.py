"""Chuỗi thời gian cho biểu đồ "Diễn biến theo thời gian"."""
from datetime import timedelta

import pandas as pd

from analytics.metrics import MIN_SPEED
from analytics.periods import ALL_DAYS, WEEKENDS

LINE_METRICS = ["Chậm thêm (phút)", "Thời gian đi (phút)", "% tốc độ bình thường", "Tốc độ (km/h)"]
RAW_KINDS = ("Ngày", "Tuần")  # kỳ ngắn: vẽ từng lần đo; kỳ dài: vẽ từ bảng gộp theo giờ
RESOLUTION = {"Ngày": "mỗi lần đo (10 phút)", "Tuần": "mỗi lần đo (10 phút)",
              "Tháng": "trung bình theo giờ", "Năm": "trung bình theo ngày"}


def break_gaps(df, step):
    """Chèn điểm trống khi hai điểm liền nhau cách quá 1,5 bước, để đường không nối qua khoảng mất dữ liệu."""
    out = []
    for _, g in df.sort_values("t").groupby("road_name", sort=False):
        gaps = g[g["t"].diff() > step * 1.5]
        out += [g, pd.DataFrame({"road_name": gaps["road_name"], "t": gaps["t"] - step / 2})]
    return pd.concat(out).sort_values("t") if out else df


def line_series(kind, h, raw, day_type, lengths):
    """Giá trị từng tuyến theo độ chi tiết của kỳ (kèm điểm trống để ngắt đường) và bước thời gian.

    kind thuộc RAW_KINDS: dùng `raw` (từng lần đo: road_name, record_time, current_speed, free_flow_speed).
    Tháng: mỗi giờ một điểm; Năm: mỗi ngày một điểm, cả hai lấy từ bảng gộp theo giờ `h`.
    """
    if kind in RAW_KINDS:
        r = raw.assign(t=pd.to_datetime(raw["record_time"]).dt.floor("10min"))  # TomTom/HERE lệch nhau vài giây
        if day_type != ALL_DAYS:
            r = r[(r["t"].dt.day_of_week >= 5) == (day_type == WEEKENDS)]
        tpk = 60 / r["current_speed"].clip(lower=MIN_SPEED)
        fpk = 60 / r["free_flow_speed"]
        g = r.assign(ratio_sum=(r["current_speed"] / r["free_flow_speed"]).clip(upper=1),
                     speed_sum=r["current_speed"], tpk_sum=tpk, dpk_sum=(tpk - fpk).clip(lower=0), n=1)
        step = timedelta(minutes=10)
    elif kind == "Tháng":
        g, step = h.assign(t=h["day"] + pd.to_timedelta(h["hour"], unit="h")), timedelta(hours=1)
    else:
        g, step = h.assign(t=h["day"]), timedelta(days=1)
    cols = ["ratio_sum", "speed_sum", "tpk_sum", "dpk_sum", "n"]
    g = g.groupby(["road_name", "t"])[cols].sum().reset_index()
    km = g["road_name"].map(lengths)
    g = g.assign(**{
        "% tốc độ bình thường": g["ratio_sum"] / g["n"] * 100,
        "Tốc độ (km/h)": g["speed_sum"] / g["n"],
        "Thời gian đi (phút)": g["tpk_sum"] / g["n"] * km,
        "Chậm thêm (phút)": g["dpk_sum"] / g["n"] * km,
    })
    return break_gaps(g, step), step


def average_series(series, metric, step):
    """Trung bình các tuyến tại mỗi thời điểm (bỏ các điểm trống đã chèn để ngắt đường)."""
    avg = series[series["n"] > 0].groupby("t")[metric].mean().reset_index().assign(road_name="_")
    return break_gaps(avg, step)
