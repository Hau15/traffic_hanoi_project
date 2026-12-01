"""Pipeline thu thập và biến đổi dữ liệu giao thông. Chạy: python -m pipeline <job>

  tomtom-flow  tốc độ 12 tuyến từ TomTom Flow API         -> fact_flow, road_geometry
  here-flow    tốc độ 5 tuyến từ HERE Traffic API v7        -> fact_flow, road_geometry
  incidents    sự cố toàn Hà Nội từ TomTom Incident API     -> traffic_incidents
  transform    nạp sự cố mới vào Star Schema (tăng dần)     -> dim_time, dim_location, fact_traffic
  quality      kiểm tra tuyến bị mất dữ liệu / sự cố quá cũ (lỗi nếu có)
  rename-road  "Tên cũ" "Tên mới": đổi tên tuyến ở mọi bảng, giữ nguyên lịch sử (xem pipeline/rename.py)

Cấu trúc:
  sources/     mỗi API một adapter: gọi API, đổi đơn vị, trả về FlowReading / Incident
  models.py    FlowReading, Incident (dữ liệu đã chuẩn hóa, đơn vị ghi trong tên trường)
  ingest.py    MỘT vòng lặp thu thập dùng chung cho mọi nguồn tốc độ (xử lý lỗi từng tuyến)
  repository.py  mọi câu INSERT/SELECT của pipeline
  db.py        kết nối (context manager), tạo/bổ sung schema
"""
