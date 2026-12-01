"""Tab Lịch sử: thống kê theo ngày / tuần / tháng / năm / khoảng tùy chọn.

Thứ tự trên trang: chọn kỳ -> tóm tắt (độ phủ, so sánh, 4 chỉ số) -> biểu đồ diễn biến -> bản đồ nhiệt
-> bảng từng tuyến. Mỗi phần một hàm render_*; phần tính toán nằm trong analytics/.
"""
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import pandas as pd
import streamlit as st

from analytics import heatmap, metrics, periods, series
from analytics.incidents import concurrent_incidents
from analytics.metrics import TRAVEL_HOURS
from analytics.periods import ALL_DAYS, DAY_TYPES, PERIOD_CHOICES, WEEKDAY_SHORT, WEEKDAYS, Period
from dashboard import charts, data
from dashboard.format import fmt_min, hour_range, hour_with_delay, hours_text, vn_num
from dashboard.tabs.overview import LENGTH_NOTE

# Từ thời điểm này pipeline/sources/here.py mới lấy đủ các đoạn đúng tên của tuyến HERE
HERE_FIXED_AT = datetime(2026, 11, 30, 19, 17)
LOW_COVERAGE = 0.5  # dưới 50% số giờ của kỳ có dữ liệu thì cảnh báo


@dataclass
class PeriodData:
    """Dữ liệu đã tính cho kỳ đang xem, dùng chung cho các phần của tab."""
    period: Period
    h: pd.DataFrame            # bảng gộp theo giờ đã gắn độ dài (analytics.metrics.with_km)
    summary: dict
    roads: pd.DataFrame        # analytics.metrics.per_road_stats
    incidents: object          # analytics.incidents.ConcurrentIncidents hoặc None
    lengths: pd.Series


def render():
    lo, hi = data.data_range()
    period = render_period_controls(lo, hi)
    st.markdown(f"#### Thống kê {period.label}{period.suffix}")

    lengths = data.road_lengths()
    raw = data.load_hourly(period.start, period.end)
    h = metrics.with_km(periods.by_day_type(raw, period.day_type), lengths)
    summary = metrics.summarize(h)
    if summary is None:
        render_no_data(period, raw, lo, hi)
        return

    paths = data.road_paths()
    incidents = concurrent_incidents(paths, data.load_period_incident_points(period.start, period.end),
                                     data.load_incident_batch_count(period.start, period.end))
    roads = metrics.per_road_stats(h, period.min_days, incidents.per_road if incidents else pd.Series(dtype=float))
    ctx = PeriodData(period, h, summary, roads, incidents, lengths)

    render_summary(ctx)
    render_line_chart(ctx)
    render_heatmap(ctx)
    render_road_table(ctx)


def render_period_controls(lo, hi):
    """Một hàng điều khiển, mỗi ô vừa đủ rộng; ô không dùng được với kỳ đang chọn thì ẩn hẳn."""
    today, days_with_data = date.today(), data.data_days()
    with st.container(horizontal=True, gap="large", vertical_alignment="bottom"):
        choice = st.segmented_control("Thống kê theo", PERIOD_CHOICES, default="Ngày", key="period_kind",
                                      width="content") or "Ngày"
        if choice == "Ngày":
            day = st.date_input("Chọn ngày", value=hi, min_value=lo, max_value=today, format="DD/MM/YYYY",
                                key="period_day", width=190, help=f"Có dữ liệu từ {lo:%d/%m/%Y} đến {hi:%d/%m/%Y}")
            kind = "Ngày"
        elif choice == periods.CUSTOM:
            picked = st.date_input("Từ ngày – đến ngày", value=(max(lo, hi - timedelta(days=6)), hi),
                                   min_value=lo, max_value=today, format="DD/MM/YYYY", key="period_range",
                                   width=270, help="Chọn ngày bắt đầu rồi ngày kết thúc trên lịch")
            # Đang chọn dở trên lịch (mới chọn ngày đầu) thì tạm xem đúng ngày đó
            d_from, d_to = (picked[0], picked[-1]) if picked else (hi, hi)
            kind = periods.effective_kind((d_to - d_from).days + 1)
        else:
            kind = choice
            opts = periods.period_options(kind, lo, today, days_with_data)
            default = next((i for i, (_, text) in enumerate(opts) if "có dữ liệu" in text), 0)
            day = st.selectbox(f"Chọn {kind.lower()}", [d for d, _ in opts], index=default,
                               format_func=dict(opts).get, key=f"period_pick_{kind}", width=360,
                               help="Mặc định là kỳ gần nhất có dữ liệu")
        day_type = ALL_DAYS
        if kind != "Ngày":  # một ngày thì chỉ là ngày thường hoặc cuối tuần, không cần lọc
            day_type = st.segmented_control("Loại ngày", DAY_TYPES, default=ALL_DAYS, key="period_day_type",
                                            width="content",
                                            help="Giao thông ngày thường và cuối tuần khác nhau nhiều, "
                                                 "nên tách ra khi xem tuần/tháng/năm") or ALL_DAYS
    if choice == periods.CUSTOM:
        return periods.custom_period(d_from, d_to, day_type)
    return periods.standard_period(kind, day, day_type)


