"""Pipeline thu thập và biến đổi dữ liệu giao thông. Chạy: python -m pipeline <job>

  tomtom-flow  tốc độ 12 tuyến từ TomTom Flow API         -> fact_flow, road_geometry
  here-flow    tốc độ 5 tuyến từ HERE Traffic API v7        -> fact_flow, road_geometry
  tomtom-tiles giao thông mọi con đường nội thành từ TomTom Vector Flow Tiles, gom theo ô H3 -> fact_cell_flow
  incidents    sự cố toàn Hà Nội từ TomTom Incident API     -> traffic_incidents
  transform    nạp sự cố mới vào Star Schema (tăng dần)     -> dim_time, dim_location, fact_traffic
  marts        bảng tổng hợp theo giờ + view cho người phân tích (tăng dần) -> mart_*, v_*
  report       báo cáo ngày + tuần (Markdown) cho người phân tích -> reports; [YYYY-MM-DD | all]
  cleanup      lưới quá 60 ngày -> file Parquet (archive/) rồi xóa; sự cố thô quá 7 ngày -> xóa
  weather      thời tiết Hà Nội theo giờ (Open-Meteo, không cần key): giờ đã qua + dự báo 2 ngày; mưa theo
               khu vực ~8 × 9 km quanh nội thành                -> weather_hourly, weather_area_hourly
  quality      kiểm tra tuyến bị mất dữ liệu / sự cố quá cũ (lỗi nếu có)
  rename-road  "Tên cũ" "Tên mới": đổi tên tuyến ở mọi bảng, giữ nguyên lịch sử (xem pipeline/rename.py)

Cấu trúc:
  sources/     mỗi API một adapter: gọi API, đổi đơn vị, trả về FlowReading / Incident
  models.py    FlowReading, Incident (dữ liệu đã chuẩn hóa, đơn vị ghi trong tên trường)
  ingest.py    MỘT vòng lặp thu thập dùng chung cho mọi nguồn tốc độ (xử lý lỗi từng tuyến),
               và một vòng lặp cho nguồn theo vùng (tải song song các tile, cộng các ô H3)
  repository.py  mọi câu INSERT/SELECT của pipeline
  db.py        kết nối (context manager), tạo/bổ sung schema
"""
