"""Dựng biểu đồ Plotly từ dữ liệu đã tính sẵn (analytics/). Không truy vấn dữ liệu ở đây."""
import numpy as np
import plotly.graph_objects as go

from analytics.heatmap import color_max
from analytics.metrics import SLOW_MIN
from analytics.series import RESOLUTION
from dashboard.format import fmt_min, vn_num
from dashboard.theme import HEAT_COLORS, LOW_DATA_GREY, NO_DATA_GREY, ROAD_COLORS, ratio_to_rgb, rgb_hex

PCT_METRIC = "% tốc độ bình thường"
UNITS = {PCT_METRIC: "%", "Tốc độ (km/h)": " km/h"}  # còn lại là phút


def delay_bar_chart(chart):
    """Thanh ngang: số phút chậm thêm của từng tuyến lúc này, màu theo tỉ lệ tốc độ như bản đồ.

    chart: đã sắp xếp (thanh đầu tiên ở dưới cùng); cột delay, travel, normal, km, ratio, status, pct, speeds.
    """
    labels = [f"+{fmt_min(d)} phút · đi {fmt_min(t)} (lúc vắng {fmt_min(n)}) · {vn_num(k)} km"
              for d, t, n, k in zip(chart["delay"], chart["travel"], chart["normal"], chart["km"])]
    fig = go.Figure(go.Bar(
        x=chart["delay"], y=chart["road_name"], orientation="h",
        marker_color=[rgb_hex(ratio_to_rgb(r)) for r in chart["ratio"]],
        text=labels, textposition="outside", cliponaxis=False,
        customdata=chart[["status", "pct", "current_speed", "free_flow_speed"]],
        hovertemplate="<b>%{y}</b><br>Chậm thêm %{x:.1f} phút<br>%{customdata[0]} · %{customdata[1]:.0f}% "
                      "tốc độ bình thường (%{customdata[2]}/%{customdata[3]} km/h)<extra></extra>",
    ))
    fig.add_vline(x=SLOW_MIN, line_dash="dot", line_color="#999", annotation_text=f"{SLOW_MIN} phút",
                  annotation_position="top")
    fig.update_layout(
        height=36 + 26 * len(chart), margin=dict(t=30, b=10, l=0, r=330), bargap=0.3, separators=",.",
        xaxis=dict(title="Chậm thêm so với lúc đường vắng (phút)", rangemode="tozero"), yaxis=dict(title=""))
    return fig


def line_chart(series, average, roads, metric, kind):
    """Diễn biến từng tuyến (màu cố định theo tuyến) và đường chấm trung bình các tuyến."""
    unit = UNITS.get(metric, " phút")
    fig = go.Figure()
    for road in roads:
        d = series[series["road_name"] == road]
        fig.add_trace(go.Scatter(
            x=d["t"], y=d[metric], name=road, mode="lines+markers", marker=dict(size=3), connectgaps=False,
            line=dict(color=ROAD_COLORS.get(road)),
            hovertemplate=f"<b>{road}</b><br>%{{x|%H:%M %d/%m}}: %{{y:.1f}}{unit}<extra></extra>"))
    fig.add_trace(go.Scatter(
        x=average["t"], y=average[metric], name="Trung bình các tuyến", mode="lines", connectgaps=False,
        line=dict(color="#555", width=3, dash="dot"),
        hovertemplate=f"<b>Trung bình các tuyến</b><br>%{{x|%H:%M %d/%m}}: %{{y:.1f}}{unit}<extra></extra>"))
    if metric == PCT_METRIC:
        fig.add_hline(y=50, line_dash="dot", line_color="#bbb", annotation_text="50% ùn tắc",
                      annotation_position="bottom left")
    fig.update_layout(
        height=460, margin=dict(t=30, b=0, l=0, r=0), separators=",.",
        title=dict(text=f"Mỗi điểm = {RESOLUTION[kind]}; đường bị ngắt ở khoảng không có dữ liệu", font=dict(size=13)),
        xaxis=dict(tickformat="%H:%M\n%d/%m", title=""),
        yaxis=dict(range=[0, 100] if unit == "%" else None, rangemode="tozero",
                   ticksuffix="%" if unit == "%" else "", title=metric),
        legend=dict(orientation="h", yanchor="top", y=-0.15, title_text=""))
    return fig


