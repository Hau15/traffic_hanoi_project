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


@dataclass
class CellFlow:
    """Tình trạng giao thông trong một ô lục giác H3 tại một lần đo, cộng dồn từ mọi đoạn đường trong ô.

    Lưu tổng theo chiều dài (không lưu trung bình) để cộng được các mẩu đường từ nhiều tile vào cùng ô.
    """
    cell: int                 # mã ô H3 dạng số (h3.str_to_int)
    road_m: float = 0.0       # tổng chiều dài đường có dữ liệu trong ô
    closed_m: float = 0.0     # phần đang đóng (phố đi bộ, sửa đường...): không tính vào tỉ lệ tốc độ
    jam_m: float = 0.0        # phần đang chạy dưới JAM_RATIO tốc độ lúc đường vắng
    ratio_m: float = 0.0      # Σ(tỉ lệ tốc độ × chiều dài) trên phần không đóng

    def add(self, length_m, ratio, closed, jam_ratio):
        self.road_m += length_m
        if closed:
            self.closed_m += length_m
            return
        self.ratio_m += ratio * length_m
        if ratio < jam_ratio:
            self.jam_m += length_m

    def merge(self, other):
        self.road_m += other.road_m
        self.closed_m += other.closed_m
        self.jam_m += other.jam_m
        self.ratio_m += other.ratio_m

    @property
    def speed_ratio(self):
        """Tốc độ hiện tại / tốc độ lúc đường vắng, trung bình theo chiều dài; None nếu cả ô đang đóng."""
        open_m = self.road_m - self.closed_m
        return self.ratio_m / open_m if open_m > 0 else None


class SourceError(Exception):
    """API lỗi (mạng, HTTP, dữ liệu sai dạng) cho một tuyến: bỏ qua tuyến đó, các tuyến khác vẫn chạy."""


class NoData(Exception):
    """API trả lời bình thường nhưng không có dữ liệu cho tuyến (vd. HERE không có đoạn nào trong vòng tròn)."""
