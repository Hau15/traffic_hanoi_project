"""TomTom Vector Flow Tiles: tình trạng giao thông của MỌI con đường trong khung nội thành, gom theo ô H3.

Khác Flow Segment Data (mỗi request đo một điểm, chung hạn mức 2.500 request/ngày với sự cố), tile tính
vào hạn mức riêng 50.000 tile/ngày của TomTom: 49 tile (7 × 7) mỗi lần chạy × 144 lần/ngày ≈ 7.000 tile/ngày.

Kiểu 'relative': traffic_level = tốc độ hiện tại / tốc độ lúc đường vắng (0–1). Tile không có tên đường
hay mã đoạn đường cố định (TomTom gộp các đoạn theo mức kẹt, mỗi lần một khác), nên mỗi đường được cắt
thành mẩu ~SAMPLE_M mét, mỗi mẩu gán vào ô lục giác H3 chứa trung điểm của nó. Lưới H3 cố định nên so
sánh được ô với chính nó theo thời gian, và sau này gộp được với nguồn khác (HERE, Mapbox) trên cùng lưới.
"""
import math

import h3

from config import require
from pipeline.models import CellFlow, SourceError
from pipeline.sources import mvt
from pipeline.sources.base import get_bytes

TILE_URL = "https://api.tomtom.com/traffic/map/4/tile/flow/relative/{z}/{x}/{y}.pbf"
LAYER = "Traffic flow"
TAGS = "[traffic_level,road_closure]"   # chỉ xin các thuộc tính cần dùng, tile nhẹ hơn
ZOOM = 14                               # mỗi tile ~2,3 × 2,3 km ở vĩ độ Hà Nội
CITY_BBOX = (105.76, 20.96, 105.90, 21.08)  # (tây, nam, đông, bắc): khoảng trong Vành đai 3
H3_RES = 9                              # ô lục giác cạnh ~200 m, diện tích ~0,1 km²
SAMPLE_M = 20                           # chiều dài mỗi mẩu đường khi gán vào ô
JAM_RATIO = 0.5                         # dưới một nửa tốc độ bình thường = kẹt (giống analytics.metrics)
EARTH_CIRCUMFERENCE_M = 40_075_016.686


def tile_xy(lon, lat, zoom):
    """Tile (x, y) chứa điểm, theo lưới Web Mercator (XYZ) dùng chung của các bản đồ web."""
    n = 2 ** zoom
    x = int((lon + 180) / 360 * n)
    y = int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
    return x, y


def tiles_for_bbox(bbox, zoom):
    west, south, east, north = bbox
    x0, y0 = tile_xy(west, north, zoom)   # y tăng dần về phía nam
    x1, y1 = tile_xy(east, south, zoom)
    return [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]


def to_lonlat(zoom, x, y, px, py, extent):
    """Tọa độ trong tile (px, py) -> (kinh độ, vĩ độ)."""
    n = 2 ** zoom
    lon = (x + px / extent) / n * 360 - 180
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + py / extent) / n))))
    return lon, lat


def pieces(line, extent, m_per_unit):
    """Cắt một đường thành các mẩu ~SAMPLE_M mét: sinh ra (px, py của trung điểm, chiều dài mét).

    Bỏ mẩu có trung điểm nằm ngoài tile (vùng đệm): mẩu đó thuộc tile bên cạnh, tránh đếm hai lần.
    """
    for (ax, ay), (bx, by) in zip(line, line[1:]):
        length_m = math.hypot(bx - ax, by - ay) * m_per_unit
        if length_m == 0:
            continue
        k = max(1, math.ceil(length_m / SAMPLE_M))
        for j in range(k):
            t = (j + 0.5) / k
            px, py = ax + t * (bx - ax), ay + t * (by - ay)
            if 0 <= px < extent and 0 <= py < extent:
                yield px, py, length_m / k


def cells_from_tile(data, zoom, x, y, res=H3_RES):
    """Giải mã một tile -> {mã ô H3: CellFlow}. Tile rỗng -> {}."""
    try:
        extent, features = mvt.decode_lines(data, LAYER)
    except (ValueError, IndexError, UnicodeDecodeError) as e:
        raise SourceError(f"tile {zoom}/{x}/{y} không giải mã được: {e}") from None
    _, center_lat = to_lonlat(zoom, x, y, extent / 2, extent / 2, extent)
    m_per_unit = EARTH_CIRCUMFERENCE_M * math.cos(math.radians(center_lat)) / 2 ** zoom / extent
    cells = {}
    for feature in features:
        ratio = feature.properties.get("traffic_level")
        if ratio is None:
            continue
        ratio = min(max(float(ratio), 0.0), 1.0)
        closed = bool(feature.properties.get("road_closure"))
        for line in feature.lines:
            for px, py, length_m in pieces(line, extent, m_per_unit):
                lon, lat = to_lonlat(zoom, x, y, px, py, extent)
                cell = h3.str_to_int(h3.latlng_to_cell(lat, lon, res))
                cells.setdefault(cell, CellFlow(cell)).add(length_m, ratio, closed, JAM_RATIO)
    return cells


class TomTomTileSource:
    """Nguồn theo vùng: mỗi `fetch` lấy một tile và trả về các ô H3 trong tile (xem ingest.run_cell_ingest)."""
    name = "TomTom tiles"
    source = "tomtom"   # cột source trong fact_cell_flow

    def __init__(self, api_key=None, bbox=CITY_BBOX, zoom=ZOOM, res=H3_RES):
        self.api_key = api_key or require("TOMTOM_API_KEY")
        self.zoom, self.res = zoom, res
        self.tiles = tiles_for_bbox(bbox, zoom)

    def fetch(self, tile):
        x, y = tile
        data = get_bytes(TILE_URL.format(z=self.zoom, x=x, y=y), {"key": self.api_key, "tags": TAGS})
        return cells_from_tile(data, self.zoom, x, y, self.res)
