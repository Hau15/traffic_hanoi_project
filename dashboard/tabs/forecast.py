"""Phần "Dự báo 3 giờ tới" của tab Tổng quan (mô hình trong analytics/forecast.py).

Trình bày cho người không cần biết mô hình: vài câu tóm tắt bằng lời -> bảng tô màu theo mức chậm (cùng
kiểu màu với bản đồ) và cột xu hướng bằng chữ -> cách tính và độ chính xác gói trong mục bấm mở.
"""
from datetime import date, datetime, timedelta

import pandas as pd
import streamlit as st

from analytics import forecast as fc
from analytics import metrics
from analytics import weather as wx
from dashboard import data
from dashboard.format import vn_num

STALE_AFTER = timedelta(minutes=30)
LOW_SUPPORT = 2   # quá khứ có dưới ngần này giờ cùng tuyến, cùng giờ, cùng loại ngày thì số chỉ là ước chừng ("~")
TREND = 0.5       # câu tóm tắt: trung bình các tuyến chênh dưới ngần này (phút) thì coi là "như bây giờ"

# Mức chậm theo số phút chậm thêm: (từ, tên, nền, chữ). "Chậm" bắt đầu từ SLOW_MIN như chỉ số ở đầu tab.
LEVELS = [(0.0, "Thông thoáng", "#d3f9d8", "#2b8a3e"),
          (1.0, "Hơi chậm", "#fff3bf", "#8a6400"),
          (metrics.SLOW_MIN, "Chậm", "#ffd8a8", "#b35900"),
          (6.0, "Rất chậm", "#ffc9c9", "#c92a2a")]
UNKNOWN = ("Chưa đủ dữ liệu", "#f1f3f5", "#868e96")


def series(start, end):
    return fc.hourly_series(metrics.with_km(data.load_hourly(start, end), data.road_lengths()))


@st.cache_data(ttl=3600, show_spinner="Đang chấm điểm mô hình dự báo trên dữ liệu cũ…")
def accuracy(today):
    """Backtest trên các ngày trước `today`: chỉ tính lại mỗi ngày một lần (tham số today là khóa cache)."""
    lo, _ = data.data_range()
    return fc.backtest(series(datetime.combine(lo, datetime.min.time()),
                              datetime.combine(today, datetime.min.time())), rain=data.rain_series())


# ---------- Phần thuần (không gọi Streamlit), có test ----------

def shown(x):
    """Số phút đúng như hiện trong ô (làm tròn; dưới 1 phút coi là 0). Màu và xu hướng đều dựa trên số này để
    hai ô cùng ghi "+3 phút" luôn cùng màu."""
    return 0 if x < 1 else round(x)


def level(x):
    """Số phút chậm thêm -> (tên mức, màu nền, màu chữ), theo số đã làm tròn như trong ô."""
    if x is None or x != x:
        return UNKNOWN
    name, bg, fg = LEVELS[0][1:]
    for start, n, b, f in LEVELS:
        if shown(x) >= start:
            name, bg, fg = n, b, f
    return name, bg, fg


def minutes_text(x, rough=False):
    """Ô của bảng: "+4 phút", "< 1 phút"; rough (ít dữ liệu) thêm "~"; không có số -> "chưa đủ dữ liệu"."""
    if x is None or x != x:
        return "chưa đủ dữ liệu"
    text = "< 1 phút" if shown(x) == 0 else f"+{shown(x)} phút"
    return ("~" if rough else "") + text


def trend(now, last):
    """Giờ dự báo cuối so với bây giờ, theo đúng số phút tròn hiện trong bảng (để chữ khớp với số người đọc thấy)."""
    if now != now or last != last:
        return "—"
    diff = shown(last) - shown(now)
    return "↗ Đông hơn" if diff >= 1 else "↘ Vắng hơn" if diff <= -1 else "→ Như bây giờ"


