"""Tab Báo cáo tuần: đọc báo cáo do job `python -m pipeline report` tạo (bảng report_weekly) và tải về."""
from datetime import timedelta

import pandas as pd
import streamlit as st

from analytics.weekly import MIN_RELIABLE_DAYS
from dashboard import data


def label(row):
    start = pd.Timestamp(row["week_start"])
    week = start.isocalendar()
    flag = "" if row["good_days"] >= MIN_RELIABLE_DAYS else " · ít dữ liệu"
    return (f"Tuần {week.week}/{week.year} ({start:%d/%m} – {start + timedelta(days=6):%d/%m}) · "
            f"{int(row['good_days'])}/7 ngày đủ dữ liệu{flag}")


def render():
    reports = data.load_report_list()
    if reports.empty:
        st.info("Chưa có báo cáo nào. Airflow tạo báo cáo mỗi 7h sáng thứ Hai cho tuần vừa qua; "
                "tạo ngay cho mọi tuần cũ: `python -m pipeline report all`.")
        return
    labels = {str(r["week_start"]): label(r) for _, r in reports.iterrows()}
    with st.container(horizontal=True, gap="large", vertical_alignment="bottom"):
        week = st.selectbox("Báo cáo", list(labels), format_func=labels.get, key="report_week", width=520)
        markdown = data.load_report(week)
        if markdown:
            st.download_button("Tải về (.md)", markdown.encode("utf-8"), file_name=f"bao_cao_tuan_{week}.md",
                               mime="text/markdown", on_click="ignore", key="report_download")
    if markdown:
        with st.container(border=True):
            st.markdown(markdown)
