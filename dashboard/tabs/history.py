"""Tab Lịch sử: xem lại một ngày hoặc một tuần.

Thứ tự trên trang: chọn ngày / tuần -> tóm tắt (độ phủ, so với cùng thứ tuần trước / tuần trước, 4 chỉ số)
-> bản đồ nhiệt dòng thời gian (mở ra thấy đúng kỳ đang chọn, kéo trục ngang để xem các ngày / tuần trước)
-> bảng từng tuyến -> mưa ảnh hưởng thế nào (toàn bộ dữ liệu). Mỗi phần một hàm render_*; phần tính
toán nằm trong analytics/.
"""
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import pandas as pd
import streamlit as st

from analytics import forecast as fc
from analytics import heatmap, holidays, metrics, periods
from analytics import weather as wx
from analytics.incidents import concurrent_incidents
from analytics.metrics import TRAVEL_HOURS
from analytics.periods import Period
from dashboard import charts, data
from dashboard.format import fmt_min, hour_range, hour_with_delay, hours_text, vn_num
from dashboard.tabs.overview import LENGTH_NOTE

# Từ thời điểm này pipeline/sources/here.py mới lấy đủ các đoạn đúng tên của tuyến HERE
HERE_FIXED_AT = datetime(2026, 11, 30, 19, 17)
LOW_COVERAGE = 0.5  # dưới 50% số giờ của kỳ có dữ liệu thì cảnh báo
# Bản đồ nhiệt kéo ngang: nạp sẵn ngần này ngày trước kỳ đang chọn
TIMELINE_DAYS_BACK = {periods.DAY: 30, periods.WEEK: 56}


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
    st.markdown(f"#### Thống kê {period.label}")

    lengths = data.road_lengths()
    h = metrics.with_km(data.load_hourly(period.start, period.end), lengths)
    summary = metrics.summarize(h)
    if summary is None:
        st.info(f"Không có dữ liệu tốc độ trong {period.kind.lower()} này (máy tắt?). Dữ liệu hiện có từ "
                f"{lo:%d/%m/%Y} đến {hi:%d/%m/%Y}; kéo bản đồ nhiệt bên dưới để xem các ngày khác.")
        render_heatmap(period, lengths, [])  # vẫn hiện để kéo sang ngày có dữ liệu
        return

    paths = data.road_paths()
    incidents = concurrent_incidents(paths, data.load_period_incident_points(period.start, period.end),
                                     data.load_incident_batch_count(period.start, period.end))
    roads = metrics.per_road_stats(h, period.min_days, incidents.per_road if incidents else pd.Series(dtype=float))
    ctx = PeriodData(period, h, summary, roads, incidents, lengths)

    render_summary(ctx)
    render_heatmap(period, lengths, list(roads["road_name"]))
    render_road_table(ctx)
    render_rain(lo, lengths)


def render_period_controls(lo, hi):
    """Ngày: chọn trên lịch (mặc định ngày mới nhất có dữ liệu). Tuần: chọn trong danh sách các tuần."""
    today = date.today()
    with st.container(horizontal=True, gap="large", vertical_alignment="bottom"):
        kind = st.segmented_control("Xem theo", periods.KINDS, default=periods.DAY, key="period_kind",
                                    width="content") or periods.DAY
        if kind == periods.DAY:
            day = st.date_input("Chọn ngày", value=hi, min_value=lo, max_value=today, format="DD/MM/YYYY",
                                key="period_day", width=190, help=f"Có dữ liệu từ {lo:%d/%m/%Y} đến {hi:%d/%m/%Y}. "
                                "Bản đồ nhiệt bên dưới kéo ngang được để xem các ngày trước")
            return periods.day_period(day)
        opts = periods.week_options(lo, today, data.data_days())
        default = next((i for i, (_, text) in enumerate(opts) if "có dữ liệu" in text), 0)
        monday = st.selectbox("Chọn tuần", [d for d, _ in opts], index=default, format_func=dict(opts).get,
                              key="period_week", width=360, help="Mặc định là tuần gần nhất có dữ liệu")
        return periods.week_period(monday)


def week_note(p):
    return "" if p.kind == periods.DAY else " (chỉ xét khung giờ có dữ liệu ở ít nhất 2 ngày trong tuần)"


