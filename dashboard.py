import json
import math
import os
import unicodedata

import mysql.connector
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import pydeck as pdk
import streamlit as st

from roads import ALL_ROADS, HANOI_CENTER

st.set_page_config(page_title="Giao thông Hà Nội", layout="wide")

REFRESH = "60s"

# Trạng thái theo tỉ lệ tốc độ hiện tại / tốc độ khi đường vắng (thang 4 mức như TomTom, Google Maps)
LEVELS = [  # (ngưỡng dưới, tên, màu)
    (0.75, "Thông thoáng", "#2e9e5b"),
    (0.50, "Chậm", "#e0a100"),
    (0.25, "Ùn tắc", "#e8590c"),
    (0.00, "Tắc nghẽn", "#c92a2a"),
]
COLORS = {name: color for _, name, color in LEVELS}
CONGESTED = {"Ùn tắc", "Tắc nghẽn"}  # tỉ lệ < 0.5
INCIDENT_RGB = [124, 58, 237]  # tím: tách biệt với dải màu của tuyến đường


def vn_num(value, decimals=1):
    """29.5 -> "29,5"; 1234 -> "1.234" (dấu phẩy thập phân, dấu chấm hàng nghìn)."""
    text = f"{value:,.{decimals}f}"
    return text.replace(",", "_").replace(".", ",").replace("_", ".")


def vn_time(ts):
    return f"{pd.Timestamp(ts):%H:%M %d/%m}"


def rgb_hex(rgb):
    return "#" + "".join(f"{c:02x}" for c in rgb)


def hex_to_rgb(color):
    return [int(color[i:i + 2], 16) for i in (1, 3, 5)]


# Mốc màu cho dải màu liên tục trên bản đồ: tỉ lệ -> màu
_GRADIENT = [(0.25, hex_to_rgb("#c92a2a")), (0.50, hex_to_rgb("#e8590c")),
             (0.75, hex_to_rgb("#e0a100")), (1.00, hex_to_rgb("#2e9e5b"))]