def outlook(f, hours, wet_hours=()):
    """Vài câu tóm tắt bằng lời cho cả bảng: xu hướng chung, tuyến + giờ nên tránh, mưa.

    f: kết quả fc.forecast (road_name, now, pred_k, support_k); hours: {k: giờ}; wet_hours: các giờ dự báo mưa.
    """
    lines = []
    now_avg = f["now"].mean()
    later = {k: f[f"pred_{k}"].mean() for k in hours}
    last_k = max(hours)
    if later[last_k] == later[last_k]:
        diff = later[last_k] - now_avg
        if diff >= TREND:
            word = "**đông dần lên**"
        elif diff <= -TREND:
            word = "**vắng dần đi**"
        else:
            word = "**gần như bây giờ**"
        lines.append(f"Đến {hours[last_k]:%H}h, đường {word}: mỗi tuyến chậm thêm trung bình khoảng "
                     f"{vn_num(max(later[last_k], 0))} phút (bây giờ {vn_num(now_avg)} phút).")
    cells = pd.concat([f[["road_name"]].assign(k=k, pred=f[f"pred_{k}"]) for k in hours], ignore_index=True)
    worst = (cells[cells["pred"] >= metrics.SLOW_MIN].sort_values("pred", ascending=False)
             .drop_duplicates("road_name").head(3))
    if len(worst):
        spots = [f"**{r.road_name}** lúc {hours[r.k]:%H}h (+{r.pred:.0f} phút)" for r in worst.itertuples()]
        lines.append("Nên tránh: " + ", ".join(spots) + ".")
    else:
        lines.append(f"Chưa thấy tuyến nào chậm thêm từ {metrics.SLOW_MIN} phút trở lên trong 3 giờ tới.")
    if wet_hours:
        lines.append("🌧 Dự báo có mưa lúc " + ", ".join(f"{t:%H}h" for t in wet_hours)
                     + ": đường có thể chậm hơn số trong bảng.")
    return lines


def table_frame(f, hours):
    """Bảng hiển thị (chữ) và bảng màu CSS cùng hình dạng, cho pandas Styler."""
    cols = {"road_name": f["road_name"], "now": f["now"].map(minutes_text)}
    css = {"road_name": [""] * len(f), "now": [style(x) for x in f["now"]]}
    for k in hours:
        pred, rough = f[f"pred_{k}"], f[f"support_{k}"] < LOW_SUPPORT
        cols[f"h{k}"] = [minutes_text(p, r) for p, r in zip(pred, rough)]
        css[f"h{k}"] = [style(p) for p in pred]
    cols["trend"] = [trend(n, last) for n, last in zip(f["now"], f[f"pred_{max(hours)}"])]
    css["trend"] = [""] * len(f)
    return pd.DataFrame(cols), pd.DataFrame(css)


def style(x):
    _, bg, fg = level(x)
    return f"background-color: {bg}; color: {fg}; font-weight: 600"


# ---------- Giao diện ----------

def render(order):
    """order: thứ tự tuyến (như bảng của tab Tổng quan)."""
    st.markdown("#### Dự báo 3 giờ tới")
    lo, _ = data.data_range()
    now = data.load_current()["record_time"].max()
    if datetime.now() - pd.Timestamp(now).to_pydatetime() > STALE_AFTER:
        st.info("Dữ liệu đang cũ (máy tắt hoặc pipeline lỗi) nên chưa dự báo: dự báo dựa vào tình hình giờ hiện tại.")
        return
    tomorrow = datetime.combine(date.today() + timedelta(days=1), datetime.min.time())
    rain = data.rain_series()
    f = fc.forecast(series(datetime.combine(lo, datetime.min.time()), tomorrow), now, rain=rain)
    if f is None:
        st.info(f"Cần ít nhất {fc.MIN_DAYS} ngày dữ liệu và một lần đo trong giờ hiện tại mới dự báo được.")
        return
    hours = f.attrs["hours"]
    f = f.set_index("road_name").reindex([r for r in order if r in set(f["road_name"])]).reset_index()
    wet_hours = [t for t in hours.values() if rain is not None and wx.wet_flags(rain, [t])[0]]

    st.markdown("\n".join(f"- {line}" for line in outlook(f, hours, wet_hours)))
    render_table(f, hours, pd.Timestamp(now).floor("h"), wet_hours)
    render_details(accuracy(date.today()))


def render_table(f, hours, origin, wet_hours):
    text, css = table_frame(f, hours)
    st.dataframe(
        text.style.apply(lambda _: css, axis=None), hide_index=True, width="stretch",
        height=35 * (len(text) + 1) + 3,
        column_config={
            "road_name": "Tuyến đường",
            "now": st.column_config.TextColumn(
                f"Bây giờ ({origin:%H}h)", help="Số phút chậm thêm so với lúc đường vắng, trung bình từ đầu giờ"),
            **{f"h{k}": st.column_config.TextColumn(
                f"{t:%H}h" + (" 🌧" if t in wet_hours else ""),
                help=f"Dự kiến chậm thêm bao nhiêu phút trong khung {t:%H}–{t + pd.Timedelta(hours=1):%H}h. "
                     f"Thời tiết: {weather_text(t) or 'chưa có dự báo'}")
               for k, t in hours.items()},
            "trend": st.column_config.TextColumn(
                f"Đến {hours[max(hours)]:%H}h", help=f"Lúc {hours[max(hours)]:%H}h so với bây giờ"),
        })
    legend = " ".join(f":{c}-background[{name}{rng}]" for (name, c, rng) in [
        ("Thông thoáng", "green", " (< 1 phút)"), ("Hơi chậm", "yellow", f" (1–{metrics.SLOW_MIN - 1} phút)"),
        ("Chậm", "orange", f" ({metrics.SLOW_MIN}–5 phút)"), ("Rất chậm", "red", " (≥ 6 phút)")])
    notes = [n for n, show in [("~ = ít dữ liệu cũ để học, chỉ ước chừng.", text.iloc[:, 2:].map(
        lambda v: str(v).startswith("~")).any().any()), ("🌧 = dự báo có mưa.", bool(wet_hours))] if show]
    st.caption(f"Số phút = đi hết đoạn đường mất thêm bao nhiêu phút so với lúc đường vắng. {legend}"
               + ("  \n" + " ".join(notes) if notes else ""))


