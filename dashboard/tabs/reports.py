"""Tab Báo cáo: báo cáo ngày và báo cáo tuần do job `python -m pipeline report` tạo (bảng reports), đọc và tải về."""
from datetime import timedelta

import pandas as pd
import streamlit as st

from analytics.periods import WEEKDAY_SHORT
from analytics.report import DAY, WEEK
from dashboard import data

KINDS = {DAY: "Theo ngày", WEEK: "Theo tuần"}


def label(row):
    start = pd.Timestamp(row["period_start"])
    if row["kind"] == WEEK:
        week = start.isocalendar()
        text = (f"Tuần {week.week}/{week.year} ({start:%d/%m} – {start + timedelta(days=6):%d/%m}) · "
                f"{int(row['good_days'])}/7 ngày đủ dữ liệu")
    else:
        text = f"{WEEKDAY_SHORT[start.weekday()]} {start:%d/%m/%Y} · độ phủ {row['coverage'] * 100:.0f}%"
    return text + ("" if row["reliable"] else " · ít dữ liệu")


def render():
    reports = data.load_report_list()
    if reports.empty:
        st.info("Chưa có báo cáo nào. Airflow tạo báo cáo mỗi đêm (hôm qua và tuần vừa qua); "
                "tạo ngay cho mọi ngày / tuần cũ: `python -m pipeline report all`.")
        return
    with st.container(horizontal=True, gap="large", vertical_alignment="bottom"):
        kind = st.segmented_control("Báo cáo", list(KINDS), format_func=KINDS.get, default=DAY,
                                    key="report_kind", width="content") or DAY
        rows = reports[reports["kind"] == kind]
        if rows.empty:
            st.info("Chưa có báo cáo loại này.")
            return
        labels = {str(r["period_start"]): label(r) for _, r in rows.iterrows()}
        start = st.selectbox("Chọn kỳ", list(labels), format_func=labels.get, key=f"report_pick_{kind}",
                             width=440, help="Mới nhất trước. Chỉ có báo cáo cho ngày / tuần đã kết thúc và có dữ liệu")
        markdown = data.load_report(kind, start)
        if markdown:
            st.download_button("Tải về (.md)", markdown.encode("utf-8"), file_name=f"bao_cao_{kind}_{start}.md",
                               mime="text/markdown", on_click="ignore", key="dl_report")
    if markdown:
        with st.container(border=True):
            st.markdown(markdown)
