import math
import requests
import mysql.connector
from datetime import datetime

from config import DB_CONFIG, redact, require
from db_schema import ensure_map_schema, save_road_geometry
from roads import HERE_MATCH, HERE_ROADS

HERE_API_KEY = require("HERE_API_KEY")

HERE_URL = "https://data.traffic.hereapi.com/v7/flow"

# Danh sách tuyến và tọa độ dùng chung với dashboard: xem roads.py
HERE_HOTSPOTS = {name: f"{lat},{lon}" for name, (lat, lon) in HERE_ROADS.items()}

def distance_m(lat1, lon1, lat2, lon2):
    dy = (lat1 - lat2) * 111_000
    dx = (lon1 - lon2) * 111_000 * math.cos(math.radians(lat1))
    return math.hypot(dx, dy)


def pick_result(results, road_name):
    """Chọn đúng đoạn đường cần đo trong các kết quả HERE (xem HERE_MATCH trong roads.py)."""
    lat, lon = HERE_ROADS[road_name]
    keyword = HERE_MATCH.get(road_name, "").lower()

    def dist(result):
        points = [p for link in result.get('location', {}).get('shape', {}).get('links', [])
                  for p in link.get('points', [])]
        return min((distance_m(lat, lon, p['lat'], p['lng']) for p in points), default=math.inf)

    matches = [r for r in results if keyword and keyword in r.get('location', {}).get('description', '').lower()]
    return min(matches or results, key=dist)


def get_db_connection():
    return mysql.connector.connect(**DB_CONFIG)

def fetch_and_insert_here_data():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    current_time = datetime.now()
    failures = []
    ensure_map_schema(cursor)

    for road_name, coords in HERE_HOTSPOTS.items():
        # HERE API v7: lấy luồng giao thông trong vòng tròn 500 m; locationReferencing=shape
        # để API trả kèm hình dạng đoạn đường (danh sách điểm) phục vụ bản đồ.
        params = {"in": f"circle:{coords};r=500", "locationReferencing": "shape", "apiKey": HERE_API_KEY}

        try:
            response = requests.get(HERE_URL, params=params, timeout=15)
            if response.status_code == 200:
                data = response.json()
                if data.get('results'):
                    result = pick_result(data['results'], road_name)
                    current_flow = result['currentFlow']
                    
                    # API v7 trả về m/s, nhân 3.6 để đổi sang km/h
                    current_speed = int(current_flow['speed'] * 3.6)
                    free_flow = int(current_flow['freeFlow'] * 3.6)
                    
                    travel_time = int(1000 / (current_speed * 1000 / 3600)) if current_speed > 0 else 9999
                    
                    cursor.execute("""
                                            INSERT INTO fact_flow (road_name, current_speed, free_flow_speed, travel_time, record_time, api_source)
                                            VALUES (%s, %s, %s, %s, %s, %s)
                                        """, (road_name, current_speed, free_flow, travel_time, current_time, 'here'))
                    
                    links = result.get('location', {}).get('shape', {}).get('links', [])
                    paths = [[[pt['lng'], pt['lat']] for pt in link.get('points', [])] for link in links]
                    save_road_geometry(cursor, road_name, 'here', paths, current_time)

                    print(f"[HERE] Ghi thành công dữ liệu cho: {road_name}")
                else:
                    print(f"[HERE] Không có xe chạy qua {road_name} lúc này.")
            else:
                print(f"[HERE] Lỗi HTTP {response.status_code} tại {road_name}: {response.text}")
                failures.append(road_name)
        except requests.RequestException as e:
            print(f"[HERE] Lỗi kết nối {road_name}: {redact(e)}")
            failures.append(road_name)

    conn.commit()
    cursor.close()
    conn.close()

    # Lỗi DB vẫn được ném ra ngoài như bình thường; lỗi API chỉ làm task fail
    # khi toàn bộ các điểm đều thất bại (vd. key hết hạn, mất mạng).
    if len(failures) == len(HERE_HOTSPOTS):
        raise RuntimeError(f"[HERE] Tất cả {len(failures)} điểm đều lỗi API")
    if failures:
        print(f"[HERE] Cảnh báo: {len(failures)} điểm lỗi: {failures}")
    print("HOÀN TẤT LUỒNG DỮ LIỆU HERE API!")

if __name__ == "__main__":
    fetch_and_insert_here_data()