def weather_text(t):
    w = data.load_weather()
    if t not in w.index:
        return ""
    r = w.loc[t]
    return f"{wx.describe(r['weather_code'], r['precipitation_mm'])}, {r['temperature_c']:.0f}°C"


def render_details(acc):
    """Một câu về độ chính xác luôn hiện; cách tính chi tiết trong mục bấm mở."""
    if acc is not None:
        st.caption(f"Thử lại trên {acc.days} ngày dữ liệu cũ: dự báo 1 giờ tới lệch trung bình ±{vn_num(acc.model[1])} "
                   f"phút, 3 giờ tới ±{vn_num(acc.model[max(acc.model)])} phút.")
    with st.expander("Dự báo được tính thế nào? Có chính xác không?"):
        st.markdown(
            "- **Cách tính:** lấy mức chậm *thường gặp* của tuyến vào giờ đó (tách ngày đi làm với ngày nghỉ: cuối "
            "tuần, ngày lễ), rồi cộng phần *đang lệch* so với bình thường lúc này. Đang tắc bất thường thì dự báo "
            "giờ tới cũng tắc hơn, nhưng nhạt dần sau mỗi giờ (tắc rồi cũng tan).\n"
            f"- **Ô \"~\":** quá khứ có dưới {LOW_SUPPORT} giờ cùng loại ngày để học. **\"chưa đủ dữ liệu\":** tuyến "
            "chưa từng được đo vào giờ đó.\n"
            f"- **Mưa:** {rain_note()}\n"
            "- **Không biết trước:** tai nạn, sự kiện, cấm đường đột xuất.")
        if acc is None:
            st.caption("Chưa đủ dữ liệu cũ để chấm điểm mô hình.")
            return
        rows = pd.DataFrame({
            "Dự báo cho": [f"{k} giờ tới" for k in sorted(acc.model)],
            "Mô hình này": [f"±{vn_num(acc.model[k])} phút" for k in sorted(acc.model)],
            "Đoán \"giữ nguyên như bây giờ\"": [f"±{vn_num(acc.persist[k])} phút" for k in sorted(acc.model)],
        })
        st.markdown(f"**Độ chính xác:** đứng ở từng giờ trong {acc.days} ngày dữ liệu cũ, chỉ dùng dữ liệu tới giờ "
                    f"đó để dự báo rồi so với số đo thật ({vn_num(sum(acc.cases.values()), 0)} lần thử). Sai số "
                    "trung bình (càng nhỏ càng tốt):")
        st.dataframe(rows, hide_index=True)


def rain_note():
    """Phần mưa đã được đưa vào dự báo chưa (cần đủ wx.MIN_WET_DAYS ngày mưa trùng dữ liệu giao thông)."""
    rain = data.rain_series()
    if rain is None:
        return "chưa có dữ liệu thời tiết (chạy `python -m pipeline weather`)."
    lo, _ = data.data_range()
    s = series(datetime.combine(lo, datetime.min.time()),
               datetime.combine(date.today() + timedelta(days=1), datetime.min.time()))
    days = wx.wet_days(s["ts"], wx.wet_flags(rain, s["ts"]))
    if days < wx.MIN_WET_DAYS:
        return (f"chưa tính vào số dự báo, vì mới có {days}/{wx.MIN_WET_DAYS} ngày mưa trùng với dữ liệu giao "
                "thông, chưa đủ để biết mưa làm tuyến nào chậm thêm bao nhiêu (xem mục *Khi trời mưa* ở tab Lịch "
                "sử). Bảng vẫn đánh dấu 🌧 giờ dự báo có mưa.")
    return "đã cộng thêm ảnh hưởng của mưa cho từng tuyến vào những giờ dự báo có mưa (🌧)."
