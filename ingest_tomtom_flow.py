import requests
import mysql.connector
from datetime import datetime

from config import DB_CONFIG as db_config, redact, require
from db_schema import ensure_map_schema, save_road_geometry
from roads import TOMTOM_ROADS


API_KEY = require('TOMTOM_API_KEY')

# Danh sách tuyến và tọa độ dùng chung với dashboard: xem roads.py
HOTSPOTS = {name: f"{lat},{lon}" for name, (lat, lon) in TOMTOM_ROADS.items()}

def ingest_flow():
    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor()
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    failures = []

    try:
        ensure_map_schema(cursor)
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

                # Hình dạng đoạn đường được đo, để vẽ lên bản đồ
                points = data.get('coordinates', {}).get('coordinate', [])
                path = [[p['longitude'], p['latitude']] for p in points]
                save_road_geometry(cursor, road_name, 'tomtom', [path], now)
        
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