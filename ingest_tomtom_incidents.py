import requests
import mysql.connector
from datetime import datetime

from config import DB_CONFIG as db_config, redact, require
from db_schema import ensure_map_schema


# 2. Cấu hình TomTom API
API_KEY = require('TOMTOM_API_KEY')

# Tọa độ khung chữ nhật (Bounding Box) bao quanh khu vực trung tâm Hà Nội
BBOX = '105.50,20.80,106.20,21.30'
TOMTOM_URL = 'https://api.tomtom.com/traffic/services/5/incidentDetails'
# Mặc định API v5 chỉ trả về vài trường cơ bản, KHÔNG có tên đường (from/to),
# nên phải liệt kê rõ các trường cần lấy.
FIELDS = '{incidents{type,geometry{type,coordinates},properties{id,iconCategory,magnitudeOfDelay,from,to,length,delay}}}'
PARAMS = {'bbox': BBOX, 'key': API_KEY, 'fields': FIELDS}


def fetch_incidents():
    try:
        response = requests.get(TOMTOM_URL, params=PARAMS, timeout=30)
        response.raise_for_status()
    except requests.RequestException as e:
        # Thông báo lỗi gốc chứa URL kèm key: che key và bỏ traceback gốc
        raise RuntimeError(f"Lỗi gọi API TomTom: {redact(e)}") from None
    return response.json()


def midpoint(geometry):
    """Trả về (vĩ độ, kinh độ) điểm giữa của sự cố; GeoJSON lưu [kinh độ, vĩ độ]."""
    geometry = geometry or {}
    coords = geometry.get('coordinates') or []
    if geometry.get('type') == 'Point' and len(coords) >= 2:
        lon, lat = coords[:2]
    elif geometry.get('type') == 'LineString' and coords:
        lon, lat = coords[len(coords) // 2][:2]
    else:
        return None, None
    return lat, lon


def main():
    try:
        # Kết nối tới MySQL
        print("Đang kết nối tới MySQL...")
        conn = mysql.connector.connect(**db_config)
        cursor = conn.cursor()

        # Tạo bảng lưu dữ liệu nếu chưa tồn tại
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS traffic_incidents (
                id INT AUTO_INCREMENT PRIMARY KEY,
                incident_id VARCHAR(100),
                magnitude_of_delay INT,
                from_road VARCHAR(255),
                to_road VARCHAR(255),
                length INT,
                delay INT,
                record_time DATETIME,
                lat DOUBLE NULL,
                lon DOUBLE NULL
            )
        ''')
        ensure_map_schema(cursor)  # bổ sung cột lat/lon cho bảng đã tạo từ trước

        # Gọi API TomTom
        print("Đang gọi API TomTom lấy dữ liệu giao thông Hà Nội...")
        data = fetch_incidents()

        # Phân tích và lưu dữ liệu
        if 'incidents' in data:
            incidents = data['incidents']
            print(f"Tìm thấy {len(incidents)} điểm kẹt xe/sự cố. Đang lưu vào DB...")
            
            # Một mốc thời gian cho cả lô, để dashboard lấy đủ sự cố của lần chạy mới nhất
            now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            for inc in incidents:
                props = inc.get('properties', {})
                incident_id = props.get('id', '')
                magnitude = props.get('magnitudeOfDelay', 0)
                from_road = props.get('from', '')
                to_road = props.get('to', '')
                length = round(props.get('length') or 0)
                delay = props.get('delay') or 0  # API trả về null khi chưa ước tính được
                lat, lon = midpoint(inc.get('geometry'))

                # Lệnh Nạp dữ liệu
                sql = """INSERT INTO traffic_incidents 
                         (incident_id, magnitude_of_delay, from_road, to_road, length, delay, record_time, lat, lon)
                         VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)"""
                val = (incident_id, magnitude, from_road, to_road, length, delay, now, lat, lon)
                cursor.execute(sql, val)
            
            conn.commit()
            print("Hoàn tất! Dữ liệu đã nằm gọn trong MySQL.")
        else:
            raise RuntimeError(f"Phản hồi API không có trường 'incidents': {str(data)[:300]}")

    finally:
        if 'cursor' in locals():
            cursor.close()
        if 'conn' in locals():
            conn.close()

if __name__ == "__main__":
    main()