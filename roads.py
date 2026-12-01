"""Danh sách tuyến đường được theo dõi.

Đây là nguồn DUY NHẤT về tên và tọa độ tuyến đường: các script thu thập dùng
tọa độ này để gọi API, dashboard dùng nó để đặt điểm trên bản đồ khi chưa có
hình dạng đoạn đường. Đổi tên một tuyến sẽ tách lịch sử của nó trong fact_flow.
"""

# (vĩ độ, kinh độ) của điểm gọi API TomTom Flow
TOMTOM_ROADS = {
    "Vành Đai 3 (Khuất Duy Tiến)": (21.0029, 105.7956),
    "Nguyễn Trãi (Thanh Xuân)": (20.9934, 105.8056),
    "Đường Láng (Đống Đa)": (21.0152, 105.8033),
    "Trường Chinh (Ngã Tư Sở)": (21.0000, 105.8286),
    "Giải Phóng (Hoàng Mai)": (20.9881, 105.8415),
    "Trần Duy Hưng (Cầu Giấy)": (21.0066, 105.7984),
    "Tôn Đức Thắng (Đống Đa)": (21.0258, 105.8297),
    "Kim Mã (Ba Đình)": (21.0311, 105.8197),
    "Cầu Chương Dương": (21.0383, 105.8617),
    "Phạm Văn Đồng (Bắc Từ Liêm)": (21.0504, 105.7825),
    "Minh Khai (Hai Bà Trưng)": (20.9984, 105.8569),
    "Tây Sơn (Đống Đa)": (21.0101, 105.8236),
}

# (vĩ độ, kinh độ) tâm vòng tròn bán kính 500 m gọi API HERE Flow
HERE_ROADS = {
    "Vành Đai 3 trên cao (Mai Dịch)": (21.0366, 105.7780),
    "Cầu Thanh Trì (Hoàng Mai)": (20.9855, 105.9038),
    "Đại lộ Thăng Long (Nam Từ Liêm)": (21.0118, 105.7667),
    "Quốc lộ 1A (Thường Tín)": (20.8707, 105.8771),
    "Cầu Nhật Tân (Tây Hồ)": (21.0933, 105.8200),
}

# HERE trả về MỌI đoạn đường giao với vòng tròn 500 m (có khi vài chục đoạn, kể cả
# ngõ nhỏ). Tuyến = TẤT CẢ các đoạn có mô tả chứa từ khóa dưới đây (HERE viết không
# dấu; một tuyến thường gồm nhiều đoạn: mỗi chiều, mỗi nhánh), tốc độ lấy trung bình
# theo chiều dài. Nếu không đoạn nào khớp thì lấy một đoạn gần tâm vòng tròn nhất.
HERE_MATCH = {
    "Vành Đai 3 trên cao (Mai Dịch)": "Mai Dich",
    "Cầu Thanh Trì (Hoàng Mai)": "Thanh Tri",
    "Đại lộ Thăng Long (Nam Từ Liêm)": "Thang Long",
    "Quốc lộ 1A (Thường Tín)": "1A",  # HERE ghi "1A" hoặc "1A/Cao Toc Phap Van"
    "Cầu Nhật Tân (Tây Hồ)": "Nhat Tan",
}

ALL_ROADS = {**TOMTOM_ROADS, **HERE_ROADS}

HANOI_CENTER = (21.0285, 105.8542)
