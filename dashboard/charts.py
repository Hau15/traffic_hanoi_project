"""Dựng biểu đồ Plotly từ dữ liệu đã tính sẵn (analytics/). Không truy vấn dữ liệu ở đây."""
import pandas as pd
import plotly.graph_objects as go

from analytics.export import FEED_LABELS
from analytics.heatmap import scale_max
from analytics.periods import WEEKDAY_SHORT
from analytics.metrics import SLOW_MIN
from dashboard.format import fmt_min, vn_num
from dashboard.theme import HEAT_COLORS, NO_DATA_GREY, ratio_to_rgb, rgb_hex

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


def timeline_chart(tl, view_start, view_end, by_day=False):
    """Bản đồ nhiệt dòng thời gian: mở ra thấy [view_start, view_end), kéo trục ngang để xem kỳ khác.

    Theo giờ: vạch ngăn giữa các ngày, tên ngày phía trên. Theo ngày (tl từ timeline_grid(by_day=True)):
    mỗi cột một ngày, vạch ngăn giữa các tuần, khoảng tuần phía trên.
    """
    cols = tl.delay.columns
    step = pd.Timedelta(days=1) if by_day else pd.Timedelta(hours=1)
    hover = ("<b>%{y}</b> · %{x|%d/%m/%Y}<br>chậm thêm TB %{z:.1f} phút<br>%{customdata:.0f} giờ có dữ liệu"
             if by_day else
             "<b>%{y}</b> · %{x|%d/%m} lúc %{x|%H}h<br>chậm thêm %{z:.1f} phút<br>%{customdata:.0f} lần đo")
    fig = go.Figure(go.Heatmap(
        z=tl.delay.values, x=cols + step / 2, y=tl.delay.index, zmin=0, zmax=scale_max(tl.delay),
        colorscale=HEAT_COLORS, xgap=1 if not by_day else 2, ygap=1, hoverongaps=False, colorbar=dict(title="phút"),
        text=[[fmt_min(v) if v == v else "" for v in row] for row in tl.delay.values],
        texttemplate="%{text}", textfont=dict(size=10 if not by_day else 12), customdata=tl.n.values,
        hovertemplate=hover + "<extra></extra>",
    ))
    if by_day:
        for monday in (d for d in cols if d.weekday() == 0):  # vạch ngăn giữa các tuần + khoảng tuần phía trên
            fig.add_vline(x=monday, line_color="#495057", line_width=2)
            fig.add_annotation(x=monday + pd.Timedelta(days=3.5), y=1.0, yref="paper", yanchor="bottom",
                               showarrow=False, font=dict(size=13),
                               text=f"<b>Tuần {monday:%d/%m} – {monday + pd.Timedelta(days=6):%d/%m/%Y}</b>")
        xaxis = dict(tickvals=list(cols + step / 2),
                     ticktext=[f"{WEEKDAY_SHORT[d.weekday()]}<br>{d:%d/%m}" for d in cols])
    else:
        for d in pd.date_range(cols[0], cols[-1], freq="D") if len(cols) else []:
            fig.add_vline(x=d, line_color="#495057", line_width=2)
            fig.add_annotation(x=d + pd.Timedelta(hours=12), y=1.0, yref="paper", yanchor="bottom", showarrow=False,
                               text=f"<b>{WEEKDAY_SHORT[d.weekday()]} {d:%d/%m/%Y}</b>", font=dict(size=13))
        xaxis = dict(dtick=3_600_000, tickformat="%Hh")
    fig.update_layout(
        height=150 + 24 * len(tl.delay), margin=dict(t=40, b=10, l=0, r=0), separators=",.",
        plot_bgcolor=NO_DATA_GREY, dragmode="pan",
        yaxis=dict(autorange="reversed", type="category", fixedrange=True),
        xaxis=dict(type="date", range=[view_start, view_end], tickangle=0, showgrid=False, **xaxis))
    return fig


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