def ratio_to_rgb(ratio):
    """Nội suy màu theo tỉ lệ tốc độ, để phân biệt cả các tuyến cùng trạng thái."""
    if ratio <= _GRADIENT[0][0]:
        return _GRADIENT[0][1]
    for (r0, c0), (r1, c1) in zip(_GRADIENT, _GRADIENT[1:]):
        if ratio <= r1:
            t = (ratio - r0) / (r1 - r0)
            return [round(a + (b - a) * t) for a, b in zip(c0, c1)]
    return _GRADIENT[-1][1]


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
        SELECT f.road_name, f.current_speed, f.free_flow_speed, f.travel_time, f.record_time, f.api_source
        FROM fact_flow f
        JOIN (SELECT road_name, MAX(record_time) AS max_time
              FROM fact_flow GROUP BY road_name) latest
          ON f.road_name = latest.road_name AND f.record_time = latest.max_time
    """)


@st.cache_data(ttl=30)
def load_history(hours):
    return query(f"""
        SELECT road_name, current_speed, free_flow_speed, record_time
        FROM fact_flow
        WHERE record_time >= (SELECT MAX(record_time) - INTERVAL {int(hours)} HOUR FROM fact_flow)
        ORDER BY record_time
    """)


@st.cache_data(ttl=30)
def load_incidents():
    return query("""
        SELECT l.from_road, l.to_road, f.magnitude_of_delay, f.delay, f.length, t.record_time
        FROM fact_traffic f
        JOIN dim_location l ON f.location_id = l.location_id
        JOIN dim_time t ON f.time_id = t.time_id
        WHERE t.record_time = (SELECT MAX(record_time) FROM dim_time)
    """)


@st.cache_data(ttl=60)  # cùng chu kỳ làm mới: hình dạng đổi thì bản đồ cập nhật ngay
def load_geometry():
    return query("SELECT road_name, paths FROM road_geometry")


@st.cache_data(ttl=30)
def load_incident_points():
    return query("""
        SELECT l.from_road, l.to_road, f.delay, f.magnitude_of_delay, f.length, f.lat, f.lon
        FROM fact_traffic f
        JOIN dim_location l ON f.location_id = l.location_id
        JOIN dim_time t ON f.time_id = t.time_id
        WHERE t.record_time = (SELECT MAX(record_time) FROM dim_time)
          AND f.lat IS NOT NULL
    """)


def road_paths():
    """Mỗi đoạn của mỗi tuyến một dòng: road_name, path (list [lon, lat])."""
    geo = load_geometry()
    return geo.assign(path=geo["paths"].map(json.loads)).explode("path")[["road_name", "path"]].dropna()


INCIDENT_NEAR_M = 60  # sự cố cách đoạn đường đo không quá ngần này mét thì tính là "trên tuyến"


def incidents_per_road(paths, inc):
    """Đếm sự cố (theo điểm giữa) nằm trên từng tuyến, dựa vào khoảng cách tới đoạn đường đo."""
    if paths.empty or inc.empty:
        return pd.Series(dtype=int)
    kx, ky = 111_320 * math.cos(math.radians(HANOI_CENTER[0])), 110_540  # độ -> mét
    px_, py_ = inc["lon"].to_numpy() * kx, inc["lat"].to_numpy() * ky
    counts = {}
    for road, group in paths.groupby("road_name"):
        segs = [np.hstack([a[:-1], a[1:]]) for a in map(np.asarray, group["path"]) if len(a) >= 2]
        if not segs:
            continue
        x1, y1, x2, y2 = (np.vstack(segs) * [kx, ky, kx, ky]).T
        dx, dy = x2 - x1, y2 - y1
        t = ((px_[:, None] - x1) * dx + (py_[:, None] - y1) * dy) / np.maximum(dx * dx + dy * dy, 1e-9)
        t = t.clip(0, 1)
        dist = np.hypot(px_[:, None] - (x1 + t * dx), py_[:, None] - (y1 + t * dy)).min(axis=1)
        counts[road] = int((dist <= INCIDENT_NEAR_M).sum())
    return pd.Series(counts)


def status_of(ratio):
    for threshold, name, _ in LEVELS:
        if ratio >= threshold:
            return name
    return LEVELS[-1][1]


def prepare(df):
    df = df.copy()
    df["ratio"] = (df["current_speed"] / df["free_flow_speed"]).where(df["free_flow_speed"] > 0, 1.0).clip(0, 1)
    df["status"] = df["ratio"].apply(status_of)
    return df


def tab_overview(df):
    inc = load_incident_points()
    per_road = incidents_per_road(road_paths(), inc)
    df = df.assign(incidents=df["road_name"].map(per_road).fillna(0).astype(int),
                   pct=(df["ratio"] * 100).round(0)).sort_values("ratio")
    congested = int(df["status"].isin(CONGESTED).sum())
    serious = int((inc["magnitude_of_delay"] == 3).sum()) if not inc.empty else 0

    st.caption(f"Phạm vi: {len(df)} tuyến đường chính được theo dõi tốc độ. "
               "Sự cố được thống kê trên toàn khu vực Hà Nội (chi tiết ở tab Sự cố).")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Tuyến đang theo dõi", len(df))
    c2.metric("Tốc độ trung bình", f"{vn_num(df['current_speed'].mean())} km/h")
    c3.metric("Tuyến bị ùn tắc", f"{congested}/{len(df)}",
              help="Tuyến có tốc độ dưới 50% tốc độ bình thường (khi đường vắng).")
    c4.metric("Sự cố nghiêm trọng (toàn Hà Nội)", serious,
              help="Theo TomTom, trên toàn khu vực Hà Nội, không chỉ các tuyến đang theo dõi.")

    # Cả 16 tuyến, xếp theo % tốc độ bình thường (tệ nhất ở trên), màu theo cùng dải màu với bản đồ
    chart = df.sort_values("ratio", ascending=False)
    labels = [f"{p:.0f}%  ·  {c}/{f} km/h" for p, c, f in
              zip(chart["pct"], chart["current_speed"], chart["free_flow_speed"])]
    fig = go.Figure(go.Bar(
        x=chart["pct"], y=chart["road_name"], orientation="h",
        marker_color=[rgb_hex(ratio_to_rgb(r)) for r in chart["ratio"]],
        text=labels, textposition="outside", cliponaxis=False,
        customdata=chart[["status", "current_speed", "free_flow_speed"]],
        hovertemplate="<b>%{y}</b><br>%{customdata[0]} · %{x:.0f}% tốc độ bình thường"
                      "<br>Hiện tại %{customdata[1]} km/h, bình thường %{customdata[2]} km/h<extra></extra>",
    ))
    for threshold, name in ((50, "Ùn tắc"), (75, "Chậm")):
        fig.add_vline(x=threshold, line_dash="dot", line_color="#999",
                      annotation_text=f"{threshold}%", annotation_position="top")
    fig.update_layout(
        height=36 + 26 * len(chart), margin=dict(t=30, b=10, l=0, r=130), bargap=0.3,
        xaxis=dict(range=[0, 100], ticksuffix="%", title="Tốc độ hiện tại so với khi đường vắng"),
        yaxis=dict(title=""), separators=",.",
    )
    st.plotly_chart(fig, width="stretch")

    st.dataframe(
        df.assign(updated=df["record_time"].map(vn_time),
                  source=df["api_source"].map({"here": "HERE"}).fillna("TomTom"))[
            ["road_name", "status", "pct", "current_speed", "free_flow_speed", "incidents", "source", "updated"]],
        hide_index=True, width="stretch",
        column_config={
            "road_name": "Tuyến đường",
            "status": "Trạng thái",
            # NumberColumn thay cho ProgressColumn: thanh tiến trình chỉ có một màu (đỏ),
            # dễ hiểu nhầm là tuyến nào cũng tệ. Màu theo mức nằm ở biểu đồ phía trên.
            "pct": st.column_config.NumberColumn(
                "% tốc độ bình thường", format="%d%%",
                help="Tốc độ hiện tại chia cho tốc độ khi đường vắng"),
            "current_speed": st.column_config.NumberColumn("Tốc độ hiện tại (km/h)", format="%d"),
            "free_flow_speed": st.column_config.NumberColumn(
                "Tốc độ bình thường (km/h)", format="%d", help="Tốc độ khi đường vắng (free-flow)"),
            "incidents": st.column_config.NumberColumn(
                "Sự cố trên tuyến", format="%d",
                help=f"Số sự cố TomTom nằm cách đoạn đường đo không quá {INCIDENT_NEAR_M} m"),
            "source": "Nguồn",
            "updated": "Cập nhật",
        },
    )


def tab_history(hist):
    hist = hist.assign(pct=(hist["current_speed"] / hist["free_flow_speed"] * 100)
                       .where(hist["free_flow_speed"] > 0).clip(upper=100))
    metric = st.radio("Chỉ số", ["% tốc độ bình thường", "Tốc độ (km/h)"], horizontal=True)
    col, label = ("pct", "% tốc độ bình thường") if metric.startswith("%") else ("current_speed", "km/h")
    roads = sorted(hist["road_name"].unique())
    chosen = st.multiselect("Tuyến đường", roads, default=roads[:5])
    data = hist[hist["road_name"].isin(chosen)]
    if data.empty:
        st.info("Không có dữ liệu.")
        return
    fig = px.line(data, x="record_time", y=col, color="road_name",
                  labels={"record_time": "Thời gian", col: label, "road_name": "Tuyến đường"})
    fig.update_layout(height=460, margin=dict(t=10, b=0, l=0, r=0), separators=",.",
                      xaxis=dict(tickformat="%H:%M\n%d/%m"),
                      legend=dict(orientation="h", yanchor="top", y=-0.2, title_text=""))
    st.plotly_chart(fig, width="stretch")


# Streamlit hiển thị giá trị trong tooltip dưới dạng chữ thuần (HTML bị escape), nên
# định dạng nằm trong khuôn TOOLTIP còn mỗi lớp chỉ cung cấp các trường chữ chung tên.
TIP_FIELDS = ["tip_title", "tip_1", "tip_2", "tip_3"]
TOOLTIP = {
    "html": "<b style='font-size:14px'>{tip_title}</b><br/>{tip_1}<br/>{tip_2}"
            "<br/><span style='opacity:.65'>{tip_3}</span>",
    "style": {"backgroundColor": "white", "color": "#222", "fontSize": "13px", "lineHeight": "1.5",
              "padding": "8px 12px", "borderRadius": "6px", "maxWidth": "340px",
              "boxShadow": "0 2px 10px rgba(0,0,0,.25)"},
}

# Mức độ ảnh hưởng của sự cố theo TomTom (magnitudeOfDelay), theo thứ tự hiển thị:
# các sự cố đang gây kẹt xe (3 > 2 > 1) trước, rồi tới 4 = đóng đường / công trình
# kéo dài (TomTom không ước tính thời gian trễ, thường kéo dài nhiều ngày), cuối cùng 0.
MAGNITUDE = {3: "Nghiêm trọng", 2: "Vừa", 1: "Nhẹ", 4: "Đóng đường / kéo dài", 0: "Chưa rõ"}
SEVERITY_RANK = {m: i for i, m in enumerate(MAGNITUDE)}


def road_tooltip(row):
    source = {"here": "HERE", "tomtom": "TomTom"}.get(row["api_source"], "TomTom")
    return pd.Series({
        "tip_title": row["road_name"],
        "tip_1": f"{row['status']} · đạt {row['ratio']:.0%} tốc độ bình thường",
        "tip_2": f"Tốc độ hiện tại {row['current_speed']} km/h (bình thường {row['free_flow_speed']} km/h)",
        "tip_3": f"Nguồn {source} · cập nhật {vn_time(row['record_time'])}",
    })


def incident_tooltip(row):
    delay = f"Làm chậm thêm khoảng {max(1, round(row['delay'] / 60))} phút" if row["delay"] else "Chưa ước tính thời gian trễ"
    return pd.Series({
        "tip_title": f"Sự cố · {MAGNITUDE.get(row['magnitude_of_delay'], 'Chưa rõ')}",
        "tip_1": f"{row['from_road'] or '?'} → {row['to_road'] or '?'}",
        "tip_2": delay,
        "tip_3": f"Đoạn ảnh hưởng dài {int(row['length'] or 0):,} m".replace(",", "."),
    })


def map_legend():
    stops = ", ".join(f"rgb({r},{g},{b}) {(ratio - 0.25) / 0.75:.0%}" for ratio, (r, g, b) in _GRADIENT)
    swatch = "display:inline-block;width:12px;height:12px;border-radius:50%;vertical-align:middle;margin-right:4px"
    st.markdown(f"""