def render_no_data(period, raw, lo, hi):
    if len(raw):  # kỳ có dữ liệu, nhưng không có ngày nào thuộc loại ngày đang lọc
        have = sorted(raw["day"].dt.date.unique())
        st.info(f"Kỳ này chưa có dữ liệu vào {period.day_type.lower()}: các ngày có dữ liệu ("
                + ", ".join(f"{WEEKDAY_SHORT[d.weekday()].lower()} {d:%d/%m}" for d in have)
                + f") đều là {'cuối tuần' if period.day_type == WEEKDAYS else 'ngày thường'}. "
                  f"Hãy chọn loại ngày «Tất cả» hoặc một kỳ khác.")
    else:
        st.info(f"Không có dữ liệu tốc độ trong kỳ này. Dữ liệu hiện có từ {lo:%d/%m/%Y} đến {hi:%d/%m/%Y}.")


def render_summary(d):
    """Một dòng độ phủ + so sánh với kỳ trước, rồi 4 chỉ số chính."""
    p, h, cur = d.period, d.h, d.summary
    prev_h = metrics.with_km(periods.by_day_type(data.load_hourly(p.prev_start, p.prev_end), p.day_type),
                             d.lengths)
    slots = periods.hour_slots(p)
    coverage = cur["hours"] / max(len(slots), 1)
    cmp = metrics.compare_periods(h, prev_h)
    if cmp.previous:
        compare = f"so với {p.prev_label}{p.suffix} trên khung {hours_text(cmp.common_hours)} " \
                  f"(khung cả hai kỳ đều có dữ liệu)"
    elif prev_h.empty:
        compare = f"{p.prev_label}{p.suffix} không có dữ liệu để so sánh"
    else:
        compare = f"không so sánh được với {p.prev_label} (hai kỳ không có khung giờ nào cùng có dữ liệu)"
    st.caption(f"Có dữ liệu {cur['hours']}/{len(slots)} giờ ({vn_num(coverage * 100, 0)}%), trong khung "
               f"**{hours_text(h['hour'])}** · {compare}"
               + (" · :orange[**ít dữ liệu, các con số chỉ mang tính tham khảo**]" if coverage < LOW_COVERAGE else ""))

    worst = d.roads.iloc[0]
    by_hour = metrics.hourly_delay(h, p.min_days)
    min_days_note = "" if p.kind == "Ngày" else ", chỉ xét khung giờ có dữ liệu ở ít nhất 2 ngày"
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Chậm thêm trung bình mỗi lượt đi", f"{fmt_min(cur['delay'])} phút",
              f"{fmt_min(cmp.delay_change, True)} phút so với kỳ trước" if cmp.previous else None,
              delta_color="inverse",
              help="Trung bình mỗi lần đi hết đoạn đo của một tuyến, mất thêm bao nhiêu phút so với lúc đường vắng")
    if len(by_hour):
        m2.metric("Giờ tệ nhất (mọi tuyến)", hour_range(by_hour.idxmax()),
                  f"chậm thêm {fmt_min(by_hour.max())} phút/tuyến", delta_color="off", delta_arrow="off",
                  help="Khung giờ trong ngày có số phút chậm thêm trung bình cao nhất" + min_days_note)
    else:
        m2.metric("Giờ tệ nhất (mọi tuyến)", "—", help="Chưa có khung giờ nào đủ dữ liệu ở ít nhất 2 ngày")
    m3.metric(f"Tuyến tệ nhất: {worst['road_name']}", f"+{fmt_min(worst['delay'])} phút",
              f"đi TB {fmt_min(worst['travel'])} phút / {vn_num(worst['km'])} km", delta_color="off", delta_arrow="off",
              help="Tuyến có số phút chậm thêm trung bình cao nhất trong kỳ")
    inc = d.incidents
    if inc is not None and len(inc.per_road):
        m4.metric("Sự cố cùng lúc trên các tuyến (TB)", vn_num(inc.per_road.sum()),
                  f"{vn_num(inc.serious_per_road.sum())} nghiêm trọng", delta_color="off", delta_arrow="off",
                  help=f"Trung bình mỗi lần đo (10 phút) có bao nhiêu sự cố TomTom nằm trên đoạn đo của các tuyến "
                       f"(mọi loại ngày). Toàn Hà Nội: trung bình {vn_num(inc.city, 0)} sự cố cùng lúc. Không đếm "
                       f"số mã sự cố vì TomTom đổi mã liên tục (một vụ ùn tắc có thể mang nhiều mã). Dữ liệu sự cố "
                       f"trước 29/11/2026 không có mã nên không tính.")
    else:
        m4.metric("Sự cố cùng lúc trên các tuyến (TB)", "—",
                  help="Kỳ này không có dữ liệu sự cố (dữ liệu trước 29/11/2026 không có mã nên không tính)")


