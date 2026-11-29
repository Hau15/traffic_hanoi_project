import os

import mysql.connector
import pandas as pd
import plotly.express as px
import pydeck as pdk
import streamlit as st

st.set_page_config(page_title="Giao thông Hà Nội", layout="wide")

REFRESH = "60s"
FREE, SLOW = 0.7, 0.4  # ngưỡng tốc độ / tốc độ tối đa

COLORS = {"Thông thoáng": "#2e9e5b", "Chậm": "#e0a100", "Ùn tắc": "#d64545"}
RGB = {k: [int(v[i:i + 2], 16) for i in (1, 3, 5)] for k, v in COLORS.items()}

COORDS = {
    "Vành Đai 3 trên cao (Mai Dịch)": (21.0366, 105.7780),
    "Cầu Thanh Trì (Hoàng Mai)": (20.9855, 105.9038),
    "Đại lộ Thăng Long (Nam Từ Liêm)": (21.0118, 105.7667),
    "Quốc lộ 1A (Cầu Giẽ)": (20.8920, 105.8920),
    "Cầu Nhật Tân (Tây Hồ)": (21.0933, 105.8200),
    "Cầu Chương Dương": (21.0385, 105.8584),
    "Giải Phóng (Hoàng Mai)": (20.9900, 105.8420),
    "Kim Mã (Ba Đình)": (21.0310, 105.8200),
    "Minh Khai (Hai Bà Trưng)": (20.9950, 105.8600),
    "Nguyễn Trãi (Thanh Xuân)": (20.9980, 105.8100),
    "Phạm Văn Đồng (Bắc Từ Liêm)": (21.0500, 105.7800),
    "Trường Chinh (Ngã Tư Sở)": (21.0000, 105.8300),
    "Trần Duy Hưng (Cầu Giấy)": (21.0120, 105.8000),
    "Tây Sơn (Đống Đa)": (21.0100, 105.8250),
    "Đường Láng": (21.0200, 105.8150),
    "Tôn Đức Thắng": (21.0250, 105.8350),
}
CENTER = (21.0285, 105.8542)


def query(sql):
    conn = mysql.connector.connect(
        host=os.getenv("DB_HOST", "localhost"),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", "root"),
        database=os.getenv("DB_NAME", "traffic_db"),
    )
    try:
        return pd.read_sql(sql, conn)
    finally:
        conn.close()


@st.cache_data(ttl=30)
def load_current():
    return query("""
        SELECT f.road_name, f.current_speed, f.free_flow_speed, f.travel_time, f.record_time
        FROM fact_flow f
        JOIN (SELECT road_name, MAX(record_time) AS max_time
              FROM fact_flow GROUP BY road_name) latest
          ON f.road_name = latest.road_name AND f.record_time = latest.max_time
    """)


@st.cache_data(ttl=30)
def load_history(hours):
    return query(f"""
        SELECT road_name, current_speed, travel_time, record_time
        FROM fact_flow
        WHERE record_time >= (SELECT MAX(record_time) - INTERVAL {int(hours)} HOUR FROM fact_flow)
        ORDER BY record_time
    """)


@st.cache_data(ttl=30)
def load_incidents():
    return query("""
        SELECT l.from_road, l.to_road, f.delay
        FROM fact_traffic f
        JOIN dim_location l ON f.location_id = l.location_id
        JOIN dim_time t ON f.time_id = t.time_id
        WHERE t.record_time = (SELECT MAX(record_time) FROM dim_time)
        ORDER BY f.delay DESC LIMIT 5
    """)


def status_of(ratio):
    if ratio >= FREE:
        return "Thông thoáng"
    return "Chậm" if ratio >= SLOW else "Ùn tắc"


def prepare(df):
    df = df.copy()
    df["ratio"] = (df["current_speed"] / df["free_flow_speed"]).where(df["free_flow_speed"] > 0, 1.0)
    df["status"] = df["ratio"].apply(status_of)
    return df