<div style="display:flex;flex-wrap:wrap;gap:24px;align-items:center;font-size:0.85rem">
  <div>
    <div style="width:260px;height:10px;border-radius:5px;background:linear-gradient(to right, {stops})"></div>
    <div style="display:flex;justify-content:space-between;width:260px;opacity:.75">
      <span>≤25%</span><span>50%</span><span>75%</span><span>100%</span>
    </div>
    <div style="opacity:.75">Tốc độ hiện tại so với khi đường vắng</div>
  </div>
  <div><span style="{swatch};background:rgb({','.join(map(str, INCIDENT_RGB))})"></span>Sự cố (to = trễ nhiều)</div>
</div>""", unsafe_allow_html=True)


def tab_map(df):
    df = df.copy()
    df["color"] = df["ratio"].map(ratio_to_rgb)
    df[TIP_FIELDS] = df.apply(road_tooltip, axis=1)

    # Mỗi tuyến có thể gồm nhiều đoạn (HERE trả về nhiều link) -> mỗi đoạn một dòng
    geo = road_paths()
    paths = df.merge(geo, on="road_name")
    no_shape = df[~df["road_name"].isin(geo["road_name"])]
    known = no_shape["road_name"].isin(ALL_ROADS)
    unknown = no_shape[~known]
    no_shape = no_shape[known].copy()
    no_shape["lat"] = no_shape["road_name"].map(lambda r: ALL_ROADS[r][0])
    no_shape["lon"] = no_shape["road_name"].map(lambda r: ALL_ROADS[r][1])

    show_incidents = st.toggle("Hiện sự cố giao thông", value=True)

    # Viền tối dưới đường màu giúp tuyến đường nổi trên nền bản đồ
    # Chỉ gửi các cột cần vẽ sang trình duyệt (pydeck hiểu chuỗi là biểu thức, nên
    # độ rộng đặt bằng mét + width_min_pixels thay cho width_units="pixels").
    paths = paths[["path", "color"] + TIP_FIELDS]
    no_shape = no_shape[["lat", "lon", "color"] + TIP_FIELDS]
    layers = [
        pdk.Layer("PathLayer", paths, get_path="path", get_color=[40, 40, 40, 160],
                  get_width=40, width_min_pixels=9, cap_rounded=True, joint_rounded=True),
        pdk.Layer("PathLayer", paths, get_path="path", get_color="color", get_width=25,
                  width_min_pixels=6, cap_rounded=True, joint_rounded=True, pickable=True,
                  auto_highlight=True, highlight_color=[255, 255, 255, 90]),
        # Tuyến chưa có hình dạng đoạn đường: vẽ tạm bằng chấm tại điểm đo
        pdk.Layer("ScatterplotLayer", no_shape, get_position=["lon", "lat"], get_fill_color="color",
                  get_line_color=[40, 40, 40], stroked=True, line_width_min_pixels=1,
                  get_radius=250, radius_min_pixels=6, pickable=True),
    ]
    if show_incidents:
        inc = load_incident_points()
        if not inc.empty:
            inc[TIP_FIELDS] = inc.apply(incident_tooltip, axis=1)
            inc["radius"] = (inc["delay"].fillna(0).clip(lower=0) ** 0.5 * 12).clip(60, 600)
            inc = inc[["lat", "lon", "radius"] + TIP_FIELDS]
            # Vẽ dưới cùng để chấm sự cố không che mất màu tuyến đường
            layers.insert(0, pdk.Layer(
                "ScatterplotLayer", inc, get_position=["lon", "lat"], get_radius="radius",
                radius_min_pixels=3, radius_max_pixels=14, get_fill_color=INCIDENT_RGB + [110],
                get_line_color=[255, 255, 255], stroked=True, line_width_min_pixels=1, pickable=True))

    deck = pdk.Deck(
        layers=layers,
        initial_view_state=pdk.ViewState(latitude=HANOI_CENTER[0], longitude=HANOI_CENTER[1], zoom=11.5),
        map_style="light",
        tooltip=TOOLTIP,
    )
    st.pydeck_chart(deck, width="stretch", height=560)
    map_legend()
    if not unknown.empty:
        st.caption("Chưa có tọa độ trong roads.py: " + ", ".join(unknown["road_name"]))


def fold(text):
    """Chữ thường, bỏ dấu: để tìm "giai phong" vẫn ra "Giải Phóng"."""
    text = unicodedata.normalize("NFD", str(text or "").lower().replace("đ", "d"))
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def tab_incidents(inc):
    if inc.empty:
        st.success("Hiện không ghi nhận sự cố giao thông nào.")
        return

    inc = inc.copy()
    inc["magnitude_of_delay"] = inc["magnitude_of_delay"].fillna(0).astype(int)
    inc["delay"] = inc["delay"].fillna(0)
    inc["level"] = inc["magnitude_of_delay"].map(MAGNITUDE).fillna("Chưa rõ")
    inc["rank"] = inc["magnitude_of_delay"].map(SEVERITY_RANK).fillna(len(MAGNITUDE))
    # 0 giây nghĩa là TomTom chưa ước tính -> hiện "—" thay vì "0 phút"/"None"
    inc["delay_text"] = inc["delay"].map(lambda d: f"{d / 60:.1f}".replace(".", ",") if d > 0 else "—")

    st.caption("Phạm vi: toàn khu vực Hà Nội theo TomTom (kinh độ 105,50–106,20, vĩ độ 20,80–21,30), "
               "không chỉ các tuyến đang theo dõi ở tab Tổng quan.")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Tổng sự cố", len(inc))
    c2.metric("Đóng đường / kéo dài", int((inc["magnitude_of_delay"] == 4).sum()))
    c3.metric("Nghiêm trọng", int((inc["magnitude_of_delay"] == 3).sum()))
    c4.metric("Tổng thời gian trễ", f"{vn_num(inc['delay'].sum() / 60, 0)} phút",
              help="Cộng dồn thời gian trễ TomTom ước tính cho từng sự cố (không gồm đóng đường).")

    counts = inc["level"].value_counts()
    levels = [name for name in MAGNITUDE.values() if name in counts]
    chosen = st.pills("Mức độ", levels, selection_mode="multi", default=levels, key="incident_levels",
                      format_func=lambda name: f"{name} ({counts[name]})")
    keyword = st.text_input("Tìm theo tên đường", key="incident_search",
                            placeholder="vd: Giải Phóng, la thanh…")

    view = inc[inc["level"].isin(chosen or [])]
    if keyword.strip():
        needle = fold(keyword.strip())
        view = view[(view["from_road"].map(fold) + " " + view["to_road"].map(fold)).str.contains(needle, regex=False)]
    view = view.sort_values(["rank", "delay", "length"], ascending=[True, False, False])

    st.caption(f"Hiển thị {len(view)}/{len(inc)} sự cố · cập nhật lúc {vn_time(inc['record_time'].max())}")
    if view.empty:
        st.info("Không có sự cố nào khớp bộ lọc.")
        return
    st.dataframe(
        view[["level", "from_road", "to_road", "delay_text", "length"]],
        hide_index=True, width="stretch", height=min(38 + 35 * len(view), 560),
        column_config={
            "level": "Mức độ",
            "from_road": "Từ đường",
            "to_road": "Đến đường",
            "delay_text": st.column_config.TextColumn(
                "Trễ (phút)", help="—: TomTom chưa ước tính (thường là đóng đường / công trình)"),
            "length": st.column_config.NumberColumn("Dài (m)", format="%d"),
        },
    )


@st.fragment(run_every=REFRESH)
def dashboard():
    current = load_current()
    if current.empty:
        st.warning("Chưa có dữ liệu trong cơ sở dữ liệu.")
        return
    current = prepare(current)
    st.caption(f"Cập nhật lúc {vn_time(current['record_time'].max())} · tự làm mới mỗi 60 giây")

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