def render_summary(d):
    """Một dòng độ phủ + so sánh với kỳ trước, rồi 4 chỉ số chính."""
    p, h, cur = d.period, d.h, d.summary
    prev_h = metrics.with_km(data.load_hourly(p.prev_start, p.prev_end), d.lengths)
    slots = periods.hour_slots(p)
    coverage = cur["hours"] / max(len(slots), 1)
    cmp = metrics.compare_periods(h, prev_h)
    if cmp.previous:
        compare = f"so với {p.prev_label} trên khung {hours_text(cmp.common_hours)} " \
                  f"(khung cả hai kỳ đều có dữ liệu)"
    elif prev_h.empty:
        compare = f"{p.prev_label} không có dữ liệu để so sánh"
    else:
        compare = f"không so sánh được với {p.prev_label} (hai kỳ không có khung giờ nào cùng có dữ liệu)"
    st.caption(f"Có dữ liệu {cur['hours']}/{len(slots)} giờ ({vn_num(coverage * 100, 0)}%), trong khung "
               f"**{hours_text(h['hour'])}** · {compare}"
               + (" · :orange[**ít dữ liệu, các con số chỉ mang tính tham khảo**]" if coverage < LOW_COVERAGE else ""))
    context = period_context(p)
    if context:
        st.caption(context)

    worst = d.roads.iloc[0]
    by_hour = metrics.hourly_delay(h, p.min_days)
    versus = "cùng thứ tuần trước" if p.kind == periods.DAY else "tuần trước"
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Chậm thêm trung bình mỗi lượt đi", f"{fmt_min(cur['delay'])} phút",
              f"{fmt_min(cmp.delay_change, True)} phút so với {versus}" if cmp.previous else None,
              delta_color="inverse",
              help="Trung bình mỗi lần đi hết đoạn đo của một tuyến, mất thêm bao nhiêu phút so với lúc đường vắng")
    if len(by_hour):
        m2.metric("Giờ tệ nhất (mọi tuyến)", hour_range(by_hour.idxmax()),
                  f"chậm thêm {fmt_min(by_hour.max())} phút/tuyến", delta_color="off", delta_arrow="off",
                  help="Khung giờ trong ngày có số phút chậm thêm trung bình cao nhất" + week_note(p))
    else:
        m2.metric("Giờ tệ nhất (mọi tuyến)", "—", help="Chưa có khung giờ nào có dữ liệu ở ít nhất 2 ngày trong tuần")
    m3.metric(f"Tuyến tệ nhất: {worst['road_name']}", f"+{fmt_min(worst['delay'])} phút",
              f"đi TB {fmt_min(worst['travel'])} phút / {vn_num(worst['km'])} km", delta_color="off", delta_arrow="off",
              help="Tuyến có số phút chậm thêm trung bình cao nhất trong kỳ")
    inc = d.incidents
    if inc is not None and len(inc.per_road):
        m4.metric("Sự cố cùng lúc trên các tuyến (TB)", vn_num(inc.per_road.sum()),
                  f"{vn_num(inc.serious_per_road.sum())} nghiêm trọng", delta_color="off", delta_arrow="off",
                  help=f"Trung bình mỗi lần đo (10 phút) có bao nhiêu sự cố TomTom nằm trên đoạn đo của các tuyến "
                       f". Toàn Hà Nội: trung bình {vn_num(inc.city, 0)} sự cố cùng lúc. Không đếm "
                       f"số mã sự cố vì TomTom đổi mã liên tục (một vụ ùn tắc có thể mang nhiều mã). Dữ liệu sự cố "
                       f"trước 29/11/2026 không có mã nên không tính.")
    else:
        m4.metric("Sự cố cùng lúc trên các tuyến (TB)", "—",
                  help="Kỳ này không có dữ liệu sự cố (dữ liệu trước 29/11/2026 không có mã nên không tính)")


def period_context(p):
    """Một dòng: ngày lễ và mưa trong kỳ (hai thứ làm giao thông khác hẳn ngày thường)."""
    parts = []
    days = holidays.holidays_between(p.start, p.end)
    if days:
        parts.append("Ngày lễ: " + ", ".join(f"{name} ({d:%d/%m})" for d, name in days)
                     + " (đường thường vắng hơn ngày đi làm)")
    w = data.load_weather()
    w = w[(w.index >= p.start) & (w.index < min(p.end, datetime.now()))]
    if len(w):
        wet = w[w["precipitation_mm"] >= wx.WET_MM]
        rain = (f"mưa {len(wet)} giờ, tổng {vn_num(w['precipitation_mm'].sum())} mm" if len(wet)
                else "không mưa")
        parts.append(f"Thời tiết: {rain}, nhiệt độ {w['temperature_c'].min():.0f}–{w['temperature_c'].max():.0f}°C")
    return " · ".join(parts)


