"""Tab Bản đồ: lưới toàn nội thành (ô H3) và các tuyến tô màu theo tỉ lệ tốc độ, kèm điểm sự cố
(rê chuột để xem chi tiết) và lớp mưa dự báo; dải thời tiết phía trên bản đồ (chọn giờ cho lớp mưa);
bên dưới là danh sách sự cố (dashboard/tabs/incidents.py)."""
from datetime import datetime, timedelta

import pandas as pd
import pydeck as pdk
import streamlit as st

from analytics import grid
from analytics import weather as wx
from analytics.incidents import MAGNITUDE
from dashboard import data
from dashboard.tabs import incidents
from dashboard.format import vn_num, vn_time
from dashboard.theme import GRADIENT, INCIDENT_RGB, ratio_to_rgb
from pipeline.sources.weather import AREA_BBOX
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


GRID_STALE_AFTER = timedelta(minutes=30)
RAIN_HOURS = 4          # dải thời tiết: giờ hiện tại + 3 giờ tới (như bảng dự báo ở tab Tổng quan)
RAIN_ALPHA = 150
CLOSED_RGB = [120, 120, 120]   # ô mà mọi đoạn đường đang đóng: không có tốc độ


def km_text(meters):
    return f"{vn_num(meters / 1000)} km" if meters >= 100 else f"{int(round(meters))} m"


def cell_tooltips(cells):
    """Tooltip của mọi ô, tính theo cột (vài nghìn ô mỗi lần làm mới: apply từng dòng chậm gấp nhiều lần)."""
    def extra(col, label):
        return cells[col].map(lambda m: f" · {km_text(m)} {label}" if m >= 1 else "")

    ratio = cells["speed_ratio"]
    return pd.DataFrame({
        "tip_title": "Khu vực ~0,1 km²",
        "tip_1": ratio.map(lambda r: "Mọi đoạn đường đang đóng" if pd.isna(r)
                           else f"Xe chạy {r:.0%} tốc độ bình thường"),
        "tip_2": cells["road_m"].map(km_text) + " đường" + extra("jam_m", "đang kẹt") + extra("closed_m", "đang đóng"),
        "tip_3": f"TomTom (toàn nội thành) · cập nhật {vn_time(cells['record_time'].max())}",
    }, index=cells.index)


def grid_layer(cells):
    """Lớp lục giác: màu theo tỉ lệ tốc độ, độ đậm theo lượng đường trong ô (ô ít đường = dữ liệu thưa)."""
    cells = grid.with_hex(cells)
    cells["color"] = [
        (CLOSED_RGB if pd.isna(r) else ratio_to_rgb(r)) + [a] for r, a in zip(cells["speed_ratio"], cells["alpha"])]
    cells[TIP_FIELDS] = cell_tooltips(cells)
    return pdk.Layer("H3HexagonLayer", cells[["hex", "color"] + TIP_FIELDS], get_hexagon="hex",
                     get_fill_color="color", extruded=False, stroked=False, pickable=True,
                     auto_highlight=True, highlight_color=[255, 255, 255, 80])


def render_city_summary(summary):
    if summary is None:
        st.caption("Chưa có dữ liệu toàn nội thành (job tomtom-tiles chưa chạy lần nào).")
        return
    ratio = "—" if summary.speed_ratio is None else f"{summary.speed_ratio:.0%}"
    st.markdown(
        f"**Toàn nội thành** ({vn_num(summary.road_km, 0)} km đường, cập nhật {vn_time(summary.record_time)}): "
        f"xe chạy trung bình **{ratio}** tốc độ bình thường · **{vn_num(summary.jam_km, 0)} km** đang kẹt "
        f"({summary.jam_share:.0%} chiều dài)"
        + (f" · {vn_num(summary.closed_km)} km đang đóng" if summary.closed_km >= 0.1 else ""))
    if datetime.now() - summary.record_time.to_pydatetime() > GRID_STALE_AFTER:
        st.warning(f"Dữ liệu toàn nội thành đã cũ (lần cuối {vn_time(summary.record_time)}): "
                   "xem task ingest_tomtom_tiles trong Airflow.")


def incident_tooltip(row):
    delay = (f"Làm chậm thêm khoảng {max(1, round(row['delay'] / 60))} phút" if row["delay"]
             else "Chưa ước tính thời gian trễ")
    return pd.Series({
        "tip_title": f"Sự cố · {MAGNITUDE.get(row['magnitude_of_delay'], 'Chưa rõ')}",
        "tip_1": f"{row['from_road'] or '?'} → {row['to_road'] or '?'}",
        "tip_2": delay,
        "tip_3": f"Đoạn ảnh hưởng dài {int(row['length'] or 0):,} m".replace(",", "."),
    })


