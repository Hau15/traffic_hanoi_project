"""Tab Tổng quan: tình hình hiện tại của các tuyến, so với cùng giờ hôm qua."""
import streamlit as st

from analytics.incidents import INCIDENT_NEAR_M, SERIOUS, incidents_per_road
from analytics.metrics import SLOW_MIN, with_minutes
from dashboard import charts, data
from dashboard.format import fmt_min, vn_num, vn_time

LENGTH_NOTE = ("Thời gian tính trên đoạn đường mà API đo (độ dài ghi trong bảng). Với 4 tuyến nguồn HERE, "
               "độ dài là tổng các đoạn cùng tên nên có thể gồm cả hai chiều.")


def render(current):
    """current: lần đo mới nhất của từng tuyến, đã qua analytics.metrics.add_status."""
    lengths = data.road_lengths()
    inc = data.load_incident_points()
    paths = data.road_paths()
    per_road = incidents_per_road(paths, inc)
    serious_road = incidents_per_road(paths, inc[inc["magnitude_of_delay"] == SERIOUS]) if not inc.empty else per_road
    df = with_minutes(current, lengths).assign(
        incidents=lambda d: d["road_name"].map(per_road).fillna(0).astype(int),
        pct=lambda d: (d["ratio"] * 100).round(0)).sort_values("delay", ascending=False)
    timed = df[df["km"].notna()]  # tuyến chưa có hình dạng đường thì chưa tính được số phút

    st.caption(f"Phạm vi: {len(df)} tuyến đường chính được theo dõi. Số phút = thời gian đi hết đoạn đường mà API đo "
               "(độ dài ở cột Dài), so với lúc đường vắng.")
    render_yesterday(timed, df["record_time"].max(), lengths)
    render_metrics(df, timed, inc, serious_road)
    st.plotly_chart(charts.delay_bar_chart(timed.sort_values("delay")), width="stretch")
    render_table(df)
    st.caption(LENGTH_NOTE)


def render_yesterday(timed, latest, lengths):
    yesterday, ref = data.load_same_time_yesterday(latest.floor("10min"))
    if yesterday.empty:
        return
    y = with_minutes(yesterday, lengths)
    both = timed.merge(y[["road_name", "delay"]], on="road_name", suffixes=("", "_y"))
    if len(both):
        diff = both["delay"].mean() - both["delay_y"].mean()
        trend = "nhiều hơn" if diff > 0.05 else "ít hơn" if diff < -0.05 else "tương đương"
        st.caption(f"So với cùng giờ hôm qua ({vn_time(ref)}, {len(both)} tuyến có dữ liệu): mỗi tuyến đang chậm thêm "
                   f"trung bình {fmt_min(both['delay'].mean())} phút, {trend} hôm qua "
                   f"({fmt_min(both['delay_y'].mean())} phút). Xem thống kê theo kỳ ở tab Lịch sử.")


def render_metrics(df, timed, inc, serious_road):
    worst = timed.iloc[0] if len(timed) else None
    slow = int((timed["delay"] >= SLOW_MIN).sum())
    c1, c2, c3, c4 = st.columns(4)
    if worst is not None:
        c1.metric(f"Chậm nhất: {worst['road_name']}", f"+{fmt_min(worst['delay'])} phút",
                  f"đi {fmt_min(worst['travel'])} phút / {vn_num(worst['km'])} km "
                  f"(lúc vắng {fmt_min(worst['normal'])})", delta_color="off", delta_arrow="off",
                  help="Tuyến đang mất thêm nhiều phút nhất so với lúc đường vắng")
    c2.metric(f"Tuyến đang chậm thêm ≥ {SLOW_MIN} phút", f"{slow}/{len(timed)}",
              help=f"Số tuyến mà đi hết đoạn đo đang mất thêm từ {SLOW_MIN} phút trở lên so với lúc đường vắng")
    c3.metric("Chậm thêm trung bình mỗi tuyến", f"{fmt_min(timed['delay'].mean())} phút",
              help="Trung bình số phút chậm thêm của các tuyến lúc này")
    on_road = df[df["incidents"] > 0]
    c4.metric("Sự cố trên các tuyến theo dõi", int(df["incidents"].sum()),
              help=(("Đang có sự cố trên: " + ", ".join(f"{r} ({n})" for r, n in
                                                         zip(on_road["road_name"], on_road["incidents"])) + ". ")
                    if len(on_road) else "")
                   + f"Trong đó {int(serious_road.sum())} sự cố nghiêm trọng. Toàn Hà Nội đang có {len(inc)} sự cố "
                     "(xem tab Sự cố).")


def render_table(df):
    st.dataframe(
        df.assign(
            km_text=df["km"].map(lambda x: vn_num(x) if x == x else "—"),
            travel_text=df["travel"].map(fmt_min), normal_text=df["normal"].map(fmt_min),
            delay_text=df["delay"].map(lambda x: fmt_min(x, True)),
            updated=df["record_time"].map(vn_time),
            source=df["api_source"].map({"here": "HERE"}).fillna("TomTom"))[
            ["road_name", "travel_text", "normal_text", "delay_text", "km_text", "pct", "status",
             "current_speed", "free_flow_speed", "incidents", "source", "updated"]],
        hide_index=True, width="stretch",
        column_config={
            "road_name": "Tuyến đường",
            "status": st.column_config.TextColumn(
                "Mức (theo % tốc độ)",
                help="Xếp mức theo % tốc độ bình thường. Tuyến dài có thể chậm thêm nhiều phút dù vẫn 'thông thoáng'"),
            "travel_text": st.column_config.TextColumn("Đi mất (phút)"),
            "normal_text": st.column_config.TextColumn("Lúc vắng (phút)", help="Thời gian đi khi đường vắng"),
            "delay_text": st.column_config.TextColumn("Chậm thêm (phút)"),
            "km_text": st.column_config.TextColumn("Dài (km)", help="Độ dài đoạn đường mà API đo"),
            "current_speed": st.column_config.NumberColumn("Tốc độ hiện tại (km/h)", format="%d"),
            "free_flow_speed": st.column_config.NumberColumn("Tốc độ lúc vắng (km/h)", format="%d"),
            "pct": st.column_config.NumberColumn("% tốc độ bình thường", format="%d%%"),
            "incidents": st.column_config.NumberColumn(
                "Sự cố trên tuyến", format="%d",
                help=f"Số sự cố TomTom nằm cách đoạn đường đo không quá {INCIDENT_NEAR_M} m"),
            "source": "Nguồn",
            "updated": "Cập nhật",
        },
    )
