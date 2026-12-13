"""Tab Dữ liệu: cho người phân tích biết dữ liệu nào đáng tin (độ phủ) và tải bộ dữ liệu theo giờ về.

Nguồn: các view v_* do job `python -m pipeline marts` tạo (pipeline/marts.py, cũng là nơi mô tả từng cột).
"""
from datetime import timedelta

import pandas as pd
import streamlit as st

from analytics import export
from dashboard import charts, data
from dashboard.format import vn_num
from pipeline.marts import DATASETS

PREVIEW_ROWS = 200


def render_coverage():
    coverage = data.load_coverage()
    if coverage.empty:
        st.info("Chưa có bảng tổng hợp: chạy `python -m pipeline marts` (Airflow tự chạy sau mỗi lần thu thập).")
        return None
    first, last = pd.to_datetime(coverage["day"]).min().date(), pd.to_datetime(coverage["day"]).max().date()
    matrix = export.coverage_matrix(coverage, first, last)
    n_days, good = len(matrix.columns), export.good_days(matrix)
    st.markdown(f"**Độ phủ dữ liệu** từ {first:%d/%m/%Y} đến {last:%d/%m/%Y}: "
                f"**{good}/{n_days} ngày** đủ ≥ 90% số lần đo của nguồn chính (TomTom 12 tuyến). "
                "Chỉ nên so sánh giữa các ngày có độ phủ cao.")
    st.plotly_chart(charts.coverage_chart(matrix), width="stretch", config={"displayModeBar": False})
    return first, last


def render_dataset(first, last):
    ds = st.segmented_control("Bộ dữ liệu", [d.key for d in DATASETS], default=DATASETS[0].key,
                              format_func=lambda k: next(d.title for d in DATASETS if d.key == k),
                              key="dataset_key") or DATASETS[0].key
    ds = next(d for d in DATASETS if d.key == ds)
    st.caption(f"{ds.description} **{ds.grain}.**")

    with st.container(horizontal=True, gap="large", vertical_alignment="bottom"):
        default_from = max(first, last - timedelta(days=6))
        picked = st.date_input("Khoảng ngày", (default_from, last), min_value=first, max_value=last,
                               format="DD/MM/YYYY", key=f"range_{ds.key}", width=260)
        strict = ds.key != "coverage" and st.checkbox(
            f"Chỉ giờ có độ phủ ≥ {export.MIN_COMPLETENESS:.0%}", value=True, key=f"strict_{ds.key}")
    if not isinstance(picked, tuple) or len(picked) != 2:
        st.info("Chọn ngày kết thúc.")
        return
    d_from, d_to = picked
    if ds.key == "cell" and (d_to - d_from).days + 1 > export.MAX_CELL_DAYS:
        st.warning(f"Lưới ô rất nhiều dòng (~27.000 dòng/ngày): chọn tối đa {export.MAX_CELL_DAYS} ngày.")
        return

    df = data.load_view(ds.view, d_from, d_to + timedelta(days=1),
                        export.MIN_COMPLETENESS if strict else 0.0)
    if ds.key == "road":
        df = export.with_road_lengths(df, data.road_lengths())
    elif ds.key == "cell":
        df = export.with_cell_centers(df)
    df = export.ordered(df, ds.columns)
    if df.empty:
        st.info("Không có dữ liệu trong khoảng này.")
        return

    st.download_button(
        f"Tải CSV · {vn_num(len(df), 0)} dòng", export.csv_bytes(df),
        file_name=f"hanoi_{ds.key}_{d_from:%Y%m%d}_{d_to:%Y%m%d}.csv", mime="text/csv", type="primary",
        on_click="ignore", key=f"dl_{ds.key}")
    st.dataframe(df.head(PREVIEW_ROWS), hide_index=True, height=300)
    if len(df) > PREVIEW_ROWS:
        st.caption(f"Đang xem {PREVIEW_ROWS} dòng đầu; file CSV có đủ {vn_num(len(df), 0)} dòng.")

    with st.expander("Mô tả các cột", expanded=False):
        st.table(pd.DataFrame({"Cột": list(ds.columns), "Ý nghĩa": list(ds.columns.values())}).set_index("Cột"))


def render():
    span = render_coverage()
    if span is None:
        return
    st.divider()
    render_dataset(*span)