def render_line_chart(d):
    p = d.period
    st.markdown("##### Diễn biến theo thời gian")
    c1, c2 = st.columns([1, 3])
    metric = c1.radio("Chỉ số", series.LINE_METRICS, key="history_metric")
    # Không đặt key: đổi kỳ thì danh sách tuyến và lựa chọn mặc định được tính lại theo kỳ mới.
    # Mặc định chọn tất cả, xếp theo mức chậm thêm (tuyến tệ nhất đứng đầu)
    all_roads = d.roads["road_name"].tolist()
    picked = c2.multiselect("Tuyến đường", all_roads, default=all_roads,
                            help="Mặc định chọn tất cả các tuyến, xếp từ tuyến chậm thêm nhiều nhất. Bấm × để bỏ "
                                 "bớt tuyến; rê chuột lên biểu đồ để xem từng đường")
    raw = data.load_raw(p.start, p.end) if p.kind in series.RAW_KINDS else None
    values, step = series.line_series(p.kind, d.h, raw, p.day_type, d.lengths)
    average = series.average_series(values, metric, step)
    st.plotly_chart(charts.line_chart(values, average, picked, metric, p.kind), width="stretch")


def render_heatmap(d):
    p, h = d.period, d.h
    st.markdown("##### Bản đồ nhiệt: số phút chậm thêm của từng tuyến")
    c1, c2 = st.columns([3, 2])
    options = heatmap.heat_column_options(p.start, p.end)
    if len(options) == 1:
        column = options[0]
        c1.markdown(f"Chia cột theo: **{column.lower()}** (0h – 23h)")
        c1.caption("Muốn chia theo ngày/tuần/tháng, hãy chọn kỳ dài hơn ở đầu trang.")
    else:
        # Key theo bộ lựa chọn: đổi kỳ làm đổi danh sách thì không giữ lựa chọn không còn hợp lệ
        column = c1.segmented_control(
            "Chia cột theo", options, default=options[0], key="heat_col_" + "|".join(options),
            help=f"Bản đồ nhiệt luôn dùng đúng {p.label}{p.suffix}. Chỉ hiện các kiểu chia cột cho ra từ 2 cột trở "
                 f"lên với kỳ này; muốn kiểu khác (vd. theo tuần, theo tháng) hãy chọn kỳ dài hơn ở đầu trang."
        ) or options[0]
    # Cột giờ thì mỗi cột đã là một giờ, không cần chọn khung giờ (ẩn hẳn thay vì để mờ).
    # Mặc định cao điểm chiều: so các ngày/tuần trên cùng khung giờ người đi đường quan tâm nhất
    window = "Cả ngày"
    if column != "Giờ":
        window = c2.selectbox(
            "Khung giờ so sánh", list(heatmap.TIME_WINDOWS),
            index=list(heatmap.TIME_WINDOWS).index(heatmap.DEFAULT_WINDOW),
            key="heat_window",
            help="Chỉ tính các lần đo trong khung giờ này để so sánh công bằng (ngày chỉ đo buổi tối sẽ trông "
                 "'thông thoáng' hơn ngày đo cả giờ tan tầm)")
    order = list(d.roads["road_name"]) + sorted(set(h["road_name"]) - set(d.roads["road_name"]))
    if column != "Giờ" and not h["hour"].isin(heatmap.TIME_WINDOWS[window]).any():
        st.info(f"Chưa có lần đo nào trong khung {window.lower()} "
                f"(dữ liệu kỳ này chỉ có trong khung {hours_text(h['hour'])}). Hãy chọn khung giờ khác.")
    grid = heatmap.heat_grid(h, column, window, order, p.start, p.end)
    st.plotly_chart(charts.heatmap_chart(grid), width="stretch")
    notes = ["Xám nhạt = không có dữ liệu."]
    if column != "Giờ":
        notes.append(f"Xám đậm = có dưới {heatmap.MIN_CELL_HOURS} giờ đo trong khung giờ đã chọn, chưa đủ để so sánh"
                     + (f" ({grid.n_low} ô)." if grid.n_low else "."))
        notes.append(f"Đang so sánh trong khung: {window.lower()}. Rê chuột vào ô để xem số giờ đo.")
    st.caption(" ".join(notes))


