"""Dữ liệu đã chuẩn hóa mà các adapter trả về. Đơn vị ghi rõ trong tên trường."""
from dataclasses import dataclass, field


@dataclass
class FlowReading:
    """Một lần đo tốc độ của một tuyến."""
    road_name: str
    source: str                   # "tomtom" | "here" (cột api_source)
    speed_kmh: int
    free_flow_kmh: int
    travel_time_s: int | None     # thời gian đi hết đoạn đo (giây); None nếu không tính được
    confidence: float | None = None
    paths: list = field(default_factory=list)  # hình dạng đoạn đo: list đường, mỗi đường list [lon, lat]
    note: str = ""                # thông tin thêm để ghi log (vd. số đoạn HERE đã gộp)


@dataclass
class Incident:
    """Một sự cố TomTom tại lần lấy dữ liệu."""
    incident_id: str
    magnitude: int                # magnitudeOfDelay: 0 chưa rõ, 1 nhẹ, 2 vừa, 3 nghiêm trọng, 4 đóng đường
    from_road: str
    to_road: str
    length_m: int
    delay_s: int                  # 0 khi TomTom chưa ước tính
    lat: float | None
    lon: float | None


class SourceError(Exception):
    """API lỗi (mạng, HTTP, dữ liệu sai dạng) cho một tuyến: bỏ qua tuyến đó, các tuyến khác vẫn chạy."""


class NoData(Exception):
    """API trả lời bình thường nhưng không có dữ liệu cho tuyến (vd. HERE không có đoạn nào trong vòng tròn)."""
