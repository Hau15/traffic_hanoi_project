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


def pick_results(results, road_name):
    """Chọn các đoạn thuộc tuyến cần đo trong kết quả HERE (xem HERE_MATCH trong roads.py).

    Một tuyến thường gồm nhiều đoạn cùng tên (mỗi chiều đường, mỗi nhánh cầu vượt), có cả
    mẩu chỉ vài chục mét: lấy TẤT CẢ các đoạn khớp tên. Nếu không đoạn nào khớp tên thì
    lấy một đoạn gần tâm vòng tròn nhất.
    """
    lat, lon = HERE_ROADS[road_name]
    keyword = HERE_MATCH.get(road_name, "").lower()
    usable = [r for r in results if r.get('currentFlow', {}).get('speed') is not None]

    def dist(result):
        points = [p for link in result.get('location', {}).get('shape', {}).get('links', [])
                  for p in link.get('points', [])]
        return min((distance_m(lat, lon, p['lat'], p['lng']) for p in points), default=math.inf)

    matches = [r for r in usable if keyword and keyword in r.get('location', {}).get('description', '').lower()]
    return matches or ([min(usable, key=dist)] if usable else [])


def combine_flow(results):
    """Tốc độ hiện tại / bình thường (m/s) trung bình theo chiều dài các đoạn."""
    weights = [max(r.get('location', {}).get('length') or 0, 1) for r in results]
    total = sum(weights)
    speed = sum(w * r['currentFlow']['speed'] for w, r in zip(weights, results)) / total
    free = sum(w * (r['currentFlow'].get('freeFlow') or r['currentFlow']['speed'])
               for w, r in zip(weights, results)) / total
    return speed, free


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
                chosen = pick_results(data.get('results', []), road_name)
                if chosen:
                    speed, free = combine_flow(chosen)

                    # API v7 trả về m/s, nhân 3.6 để đổi sang km/h
                    current_speed = round(speed * 3.6)
                    free_flow = round(free * 3.6)
                    
                    travel_time = int(1000 / (current_speed * 1000 / 3600)) if current_speed > 0 else 9999
                    
                    cursor.execute("""
                                            INSERT INTO fact_flow (road_name, current_speed, free_flow_speed, travel_time, record_time, api_source)
                                            VALUES (%s, %s, %s, %s, %s, %s)
                                        """, (road_name, current_speed, free_flow, travel_time, current_time, 'here'))
                    
                    paths = [[[pt['lng'], pt['lat']] for pt in link.get('points', [])]
                             for r in chosen for link in r.get('location', {}).get('shape', {}).get('links', [])]
                    save_road_geometry(cursor, road_name, 'here', paths, current_time)

                    length = sum(r.get('location', {}).get('length') or 0 for r in chosen)
                    print(f"[HERE] Ghi thành công dữ liệu cho: {road_name} "
                          f"({len(chosen)} đoạn, {length / 1000:.1f} km, {current_speed}/{free_flow} km/h)")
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