def legend(show_grid):
    stops = ", ".join(f"rgb({r},{g},{b}) {(ratio - 0.25) / 0.75:.0%}" for ratio, (r, g, b) in GRADIENT)
    swatch = "display:inline-block;width:12px;height:12px;border-radius:50%;vertical-align:middle;margin-right:4px"
    closed = ",".join(map(str, CLOSED_RGB))
    grid_note = (f'<div><span style="{swatch};border-radius:2px;background:rgb({closed})"></span>Ô toàn đường đóng'
                 '<br/><span style="opacity:.75">Ô lục giác nhạt = ít đường, dữ liệu thưa</span></div>'
                 if show_grid else "")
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
  {grid_note}
</div>""", unsafe_allow_html=True)


def strip_hours(now_hour, rain_hours, n=RAIN_HOURS, ahead=24):
    """Các giờ của dải thời tiết: bây giờ + (n - 1) giờ tới; nếu các giờ đó không mưa ở đâu cả nhưng trong
    `ahead` giờ tới có mưa thì thêm giờ mưa gần nhất (để người dùng có cái mà xem). Trả về (giờ, giờ mưa tới)."""
    hours = [now_hour + pd.Timedelta(hours=k) for k in range(n)]
    wet = rain_hours.index[rain_hours["wet"] > 0] if len(rain_hours) else pd.DatetimeIndex([])
    if any(t in wet for t in hours):
        return hours, None
    later = [t for t in wet if hours[-1] < t <= now_hour + pd.Timedelta(hours=ahead)]
    return (hours + [later[0]], later[0]) if later else (hours, None)


def strip_label(t, w, now_hour, rain_hours, next_rain=None):
    """Một ô của dải thời tiết: 'Bây giờ ☁️ 19°C', '21h 🌦️ 18°C · mưa tới 💧'. Nhiệt độ, biểu tượng: điểm giữa
    nội thành; 💧 = có khu vực mưa trong giờ đó (theo lớp mưa)."""
    head = "Bây giờ" if t == now_hour else f"{t:%H}h"
    if t != now_hour and t.normalize() != now_hour.normalize():
        head = f"{t:%H}h ngày mai"
    if t in w.index:
        r = w.loc[t]
        head += f" {wx.icon(r['weather_code'], r['precipitation_mm'])} {r['temperature_c']:.0f}°C"
    wet = t in rain_hours.index and rain_hours.loc[t, "wet"] > 0
    return head + (" · mưa tới" if t == next_rain else "") + (" 💧" if wet else "")


def rain_status(hour, rain_hours, next_rain):
    """Một câu ngay dưới dải chọn giờ: giờ đang chọn có mưa ở đâu không, nếu không thì mưa gần nhất lúc nào."""
    if hour not in rain_hours.index:
        return "info", f"Chưa có số liệu mưa theo khu vực cho {hour:%H}h (job weather chưa chạy tới giờ này)."
    r = rain_hours.loc[hour]
    if r["wet"] > 0:
        return "rain", (f"🌧️ Lúc {hour:%H}h dự báo có mưa ở **{int(r['wet'])}/{int(r['areas'])} khu vực** "
                        f"(tô xanh trên bản đồ), nhiều nhất {vn_num(r['max_mm'])} mm.")
    text = f"Lúc {hour:%H}h dự báo **không mưa** ở khu vực nào, nên bản đồ không tô xanh."
    if next_rain is not None:
        text += f" Mưa gần nhất: khoảng **{next_rain:%H}h**, bấm ô {next_rain:%H}h ở trên để xem."
    elif not (rain_hours["wet"] > 0).any():
        text += " Trong 24 giờ tới cũng chưa thấy mưa."
    return "info", text


def render_weather_strip(show_rain):
    """Dải thời tiết bây giờ + 3 giờ tới (+ giờ mưa gần nhất); khi bật lớp mưa thì cũng là nút chọn giờ cho lớp đó,
    kèm một câu cho biết giờ đã chọn có mưa không. Trả về giờ đã chọn."""
    w = data.load_weather()
    now_hour = pd.Timestamp.now().floor("h")
    rain_hours = data.load_rain_hours(now_hour, now_hour + pd.Timedelta(hours=25))
    hours, next_rain = strip_hours(now_hour, rain_hours)
    if not any(t in w.index for t in hours) and rain_hours.empty:
        st.caption("Chưa có dữ liệu thời tiết (job weather chưa chạy).")
        return None
    picked = st.segmented_control(
        "Thời tiết Hà Nội" + (" · chọn giờ để xem mưa dự báo trên bản đồ" if show_rain else ""),
        hours, default=now_hour, key="map_rain_hour",
        format_func=lambda t: strip_label(t, w, now_hour, rain_hours, next_rain),
        help="Biểu tượng, nhiệt độ: Open-Meteo, điểm giữa nội thành. 💧 = có khu vực dự báo mưa trong giờ đó.")
    picked = picked or now_hour
    if show_rain:
        kind, text = rain_status(picked, rain_hours, next_rain)
        (st.markdown if kind == "rain" else st.info)(text)
    return picked


def rain_layer(hour):
    """Lớp mưa dự báo: vùng tô xanh theo lượng mưa trong giờ `hour` (không bắt rê chuột để không che lưới)."""
    areas = data.load_rain_areas(hour)
    squares = wx.area_squares(areas, AREA_BBOX)
    if squares.empty:
        return None, areas
    squares["color"] = [list(wx.rain_level(mm)[1]) + [RAIN_ALPHA] for mm in squares["precipitation_mm"]]
    return pdk.Layer("PolygonLayer", squares[["polygon", "color"]], get_polygon="polygon",
                     get_fill_color="color", stroked=False, pickable=False), areas


def rain_legend():
    swatch = "display:inline-block;width:12px;height:12px;border-radius:2px;vertical-align:middle;margin:0 4px 0 10px"
    chips = " ".join(f'<span style="{swatch};background:rgb{rgb}"></span>{name} (≥ {vn_num(start)} mm)'
                     for start, name, rgb in wx.RAIN_LEVELS)
    st.markdown(f'<div style="font-size:0.85rem"><b>Mưa dự báo</b>:{chips}'
                '<br/><span style="opacity:.75">Mỗi khu vực ~8 × 9 km (ô của mô hình thời tiết Open-Meteo): '
                "đủ để thấy mưa sắp kéo vào phía nào của thành phố, không chính xác tới từng con phố.</span></div>",
                unsafe_allow_html=True)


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

    with st.container(horizontal=True, gap="large"):
        show_grid = st.toggle("Hiện toàn bộ nội thành", value=True, key="map_grid",
                              help="Mọi con đường trong khoảng Vành đai 3 (TomTom), gom theo ô lục giác ~0,1 km²")
        show_incidents = st.toggle("Hiện sự cố giao thông", value=True, key="map_incidents")
        show_rain = st.toggle("Hiện mưa dự báo", value=True, key="map_rain",
                              help="Tô xanh những khu vực dự báo có mưa trong giờ chọn ở dải thời tiết")
    rain_hour = render_weather_strip(show_rain)

    # Viền tối dưới đường màu giúp tuyến đường nổi trên nền bản đồ.
    # Chỉ gửi các cột cần vẽ sang trình duyệt (pydeck hiểu chuỗi là biểu thức, nên
    # độ rộng đặt bằng mét + width_min_pixels thay cho width_units="pixels").
    paths = paths[["path", "color"] + TIP_FIELDS]
    no_shape = no_shape[["lat", "lon", "color"] + TIP_FIELDS]
    road_layers = [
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
    grid_layers, incident_layers, rain_layers, rain_areas = [], [], [], None
    if show_rain and rain_hour is not None:
        layer, rain_areas = rain_layer(rain_hour)
        rain_layers = [layer] if layer is not None else []
    if show_grid:
        cells = data.load_latest_cells()
        render_city_summary(grid.city_summary(cells))
        if not cells.empty:
            grid_layers.append(grid_layer(cells))
    # Bản đồ nằm trên danh sách sự cố nhưng vẽ sau, vì các chấm sự cố dùng bộ lọc của danh sách
    map_box = st.container()
    flt = incidents.render(data.load_incidents())
    if show_incidents:
        inc = flt.apply(data.load_incident_points())
        if not inc.empty:
            inc[TIP_FIELDS] = inc.apply(incident_tooltip, axis=1)
            inc["radius"] = (inc["delay"].fillna(0).clip(lower=0) ** 0.5 * 12).clip(60, 600)
            inc = inc[["lat", "lon", "radius"] + TIP_FIELDS]
            incident_layers.append(pdk.Layer(
                "ScatterplotLayer", inc, get_position=["lon", "lat"], get_radius="radius",
                radius_min_pixels=3, radius_max_pixels=14, get_fill_color=INCIDENT_RGB + [110],
                get_line_color=[255, 255, 255], stroked=True, line_width_min_pixels=1, pickable=True))

    deck = pdk.Deck(
        # Thứ tự vẽ từ dưới lên: lưới nền -> mưa (trong suốt) -> chấm sự cố -> 17 tuyến (không bị che màu)
        layers=grid_layers + rain_layers + incident_layers + road_layers,
        initial_view_state=pdk.ViewState(latitude=HANOI_CENTER[0], longitude=HANOI_CENTER[1], zoom=11.5),
        map_style="light",
        tooltip=TOOLTIP,
    )
    with map_box:
        st.pydeck_chart(deck, width="stretch", height=560)
        legend(show_grid)
        if rain_areas is not None:
            rain_legend()
        if not unknown.empty:
            st.caption("Chưa có tọa độ trong roads.py: " + ", ".join(unknown["road_name"]))
