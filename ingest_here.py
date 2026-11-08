import requests
import mysql.connector
from datetime import datetime

HERE_API_KEY = "L1B71EUAjYbUQi5KpbRb8DDz-P3Bn8Xb6V80DSGOQJY"

HERE_HOTSPOTS = {
    "Vành Đai 3 trên cao (Mai Dịch)": "21.0366,105.7780",
    "Cầu Thanh Trì (Hoàng Mai)": "20.9855,105.9038",
    "Đại lộ Thăng Long (Nam Từ Liêm)": "21.0118,105.7667",
    "Quốc lộ 1A (Cầu Giẽ)": "20.8920,105.8920",
    "Cầu Nhật Tân (Tây Hồ)": "21.0933,105.8200"
}

def get_db_connection():
    return mysql.connector.connect(
        host='localhost', 
        user='root', 
        password='root', 
        database='traffic_db'
    )

def fetch_and_insert_here_data():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    current_time = datetime.now()
    time_id = int(current_time.strftime('%Y%m%d%H%M'))
    
    cursor.execute("INSERT IGNORE INTO dim_time (time_id, record_time) VALUES (%s, %s)", (time_id, current_time))
    
    for road_name, coords in HERE_HOTSPOTS.items():
        # HERE API v7 sử dụng endpoint data.traffic.hereapi.com và tham số in=circle
        url = f"https://data.traffic.hereapi.com/v7/flow?in=circle:{coords};r=500&locationReferencing=olr&apiKey={HERE_API_KEY}"
        
        try:
            response = requests.get(url)
            if response.status_code == 200:
                data = response.json()
                if data.get('results'):
                    current_flow = data['results'][0]['currentFlow']
                    
                    # API v7 trả về m/s, nhân 3.6 để đổi sang km/h
                    current_speed = int(current_flow['speed'] * 3.6)
                    free_flow = int(current_flow['freeFlow'] * 3.6)
                    
                    travel_time = int(1000 / (current_speed * 1000 / 3600)) if current_speed > 0 else 9999
                    
                    location_id = abs(hash(road_name)) % (10**8)
                    cursor.execute("""
                                            INSERT IGNORE INTO dim_location (location_id, from_road, to_road) 
                                            VALUES (%s, %s, %s)
                                        """, (location_id, road_name, ""))
                                   
                    cursor.execute("""
                                            INSERT INTO fact_flow (road_name, current_speed, free_flow_speed, travel_time, record_time, api_source)
                                            VALUES (%s, %s, %s, %s, %s, %s)
                                        """, (road_name, current_speed, free_flow, travel_time, current_time, 'here'))
                    
                    print(f"[HERE] Ghi thành công dữ liệu cho: {road_name}")
                else:
                    print(f"[HERE] Không có xe chạy qua {road_name} lúc này.")
            else:
                print(f"[HERE] Lỗi HTTP {response.status_code} tại {road_name}: {response.text}")
        except Exception as e:
            print(f"[HERE] Lỗi thực thi {road_name}: {e}")
            
    conn.commit()
    cursor.close()
    conn.close()
    print("HOÀN TẤT LUỒNG DỮ LIỆU HERE API!")

if __name__ == "__main__":
    fetch_and_insert_here_data()