def render_heatmap(p, lengths, first):
    """Dòng thời gian (ngày: mỗi cột một giờ; tuần: mỗi cột một ngày), mở ra đúng ngày / tuần đang chọn.

    first: các tuyến xếp trên cùng (tệ nhất trong kỳ đang chọn); các tuyến còn lại xếp theo tên.
    """
    st.markdown("##### Bản đồ nhiệt: số phút chậm thêm của từng tuyến")
    back = TIMELINE_DAYS_BACK[p.kind]
    start = p.start - timedelta(days=back)
    end = max(p.end, datetime.combine(date.today() + timedelta(days=1), datetime.min.time()))
    h = metrics.with_km(data.load_hourly(start, end), lengths)
    order = first + sorted(set(h["road_name"]) - set(first))
    by_day = p.kind == periods.WEEK  # xem theo tuần: mỗi cột một ngày
    tl = heatmap.timeline_grid(h, order, start, end, by_day)
    st.plotly_chart(charts.timeline_chart(tl, p.start, p.end, by_day), width="stretch",
                    config={"scrollZoom": False, "displaylogo": False})
    what = "hôm qua, hôm kia…" if p.kind == periods.DAY else "các tuần trước"
    st.caption(f"**Giữ chuột và kéo ngang** để xem {what} (tối đa {back} ngày trước); bấm đúp vào biểu đồ để về "
               f"lại {p.kind.lower()} đang chọn. Xám nhạt = không có dữ liệu. Rê chuột vào ô để xem số phút "
               + ("và số giờ có dữ liệu trong ngày (ngày ít giờ đo thì số liệu chỉ để tham khảo)." if by_day
                  else "và số lần đo."))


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
                help="Khung giờ chậm thêm nhiều nhất" + week_note(p)),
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


RAIN_SMALL = 0.5        # mưa làm chậm / nhanh hơn dưới ngần này (phút) thì coi là "gần như không đổi"
RAIN_TRUST = [(20, "Khá", "#2b8a3e"), (5, "Ít dữ liệu", "#b35900"), (0, "Rất ít dữ liệu", "#c92a2a")]


def rain_verdict(diff):
    """Chênh lệch (phút) khi mưa so với khi khô -> (câu ngắn, màu nền, màu chữ)."""
    if diff != diff:
        return "Chưa có giờ mưa", "#f1f3f5", "#868e96"
    if diff >= RAIN_SMALL:
        return f"Chậm hơn {vn_num(diff)} phút", "#ffd8a8", "#b35900"
    if diff <= -RAIN_SMALL:
        return f"Nhanh hơn {vn_num(-diff)} phút", "#d0ebff", "#1864ab"
    return "Gần như không đổi", "#f1f3f5", "#495057"


def rain_trust(wet_hours):
    """Số giờ mưa đã quan sát -> (mức tin cậy, màu chữ)."""
    for least, name, color in RAIN_TRUST:
        if wet_hours >= least:
            return f"{name} ({wet_hours} giờ mưa)", color
    return f"{RAIN_TRUST[-1][1]} ({wet_hours} giờ mưa)", RAIN_TRUST[-1][2]


def rain_summary(t, days, first_day):
    """Vài câu kết luận bằng lời cho bảng mưa. t: wx.rain_table (cột road_name, raw, wet_hours)."""
    known = t.dropna(subset=["raw"])
    if known.empty:
        return []
    hours = int(known["wet_hours"].max())
    avg = float((known["raw"] * known["wet_hours"]).sum() / known["wet_hours"].sum())
    if avg >= RAIN_SMALL:
        overall = f"các tuyến **chậm hơn** bình thường trung bình khoảng **{vn_num(avg)} phút**"
    elif avg <= -RAIN_SMALL:
        overall = (f"các tuyến lại **nhanh hơn** bình thường khoảng **{vn_num(-avg)} phút** "
                   "(có thể vì ít người ra đường)")
    else:
        overall = f"các tuyến **gần như không chậm thêm** (trung bình {fmt_min(avg, True)} phút)"
    lines = [f"Trong **{hours} giờ mưa** ({days} ngày, từ {first_day:%d/%m}) mà hệ thống đã quan sát, "
             f"khi mưa {overall}."]
    slow = known[known["raw"] >= RAIN_SMALL].sort_values("raw", ascending=False).head(3)
    if len(slow):
        lines.append("Bị ảnh hưởng nhiều nhất: " + ", ".join(
            f"**{r.road_name}** (chậm hơn {vn_num(r.raw)} phút)" for r in slow.itertuples()) + ".")
    if days < wx.MIN_WET_DAYS:
        lines.append(f"⚠️ Mới có {days} ngày mưa, cần khoảng {wx.MIN_WET_DAYS} ngày mới đủ để kết luận chắc chắn: "
                     "các con số dưới đây có thể còn thay đổi nhiều.")
    return lines


