"""Tab Bản đồ: các tuyến tô màu theo tỉ lệ tốc độ, kèm điểm sự cố; rê chuột để xem chi tiết."""
import pandas as pd
import pydeck as pdk
import streamlit as st

from analytics.incidents import MAGNITUDE
from dashboard import data
from dashboard.format import vn_time
from dashboard.theme import GRADIENT, INCIDENT_RGB, ratio_to_rgb
from roads import ALL_ROADS, HANOI_CENTER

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


def road_tooltip(row):
    source = {"here": "HERE", "tomtom": "TomTom"}.get(row["api_source"], "TomTom")
    return pd.Series({
        "tip_title": row["road_name"],
        "tip_1": f"{row['status']} · đạt {row['ratio']:.0%} tốc độ bình thường",
        "tip_2": f"Tốc độ hiện tại {row['current_speed']} km/h (bình thường {row['free_flow_speed']} km/h)",
        "tip_3": f"Nguồn {source} · cập nhật {vn_time(row['record_time'])}",
    })


def incident_tooltip(row):
    delay = (f"Làm chậm thêm khoảng {max(1, round(row['delay'] / 60))} phút" if row["delay"]
             else "Chưa ước tính thời gian trễ")
    return pd.Series({
        "tip_title": f"Sự cố · {MAGNITUDE.get(row['magnitude_of_delay'], 'Chưa rõ')}",
        "tip_1": f"{row['from_road'] or '?'} → {row['to_road'] or '?'}",
        "tip_2": delay,
        "tip_3": f"Đoạn ảnh hưởng dài {int(row['length'] or 0):,} m".replace(",", "."),
    })


def legend():
    stops = ", ".join(f"rgb({r},{g},{b}) {(ratio - 0.25) / 0.75:.0%}" for ratio, (r, g, b) in GRADIENT)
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


def render(current):
    df = current.copy()
    df["color"] = df["ratio"].map(ratio_to_rgb)
    df[TIP_FIELDS] = df.apply(road_tooltip, axis=1)

    # Mỗi tuyến có thể gồm nhiều đoạn (HERE trả về nhiều link) -> mỗi đoạn một dòng
    geo = data.road_paths()
    paths = df.merge(geo, on="road_name")
    no_shape = df[~df["road_name"].isin(geo["road_name"])]
    known = no_shape["road_name"].isin(ALL_ROADS)
    unknown = no_shape[~known]
    no_shape = no_shape[known].copy()
    no_shape["lat"] = no_shape["road_name"].map(lambda r: ALL_ROADS[r][0])
    no_shape["lon"] = no_shape["road_name"].map(lambda r: ALL_ROADS[r][1])

    show_incidents = st.toggle("Hiện sự cố giao thông", value=True)

    # Viền tối dưới đường màu giúp tuyến đường nổi trên nền bản đồ.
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
        inc = data.load_incident_points()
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
    legend()
    if not unknown.empty:
        st.caption("Chưa có tọa độ trong roads.py: " + ", ".join(unknown["road_name"]))
