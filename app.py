"""Dashboard giám sát giao thông Hà Nội. Chạy: streamlit run app.py

Cấu trúc:
  analytics/  tính toán thuần (pandas), có test trong tests/
  dashboard/  giao diện: data.py (SQL), charts.py, format.py, theme.py, tabs/ (mỗi tab một file)

Chỉ tab đang mở mới chạy (tab "lười"); chỉ 3 tab tình hình hiện tại tự làm mới mỗi REFRESH, các tab
phân tích (Lịch sử, Báo cáo tuần, Dữ liệu) không bị làm mới giữa lúc người dùng đang chọn.
"""
from datetime import datetime, timedelta

import pandas as pd
import streamlit as st

from analytics.metrics import add_status
from dashboard import data
from dashboard.format import vn_time
from dashboard.tabs import datasets, history, incidents, overview, reports, traffic_map

st.set_page_config(page_title="Giao thông Hà Nội", layout="wide")  # lệnh Streamlit đầu tiên được chạy

REFRESH = "60s"
STALE_AFTER = timedelta(minutes=30)  # pipeline lấy dữ liệu mỗi 10 phút: quá 30 phút là đã lỡ 3 lần
TABS = ["Tổng quan", "Bản đồ", "Sự cố", "Lịch sử", "Báo cáo tuần", "Dữ liệu"]
# Tiền tố key của các widget cần giữ lựa chọn khi chuyển tab. KHÔNG thêm key của nút bấm / nút tải về:
# Streamlit không cho gán giá trị cho nút.
KEEP_STATE = ("period_", "history_metric", "heat_", "dataset_key", "range_", "strict_", "report_week",
              "incident_levels", "incident_search", "map_")


def keep_widget_state():
    """Tab đóng thì widget của nó không được vẽ và Streamlit xóa trạng thái; gán lại để giữ lựa chọn."""
    for key in list(st.session_state):
        if isinstance(key, str) and key.startswith(KEEP_STATE):
            st.session_state[key] = st.session_state[key]


def current_status():
    return add_status(data.load_current())


@st.fragment(run_every=REFRESH)
def header():
    latest = pd.Timestamp(data.load_current()["record_time"].max())
    st.caption(f"Cập nhật lúc {vn_time(latest)} · tự làm mới mỗi 60 giây")
    late = datetime.now() - latest.to_pydatetime()
    if late > STALE_AFTER:
        hours, minutes = divmod(int(late.total_seconds() // 60), 60)
        ago = f"{hours} giờ {minutes} phút" if hours else f"{minutes} phút"
        st.warning(f"Dữ liệu đã ngừng cập nhật {ago} (lần đo cuối lúc {vn_time(latest)}): máy tắt, mất mạng "
                   "hoặc pipeline lỗi. Các số liệu bên dưới là của lần đo cuối; kiểm tra DAG trong Airflow.")


@st.fragment(run_every=REFRESH)
def live_overview():
    overview.render(current_status())


@st.fragment(run_every=REFRESH)
def live_map():
    traffic_map.render(current_status())


@st.fragment(run_every=REFRESH)
def live_incidents():
    incidents.render(data.load_incidents())


st.title("Giám sát giao thông Hà Nội")
if data.load_current().empty:
    st.warning("Chưa có dữ liệu trong cơ sở dữ liệu.")
    st.stop()

keep_widget_state()
header()
# on_change="rerun": chỉ tab đang mở chạy code (tab.open); bind: tab đang mở nằm trên URL (?tab=...)
tabs = dict(zip(TABS, st.tabs(TABS, key="tab", on_change="rerun", bind="query-params")))
for name, render in [("Tổng quan", live_overview), ("Bản đồ", live_map), ("Sự cố", live_incidents),
                     ("Lịch sử", history.render), ("Báo cáo tuần", reports.render), ("Dữ liệu", datasets.render)]:
    if tabs[name].open:
        with tabs[name]:
            render()