def tab_overview(df):
    c1, c2, c3 = st.columns(3)
    c1.metric("Số tuyến đường", len(df))
    c2.metric("Tốc độ trung bình", f"{df['current_speed'].mean():.1f} km/h")
    c3.metric("Số điểm ùn tắc", int((df["status"] == "Ùn tắc").sum()))

    left, right = st.columns([1, 2])
    with left:
        counts = df["status"].value_counts().reset_index()
        counts.columns = ["Trạng thái", "Số lượng"]
        fig = px.pie(counts, names="Trạng thái", values="Số lượng", hole=0.4,
                     color="Trạng thái", color_discrete_map=COLORS)
        fig.update_layout(height=320, margin=dict(t=30, b=0, l=0, r=0))
        st.plotly_chart(fig, width="stretch")
    with right:
        n = st.slider("Số tuyến chậm nhất", 3, 10, 5)
        worst = df.nsmallest(n, "current_speed")
        fig = px.bar(worst, x="current_speed", y="road_name", orientation="h",
                     color="status", color_discrete_map=COLORS,
                     labels={"current_speed": "Tốc độ (km/h)", "road_name": ""})
        fig.update_layout(height=280, margin=dict(t=10, b=0, l=0, r=0),
                          showlegend=False, yaxis={"categoryorder": "total descending"})
        st.plotly_chart(fig, width="stretch")

    st.dataframe(
        df.sort_values("current_speed")[["road_name", "current_speed", "free_flow_speed",
                                         "travel_time", "status", "record_time"]],
        hide_index=True, width="stretch",
        column_config={
            "road_name": "Tuyến đường",
            "current_speed": "Tốc độ (km/h)",
            "free_flow_speed": "Tối đa (km/h)",
            "travel_time": "Thời gian (giây)",
            "status": "Trạng thái",
            "record_time": "Thời điểm",
        },
    )


def tab_history(hist):
    metric = st.radio("Chỉ số", ["Tốc độ", "Thời gian di chuyển"], horizontal=True)
    col, label = ("current_speed", "km/h") if metric == "Tốc độ" else ("travel_time", "giây")
    roads = sorted(hist["road_name"].unique())
    chosen = st.multiselect("Tuyến đường", roads, default=roads[:5])
    data = hist[hist["road_name"].isin(chosen)]
    if data.empty:
        st.info("Không có dữ liệu.")
        return
    fig = px.line(data, x="record_time", y=col, color="road_name",
                  labels={"record_time": "Thời gian", col: label, "road_name": "Tuyến đường"})
    fig.update_layout(height=420, margin=dict(t=10, b=0, l=0, r=0))
    st.plotly_chart(fig, width="stretch")


def tab_map(df):
    df = df.copy()
    pos = df["road_name"].map(lambda r: COORDS.get(r, CENTER))
    df["lat"], df["lon"] = pos.str[0], pos.str[1]
    df["color"] = df["status"].map(RGB)
    layer = pdk.Layer("ScatterplotLayer", df, get_position=["lon", "lat"],
                      get_fill_color="color", get_radius=400, radius_min_pixels=8, pickable=True)
    deck = pdk.Deck(
        layers=[layer],
        initial_view_state=pdk.ViewState(latitude=CENTER[0], longitude=CENTER[1], zoom=11.5),
        map_style="light",
        tooltip={"text": "{road_name}\nTốc độ: {current_speed} km/h\nTối đa: {free_flow_speed} km/h"},
    )
    st.pydeck_chart(deck, width="stretch")
    st.caption("Xanh: thông thoáng  |  Vàng: chậm  |  Đỏ: ùn tắc")


def tab_incidents(inc):
    if inc.empty or inc["delay"].max() == 0:
        st.success("Hiện không ghi nhận sự cố kẹt xe bất thường.")
        return
    st.dataframe(inc, hide_index=True, width="stretch",
                 column_config={"from_road": "Từ đường", "to_road": "Đến đường",
                                "delay": "Độ trễ (giây)"})


@st.fragment(run_every=REFRESH)
def dashboard():
    current = load_current()
    if current.empty:
        st.warning("Chưa có dữ liệu trong cơ sở dữ liệu.")
        return
    current = prepare(current)
    st.caption(f"Cập nhật lúc: {current['record_time'].max()}")

    t1, t2, t3, t4 = st.tabs(["Tổng quan", "Lịch sử", "Bản đồ", "Sự cố"])
    with t1:
        tab_overview(current)
    with t2:
        tab_history(load_history(24))
    with t3:
        tab_map(current)
    with t4:
        tab_incidents(load_incidents())


st.title("Giám sát giao thông Hà Nội")
dashboard()