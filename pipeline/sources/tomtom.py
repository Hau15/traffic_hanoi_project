"""TomTom: tốc độ theo điểm (Flow Segment Data v4) và sự cố theo vùng (Incident Details v5)."""
from config import require
from pipeline.models import FlowReading, Incident, SourceError
from pipeline.sources.base import get_json
from roads import TOMTOM_ROADS

FLOW_URL = "https://api.tomtom.com/traffic/services/4/flowSegmentData/absolute/10/json"
INCIDENT_URL = "https://api.tomtom.com/traffic/services/5/incidentDetails"
BBOX = "105.50,20.80,106.20,21.30"  # khung chữ nhật bao quanh Hà Nội (kinh độ, vĩ độ)
# Mặc định API v5 chỉ trả về vài trường cơ bản, KHÔNG có tên đường (from/to),
# nên phải liệt kê rõ các trường cần lấy.
INCIDENT_FIELDS = ("{incidents{type,geometry{type,coordinates},"
                   "properties{id,iconCategory,magnitudeOfDelay,from,to,length,delay}}}")


class TomTomFlowSource:
    """TomTom trả về đúng đoạn đường đi qua điểm đã cho: tốc độ km/h, thời gian đi cả đoạn (giây)."""
    name = "TomTom"

    def __init__(self, api_key=None, roads=TOMTOM_ROADS):
        self.api_key = api_key or require("TOMTOM_API_KEY")
        self.roads = roads

    def fetch(self, road_name):
        lat, lon = self.roads[road_name]
        data = get_json(FLOW_URL, {"point": f"{lat},{lon}", "key": self.api_key})
        return parse_flow(road_name, data)


def parse_flow(road_name, data):
    seg = data.get("flowSegmentData")
    if not seg:
        raise SourceError("phản hồi không có flowSegmentData")
    points = seg.get("coordinates", {}).get("coordinate", [])
    return FlowReading(
        road_name=road_name, source="tomtom",
        speed_kmh=seg.get("currentSpeed", 0), free_flow_kmh=seg.get("freeFlowSpeed", 0),
        travel_time_s=seg.get("currentTravelTime"), confidence=seg.get("confidence"),
        paths=[[[p["longitude"], p["latitude"]] for p in points]],
    )


def fetch_incidents(api_key=None):
    """Sự cố toàn Hà Nội. Lỗi API -> SourceError (cả lô hỏng nên để task báo lỗi)."""
    data = get_json(INCIDENT_URL, {"bbox": BBOX, "key": api_key or require("TOMTOM_API_KEY"),
                                   "fields": INCIDENT_FIELDS}, timeout=30)
    return parse_incidents(data)


def parse_incidents(data):
    if "incidents" not in data:
        raise SourceError(f"phản hồi không có trường 'incidents': {str(data)[:300]}")
    out = []
    for inc in data["incidents"]:
        props = inc.get("properties", {})
        lat, lon = midpoint(inc.get("geometry"))
        out.append(Incident(
            incident_id=props.get("id", ""), magnitude=props.get("magnitudeOfDelay", 0),
            from_road=props.get("from", ""), to_road=props.get("to", ""),
            length_m=round(props.get("length") or 0),
            delay_s=props.get("delay") or 0,  # API trả về null khi chưa ước tính được
            lat=lat, lon=lon,
        ))
    return out


def midpoint(geometry):
    """(vĩ độ, kinh độ) điểm giữa của sự cố; GeoJSON lưu [kinh độ, vĩ độ]. Không rõ -> (None, None)."""
    geometry = geometry or {}
    coords = geometry.get("coordinates") or []
    if geometry.get("type") == "Point" and len(coords) >= 2:
        lon, lat = coords[:2]
    elif geometry.get("type") == "LineString" and coords:
        lon, lat = coords[len(coords) // 2][:2]
    else:
        return None, None
    return lat, lon
