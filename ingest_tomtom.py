import requests
import mysql.connector
from datetime import datetime

# 1. Cấu hình kết nối MySQL (Đã map cổng 3306 ra ngoài Ubuntu)
db_config = {
    'host': 'localhost',
    'user': 'root',
    'password': 'root',
    'database': 'traffic_db'
}

# 2. Cấu hình TomTom API
# ĐIỀN API KEY CỦA BẠN VÀO DÒNG BÊN DƯỚI:
API_KEY = '1bvDB1xz8RrsVXp4MyrPFPKnkkiQt6Q9'

# Tọa độ khung chữ nhật (Bounding Box) bao quanh khu vực trung tâm Hà Nội
BBOX = '105.50,20.80,106.20,21.30'
TOMTOM_URL = f'https://api.tomtom.com/traffic/services/5/incidentDetails?bbox={BBOX}&key={API_KEY}'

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
                record_time DATETIME
            )
        ''')

        # Gọi API TomTom
        print("Đang gọi API TomTom lấy dữ liệu giao thông Hà Nội...")
        response = requests.get(TOMTOM_URL)
        data = response.json()

        # Phân tích và lưu dữ liệu
        if 'incidents' in data:
            incidents = data['incidents']
            print(f"Tìm thấy {len(incidents)} điểm kẹt xe/sự cố. Đang lưu vào DB...")
            
            for inc in incidents:
                props = inc.get('properties', {})
                incident_id = props.get('id', '')
                magnitude = props.get('magnitudeOfDelay', 0)
                from_road = props.get('from', '')
                to_road = props.get('to', '')
                length = props.get('length', 0)
                delay = props.get('delay', 0)
                now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

                # Lệnh Nạp dữ liệu
                sql = """INSERT INTO traffic_incidents 
                         (incident_id, magnitude_of_delay, from_road, to_road, length, delay, record_time) 
                         VALUES (%s, %s, %s, %s, %s, %s, %s)"""
                val = (incident_id, magnitude, from_road, to_road, length, delay, now)
                cursor.execute(sql, val)
            
            conn.commit()
            print("Hoàn tất! Dữ liệu đã nằm gọn trong MySQL.")
        else:
            print("Không tìm thấy dữ liệu sự cố hoặc phản hồi API bị lỗi:", data)

    except Exception as e:
        print(f"Có lỗi xảy ra: {e}")
    finally:
        if 'cursor' in locals():
            cursor.close()
        if 'conn' in locals():
            conn.close()

if __name__ == "__main__":
    main()