def heatmap_chart(grid):
    """Bản đồ nhiệt phút chậm thêm từ analytics.heatmap.HeatGrid.

    Ô xám nhạt (nền) = không có dữ liệu; ô xám đậm = có dưới MIN_CELL_HOURS giờ đo (không đủ để so sánh).
    """
    many = len(grid.labels) > 31  # quá nhiều cột thì bỏ số trong ô
    info = np.dstack([grid.hours.values, grid.days.values])
    fig = go.Figure(go.Heatmap(
        z=grid.delay.values, x=grid.labels, y=grid.delay.index, zmin=0, zmax=color_max(grid),
        colorscale=HEAT_COLORS,
        text=[[fmt_min(v) if v == v else "" for v in row] for row in grid.delay.values],
        texttemplate="" if many else "%{text}", textfont=dict(size=10), xgap=1, ygap=1, hoverongaps=False,
        colorbar=dict(title="phút"), customdata=info,
        hovertemplate="<b>%{y}</b> · %{x}<br>chậm thêm %{z:.1f} phút<br>"
                      "%{customdata[0]:.0f} giờ đo · %{customdata[1]:.0f} ngày<extra></extra>",
    ))
    if grid.low.values.any():  # lớp riêng cho ô có quá ít giờ đo: xám đậm, vẫn rê chuột xem được lý do
        fig.add_trace(go.Heatmap(
            z=np.where(grid.low.values, 1, np.nan), x=grid.labels, y=grid.delay.index,
            colorscale=[[0, LOW_DATA_GREY], [1, LOW_DATA_GREY]],
            showscale=False, xgap=1, ygap=1, hoverongaps=False, customdata=info,
            hovertemplate="<b>%{y}</b> · %{x}<br>chỉ có %{customdata[0]:.0f} giờ đo: chưa đủ để so sánh"
                          "<extra></extra>"))
    fig.update_layout(height=110 + 24 * len(grid.delay), margin=dict(t=40, b=10, l=0, r=0), separators=",.",
                      plot_bgcolor=NO_DATA_GREY, yaxis=dict(autorange="reversed", type="category"),
                      xaxis=dict(type="category", tickangle=0))
    return fig


FEED_LABELS = {"tomtom-flow": "TomTom · 12 tuyến", "here-flow": "HERE · 5 tuyến",
               "tomtom-tiles": "TomTom · lưới nội thành", "incidents": "TomTom · sự cố"}
COVERAGE_COLORS = [[0, "#f1f3f5"], [0.5, "#a9d6b9"], [1, "#2e9e5b"]]


def coverage_chart(matrix):
    """Độ phủ dữ liệu: mỗi hàng một nguồn, mỗi cột một ngày (trắng = không thu được gì)."""
    fig = go.Figure(go.Heatmap(
        z=matrix.values * 100, x=[f"{d:%d/%m}" for d in matrix.columns],
        y=[FEED_LABELS.get(f, f) for f in matrix.index], zmin=0, zmax=100, colorscale=COVERAGE_COLORS,
        xgap=1, ygap=2, colorbar=dict(title="%", thickness=12),
        hovertemplate="<b>%{y}</b> · %{x}<br>độ phủ %{z:.0f}%<extra></extra>",
    ))
    fig.update_layout(height=80 + 34 * len(matrix), margin=dict(t=10, b=10, l=0, r=0), separators=",.",
                      yaxis=dict(autorange="reversed"), xaxis=dict(type="category", tickangle=0, nticks=20))
    return fig