def render_road_table(d):
    p, h, roads = d.period, d.h, d.roads
    has_incidents = d.incidents is not None and len(d.incidents.per_road)
    table = roads.assign(
        km_text=roads["km"].map(lambda x: vn_num(x)),
        travel_text=[f"{fmt_min(t)} (vắng {fmt_min(n)})" for t, n in zip(roads["travel"], roads["normal"])],
        delay_text=[f"{fmt_min(x, True)} (tệ nhất {fmt_min(m, True)})"
                    for x, m in zip(roads["delay"], roads["delay_max"])],
        avoid=[hour_with_delay(hr, x) for hr, x in zip(roads["avoid_hour"], roads["avoid_delay"])],
        best=[hour_with_delay(hr, x) for hr, x in zip(roads["best_hour"], roads["best_delay"])],
        jam_text=[f"{j}/{t} giờ" for j, t in zip(roads["jam_hours"], roads["hours"])],
        inc_text=roads["incidents"].map(lambda x: vn_num(x) if has_incidents else "—"),
    )
    st.dataframe(
        table[["road_name", "km_text", "travel_text", "delay_text", "avoid", "best", "jam_text", "inc_text"]],
        hide_index=True, width="stretch", height=35 * (len(table) + 1) + 3,  # đủ mọi tuyến, không cuộn trong bảng
        column_config={
            "road_name": "Tuyến đường",
            "km_text": st.column_config.TextColumn("Dài (km)", help="Độ dài đoạn đường mà API đo"),
            "travel_text": st.column_config.TextColumn(
                "Đi mất TB (phút)", help="Thời gian đi hết đoạn đo, trong ngoặc là lúc đường vắng"),
            "delay_text": st.column_config.TextColumn(
                "Chậm thêm TB (phút)", help="Số phút mất thêm so với lúc đường vắng, trong ngoặc là lần đo tệ nhất"),
            "avoid": st.column_config.TextColumn(
                "Giờ nên tránh",
                help="Khung giờ chậm thêm nhiều nhất"
                     + ("" if p.kind == "Ngày" else ", chỉ xét khung giờ có dữ liệu ở ít nhất 2 ngày")),
            "best": st.column_config.TextColumn(
                "Giờ nên đi", help=f"Khung giờ chậm thêm ít nhất trong {TRAVEL_HOURS.start}h–{TRAVEL_HOURS.stop}h "
                                   "(không tính đêm khuya), trong các giờ có dữ liệu"),
            "jam_text": st.column_config.TextColumn(
                "Giờ ùn tắc", help="Số giờ có tốc độ trung bình dưới 50% bình thường / số giờ có dữ liệu"),
            "inc_text": st.column_config.TextColumn(
                "Sự cố cùng lúc (TB)", help="Trung bình mỗi lần đo có bao nhiêu sự cố trên đoạn đo của tuyến"),
        },
    )
    st.caption(LENGTH_NOTE + f" Giờ nên đi/nên tránh chỉ xét các khung giờ có dữ liệu ({hours_text(h['hour'])}); "
               f"giờ nên đi chỉ xét {TRAVEL_HOURS.start}h–{TRAVEL_HOURS.stop}h. "
               f"Tổng {vn_num(d.summary['n'], 0)} lần đo trên {h['road_name'].nunique()} tuyến.")
    if p.start < HERE_FIXED_AT:
        st.caption("Lưu ý: số liệu các tuyến nguồn HERE trước 19:17 ngày 30/11/2026 đo trên đoạn đường chưa đúng "
                   "(xem README), nên so sánh các tuyến này qua các kỳ cần thận trọng.")
