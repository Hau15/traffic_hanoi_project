"""Dashboard giám sát giao thông Hà Nội. Chạy: streamlit run app.py

Cấu trúc:
  analytics/  tính toán thuần (pandas), có test trong tests/
  dashboard/  giao diện: data.py (SQL), charts.py, format.py, theme.py, tabs/ (mỗi tab một file)
"""
import streamlit as st

from analytics.metrics import add_status
from dashboard import data
from dashboard.format import vn_time
from dashboard.tabs import datasets, history, incidents, overview, traffic_map

st.set_page_config(page_title="Giao thông Hà Nội", layout="wide")  # lệnh Streamlit đầu tiên được chạy

REFRESH = "60s"


@st.fragment(run_every=REFRESH)
def main():
    current = data.load_current()
    if current.empty:
        st.warning("Chưa có dữ liệu trong cơ sở dữ liệu.")
        return
    current = add_status(current)
    st.caption(f"Cập nhật lúc {vn_time(current['record_time'].max())} · tự làm mới mỗi 60 giây")

    t1, t2, t3, t4, t5 = st.tabs(["Tổng quan", "Lịch sử", "Bản đồ", "Sự cố", "Dữ liệu"])
    with t1:
        overview.render(current)
    with t2:
        history.render()
    with t3:
        traffic_map.render(current)
    with t4:
        incidents.render(data.load_incidents())
    with t5:
        datasets.render()


st.title("Giám sát giao thông Hà Nội")
main()
