"""Phần "Dự báo 3 giờ tới" của tab Tổng quan (mô hình trong analytics/forecast.py)."""
from datetime import date, datetime, timedelta

import pandas as pd
import streamlit as st

from analytics import forecast as fc
from analytics import metrics
from dashboard import data
from dashboard.format import fmt_min, vn_num

STALE_AFTER = timedelta(minutes=30)
LOW_SUPPORT = 2   # dưới ngần này giờ cùng tuyến, cùng giờ, cùng loại ngày trong quá khứ thì đánh dấu "*"
TREND = 0.3       # chênh lệch (phút) so với giờ hiện tại dưới ngần này thì coi là "như bây giờ"


def series(start, end):
    return fc.hourly_series(metrics.with_km(data.load_hourly(start, end), data.road_lengths()))


@st.cache_data(ttl=3600, show_spinner="Đang chấm điểm mô hình dự báo trên dữ liệu cũ…")
def accuracy(today):
    """Backtest trên các ngày trước `today`: chỉ tính lại mỗi ngày một lần (tham số today là khóa cache)."""
    lo, _ = data.data_range()
    return fc.backtest(series(datetime.combine(lo, datetime.min.time()),
                              datetime.combine(today, datetime.min.time())))


def cell(pred, support, now):
    if pred != pred:  # NaN: tuyến chưa từng có dữ liệu ở giờ này
        return "—"
    arrow = "↑" if pred > now + TREND else "↓" if pred < now - TREND else "→"
    return f"{fmt_min(pred)} {arrow}" + ("*" if support < LOW_SUPPORT else "")


def render(order):
    """order: thứ tự tuyến (như bảng của tab Tổng quan)."""
    st.markdown("#### Dự báo 3 giờ tới")
    lo, _ = data.data_range()
    now = data.load_current()["record_time"].max()
    if datetime.now() - pd.Timestamp(now).to_pydatetime() > STALE_AFTER:
        st.info("Dữ liệu đang cũ (máy tắt hoặc pipeline lỗi) nên chưa dự báo: dự báo dựa vào tình hình giờ hiện tại.")
        return
    tomorrow = datetime.combine(date.today() + timedelta(days=1), datetime.min.time())
    f = fc.forecast(series(datetime.combine(lo, datetime.min.time()), tomorrow), now)
    if f is None:
        st.info(f"Cần ít nhất {fc.MIN_DAYS} ngày dữ liệu và một lần đo trong giờ hiện tại mới dự báo được.")
        return
    hours = f.attrs["hours"]
    f = f.set_index("road_name").reindex([r for r in order if r in set(f["road_name"])]).reset_index()
    origin = pd.Timestamp(now).floor("h")
    table = pd.DataFrame({"road_name": f["road_name"], "now": f["now"].map(fmt_min)})
    for k in hours:
        table[f"h{k}"] = [cell(p, s, n) for p, s, n in zip(f[f"pred_{k}"], f[f"support_{k}"], f["now"])]
    st.dataframe(
        table, hide_index=True, width="stretch", height=35 * (len(table) + 1) + 3,
        column_config={
            "road_name": "Tuyến đường",
            "now": st.column_config.TextColumn(
                f"Giờ này ({origin:%H}h)", help="Phút chậm thêm trung bình từ đầu giờ tới lần đo mới nhất"),
            **{f"h{k}": st.column_config.TextColumn(
                f"{t:%H}h", help=f"Dự báo phút chậm thêm trung bình trong khung {t:%H}–{t + pd.Timedelta(hours=1):%H}h")
               for k, t in hours.items()},
        })
    render_accuracy(accuracy(date.today()))


def render_accuracy(acc):
    note = ("Cách dự báo: mức chậm thường gặp của tuyến vào giờ đó (tách ngày thường / cuối tuần) cộng phần đang "
            "lệch so với bình thường lúc này, phần lệch nhạt dần mỗi giờ. ↑ ↓ → so với giờ này. "
            f"* = quá khứ có dưới {LOW_SUPPORT} giờ cùng loại ngày để học, số chỉ để tham khảo; — = chưa có dữ liệu "
            "giờ đó. Không biết trước tai nạn, mưa lớn, ngày lễ.")
    if acc is None:
        st.caption(note + " Chưa đủ dữ liệu cũ để chấm điểm mô hình.")
        return
    parts = [f"{k} giờ tới lệch trung bình ±{vn_num(acc.model[k])} phút (đoán \"giữ nguyên như bây giờ\": "
             f"±{vn_num(acc.persist[k])})" for k in sorted(acc.model)]
    st.caption(f"Độ chính xác khi thử lại trên {acc.days} ngày dữ liệu cũ ({vn_num(sum(acc.cases.values()), 0)} "
               "lần thử): " + "; ".join(parts) + ". " + note)