def render_rain(lo, lengths):
    """Mưa làm mỗi tuyến chậm thêm bao nhiêu: so giờ mưa với giờ khô, trên toàn bộ dữ liệu (không theo kỳ)."""
    st.markdown("##### Mưa ảnh hưởng thế nào tới từng tuyến?")
    rain = data.rain_series()
    if rain is None:
        st.info("Chưa có dữ liệu thời tiết: chạy `python -m pipeline weather` (Airflow tự chạy mỗi 10 phút).")
        return
    end = datetime.combine(date.today() + timedelta(days=1), datetime.min.time())
    s = fc.hourly_series(metrics.with_km(data.load_hourly(datetime.combine(lo, datetime.min.time()), end), lengths))
    wet = wx.wet_flags(rain, s["ts"])
    if not wet.any():
        st.caption("Chưa có giờ mưa nào trùng với lúc đang thu dữ liệu giao thông.")
        return
    anomaly = s[["road_name"]].assign(anom=s["y"] - fc.expected(s, s)["expected"])
    t = wx.rain_table(anomaly, wet).sort_values("raw", ascending=False, na_position="last")
    days = wx.wet_days(s["ts"], wet)
    st.markdown("\n".join(f"- {line}" for line in rain_summary(t, days, s["ts"].min())))

    verdicts = [rain_verdict(x) for x in t["raw"]]
    trusts = [rain_trust(int(h)) for h in t["wet_hours"]]
    table = pd.DataFrame({"road_name": t["road_name"].values, "verdict": [v[0] for v in verdicts],
                          "trust": [tr[0] for tr in trusts]})
    css = pd.DataFrame({"road_name": "", "verdict": [f"background-color: {v[1]}; color: {v[2]}; font-weight: 600"
                                                     for v in verdicts],
                        "trust": [f"color: {tr[1]}" for tr in trusts]})
    st.dataframe(
        table.style.apply(lambda _: css, axis=None), hide_index=True, width="stretch",
        height=35 * (len(table) + 1) + 3,
        column_config={
            "road_name": "Tuyến đường",
            "verdict": st.column_config.TextColumn(
                "Khi mưa, tuyến này…", help="So với lúc trời khô, cùng tuyến, cùng giờ trong ngày, cùng loại ngày"),
            "trust": st.column_config.TextColumn(
                "Độ tin cậy", help="Càng nhiều giờ mưa đã quan sát thì con số càng đáng tin (từ 20 giờ: khá)"),
        })
    st.caption(f"Giờ mưa = mưa từ {vn_num(wx.WET_MM)} mm/giờ trở lên (Open-Meteo). Chênh dưới "
               f"{vn_num(RAIN_SMALL)} phút coi là gần như không đổi.")
    with st.expander("Cách tính và số liệu chi tiết"):
        used = ("đã được tính vào dự báo 3 giờ tới (tab Tổng quan)" if days >= wx.MIN_WET_DAYS else
                f"chưa tính vào dự báo 3 giờ tới, chờ đủ {wx.MIN_WET_DAYS} ngày mưa")
        st.markdown(
            "- Mỗi giờ của một tuyến được so với **mức thường gặp** của chính tuyến đó vào cùng giờ trong ngày, "
            "cùng loại ngày (ngày đi làm / ngày nghỉ). Ví dụ 8h sáng thứ Hai luôn đông, nên chỉ so với các 8h "
            "sáng ngày đi làm khác.\n"
            "- **Chênh khi mưa** = (giờ mưa chậm hơn mức thường gặp bao nhiêu) − (giờ khô chậm hơn mức thường gặp "
            "bao nhiêu).\n"
            f"- **Ảnh hưởng dùng cho dự báo**: như trên nhưng thu nhỏ về 0 khi ít giờ mưa (coi như có thêm "
            f"{wx.RAIN_SHRINK:.0f} giờ mưa không chậm thêm), để vài giờ mưa lẻ không làm dự báo lệch; hiện "
            f"{used}.\n"
            "- Thời tiết lấy một điểm giữa nội thành, nên mưa rào cục bộ có thể không khớp từng tuyến.")

        def signed(x):  # "+0,4"; số rất gần 0 hiện "0,0" thay vì "-0,0"
            return "—" if x != x else fmt_min(0.0 if abs(x) < 0.05 else x, True)

        st.dataframe(pd.DataFrame({
            "Tuyến đường": t["road_name"].values,
            "Lúc mưa (phút so với thường gặp)": t["wet_anom"].map(signed).values,
            "Lúc khô (phút so với thường gặp)": t["dry_anom"].map(signed).values,
            "Chênh khi mưa": t["raw"].map(signed).values,
            "Ảnh hưởng dùng cho dự báo": t["effect"].map(signed).values,
            "Giờ mưa / giờ có dữ liệu": [f"{w} / {w + d}" for w, d in zip(t["wet_hours"], t["dry_hours"])],
        }), hide_index=True, width="stretch")
