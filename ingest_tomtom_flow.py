import requests
import mysql.connector
from datetime import datetime

from config import DB_CONFIG as db_config, redact, require


API_KEY = require('TOMTOM_API_KEY')

# Tọa độ 12 điểm nóng giao thông tại Hà Nội (Vĩ độ, Kinh độ)
HOTSPOTS = {
    "Vành Đai 3 (Khuất Duy Tiến)": "21.0029,105.7956",
    "Nguyễn Trãi (Thanh Xuân)": "20.9934,105.8056",
    "Đường Láng (Đống Đa)": "21.0152,105.8033",
    "Trường Chinh (Ngã Tư Sở)": "21.0000,105.8286",
    "Giải Phóng (Hoàng Mai)": "20.9881,105.8415",
    "Trần Duy Hưng (Cầu Giấy)": "21.0066,105.7984",
    "Tôn Đức Thắng (Đống Đa)": "21.0258,105.8297",
    "Kim Mã (Ba Đình)": "21.0311,105.8197",
    "Cầu Chương Dương": "21.0383,105.8617",
    "Phạm Văn Đồng (Bắc Từ Liêm)": "21.0504,105.7825",
    "Minh Khai (Hai Bà Trưng)": "20.9984,105.8569",
    "Tây Sơn (Đống Đa)": "21.0101,105.8236"
}

def ingest_flow():
    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor()
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    failures = []

    try:
        for road_name, coordinates in HOTSPOTS.items():
            # Gọi API Flow của TomTom
            url = f"https://api.tomtom.com/traffic/services/4/flowSegmentData/absolute/10/json?point={coordinates}&key={API_KEY}"
            try:
                response = requests.get(url, timeout=15)
            except requests.RequestException as e:
                print(f"[TomTom] Lỗi kết nối {road_name}: {redact(e)}")
                failures.append(road_name)
                continue

            if response.status_code != 200:
                print(f"[TomTom] Lỗi HTTP {response.status_code} tại {road_name}: {response.text[:200]}")
                failures.append(road_name)
            else:
                data = response.json().get('flowSegmentData', {})
                current_speed = data.get('currentSpeed', 0)
                free_flow_speed = data.get('freeFlowSpeed', 0)
                travel_time = data.get('currentTravelTime', 0)
                confidence = data.get('confidence', 0.0)

                # Lưu vào database
                cursor.execute("""
                    INSERT INTO fact_flow (road_name, record_time, current_speed, free_flow_speed, travel_time, confidence)
                    VALUES (%s, %s, %s, %s, %s, %s)
                """, (road_name, now, current_speed, free_flow_speed, travel_time, confidence))
        
        conn.commit()
    finally:
        cursor.close()
        conn.close()

    # Chỉ fail khi toàn bộ các điểm đều lỗi (vd. key hết hạn, mất mạng)
    if len(failures) == len(HOTSPOTS):
        raise RuntimeError(f"[TomTom] Tất cả {len(failures)} tuyến đều lỗi API")
    if failures:
        print(f"[TomTom] Cảnh báo: {len(failures)} tuyến lỗi: {failures}")
    print(f"Đã cập nhật dữ liệu tốc độ {len(HOTSPOTS) - len(failures)}/{len(HOTSPOTS)} tuyến đường lúc {now}")

if __name__ == "__main__":
    ingest_flow()