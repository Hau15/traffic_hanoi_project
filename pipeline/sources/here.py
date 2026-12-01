"""HERE Traffic API v7: mọi đoạn đường giao với vòng tròn 500 m quanh điểm của tuyến.

HERE trả về có khi vài chục đoạn (kể cả ngõ nhỏ). Tuyến = TẤT CẢ các đoạn có mô tả chứa từ khóa trong
roads.HERE_MATCH (một tuyến thường gồm nhiều đoạn: mỗi chiều, mỗi nhánh), tốc độ lấy trung bình theo
chiều dài. Không đoạn nào khớp thì lấy một đoạn gần tâm nhất. Tốc độ của HERE tính bằng m/s.
"""
import math

from config import require
from pipeline.models import FlowReading, NoData
from pipeline.sources.base import get_json
from roads import HERE_MATCH, HERE_ROADS

FLOW_URL = "https://data.traffic.hereapi.com/v7/flow"
RADIUS_M = 500
MS_TO_KMH = 3.6


class HereFlowSource:
    name = "HERE"

    def __init__(self, api_key=None, roads=HERE_ROADS, keywords=HERE_MATCH):
        self.api_key = api_key or require("HERE_API_KEY")
        self.roads = roads
        self.keywords = keywords

    def fetch(self, road_name):
        lat, lon = self.roads[road_name]
        # locationReferencing=shape: trả kèm hình dạng đoạn đường (danh sách điểm) để vẽ bản đồ
        data = get_json(FLOW_URL, {"in": f"circle:{lat},{lon};r={RADIUS_M}", "locationReferencing": "shape",
                                   "apiKey": self.api_key})
        return to_reading(road_name, pick_results(data.get("results", []), lat, lon, self.keywords.get(road_name, "")))


def distance_m(lat1, lon1, lat2, lon2):
    dy = (lat1 - lat2) * 111_000
    dx = (lon1 - lon2) * 111_000 * math.cos(math.radians(lat1))
    return math.hypot(dx, dy)


def _points(result):
    return [p for link in result.get("location", {}).get("shape", {}).get("links", []) for p in link.get("points", [])]


def pick_results(results, lat, lon, keyword):
    """Các đoạn thuộc tuyến: mọi đoạn có mô tả chứa `keyword`, nếu không có thì một đoạn gần (lat, lon) nhất."""
    keyword = keyword.lower()
    usable = [r for r in results if r.get("currentFlow", {}).get("speed") is not None]
    matches = [r for r in usable if keyword and keyword in r.get("location", {}).get("description", "").lower()]
    if matches:
        return matches
    if not usable:
        return []

    def dist(result):
        return min((distance_m(lat, lon, p["lat"], p["lng"]) for p in _points(result)), default=math.inf)
    return [min(usable, key=dist)]


def combine_flow(results):
    """Tốc độ hiện tại / bình thường (m/s) trung bình theo chiều dài các đoạn."""
    weights = [max(r.get("location", {}).get("length") or 0, 1) for r in results]
    total = sum(weights)
    speed = sum(w * r["currentFlow"]["speed"] for w, r in zip(weights, results)) / total
    free = sum(w * (r["currentFlow"].get("freeFlow") or r["currentFlow"]["speed"])
               for w, r in zip(weights, results)) / total
    return speed, free


def to_reading(road_name, chosen):
    if not chosen:
        raise NoData("HERE không có đoạn đường nào có dữ liệu trong vòng tròn đo")
    speed, free = combine_flow(chosen)
    length_m = sum(r.get("location", {}).get("length") or 0 for r in chosen)
    return FlowReading(
        road_name=road_name, source="here",
        speed_kmh=round(speed * MS_TO_KMH), free_flow_kmh=round(free * MS_TO_KMH),
        # Cùng ý nghĩa với TomTom: thời gian đi hết đoạn đo (giây)
        travel_time_s=round(length_m / speed) if speed > 0 and length_m else None,
        paths=[[[pt["lng"], pt["lat"]] for pt in link.get("points", [])]
               for r in chosen for link in r.get("location", {}).get("shape", {}).get("links", [])],
        note=f"{len(chosen)} đoạn, {length_m / 1000:.1f} km",
    )
