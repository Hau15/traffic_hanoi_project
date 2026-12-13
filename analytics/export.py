"""Chuẩn bị bộ dữ liệu cho người phân tích tải về (tab Dữ liệu): pandas thuần, không streamlit, không SQL."""
import h3
import pandas as pd

FEEDS = ["tomtom-flow", "here-flow", "tomtom-tiles", "incidents"]
FEED_LABELS = {"tomtom-flow": "TomTom · 12 tuyến", "here-flow": "HERE · 5 tuyến",
               "tomtom-tiles": "TomTom · lưới nội thành", "incidents": "TomTom · sự cố"}
MAX_CELL_DAYS = 31     # lưới ô: ~27.000 dòng/ngày, giới hạn khoảng ngày để file CSV không quá nặng
MIN_COMPLETENESS = 0.5  # lọc mặc định: bỏ giờ có dưới một nửa số lần đo


def with_road_lengths(df, lengths):
    """Thêm chiều dài đoạn đo (km) và số phút chậm thêm khi đi hết đoạn đo."""
    out = df.copy()
    out["length_km"] = out["road_name"].map(lengths).astype(float)
    out["delay_min"] = out["delay_min_per_km"].astype(float) * out["length_km"]
    return out


def with_cell_centers(df):
    """Thêm mã H3 dạng chuỗi và tọa độ tâm ô (để mở bằng kepler.gl, QGIS, Excel...)."""
    out = df.copy()
    codes = out["h3_cell"].map(lambda c: h3.int_to_str(int(c)))
    centers = codes.map(h3.cell_to_latlng)
    out.insert(out.columns.get_loc("h3_cell") + 1, "h3", codes)
    out["lat"] = centers.map(lambda p: round(p[0], 6))
    out["lon"] = centers.map(lambda p: round(p[1], 6))
    return out


DECIMALS = 3


def ordered(df, columns):
    """Sắp cột theo thứ tự trong từ điển dữ liệu (cột không có trong từ điển để cuối), làm tròn số thực
    còn DECIMALS chữ số (trừ tọa độ, đã làm tròn 6 chữ số)."""
    first = [c for c in columns if c in df.columns]
    out = df[first + [c for c in df.columns if c not in first]].copy()
    floats = [c for c in out.columns if c not in ("lat", "lon") and pd.api.types.is_float_dtype(out[c])]
    out[floats] = out[floats].round(DECIMALS)
    return out


def coverage_matrix(coverage, start, end):
    """Độ phủ mỗi nguồn × mỗi ngày trong [start, end]: ngày không thu được gì = 0 (không bị bỏ sót)."""
    days = pd.date_range(start, end, freq="D")
    if coverage.empty:
        return pd.DataFrame(0.0, index=FEEDS, columns=days)
    c = coverage.assign(day=pd.to_datetime(coverage["day"]), completeness=coverage["completeness"].astype(float))
    m = c.pivot_table(index="feed", columns="day", values="completeness", aggfunc="sum")
    feeds = FEEDS + sorted(set(m.index) - set(FEEDS))
    return m.reindex(index=feeds, columns=days).fillna(0.0)


def good_days(matrix, feed="tomtom-flow", threshold=0.9):
    """Số ngày nguồn chính có độ phủ >= threshold (ngày đủ tin cậy để phân tích)."""
    return int((matrix.loc[feed] >= threshold).sum()) if feed in matrix.index else 0


def csv_bytes(df):
    """CSV UTF-8 có BOM để Excel đọc đúng tiếng Việt; số dùng dấu chấm thập phân (dễ đọc bằng máy)."""
    return df.to_csv(index=False).encode("utf-8-sig")
