# Hanoi Traffic Project

Dự án thu thập, lưu trữ, xử lý và trực quan hóa dữ liệu giao thông tại Hà Nội. Dữ liệu được lấy từ các API TomTom và HERE, lưu trong MySQL, xử lý theo mô hình Star Schema và hiển thị bằng dashboard Streamlit. Có thể dùng Airflow để lên lịch chạy các luồng thu thập dữ liệu.

> **Lưu ý bảo mật:** Các script hiện có thông tin xác thực/API key được ghi trực tiếp trong mã nguồn. Hãy thu hồi/đổi các API key đã từng commit lên GitHub, không đưa key mới vào README hoặc commit, và chuyển chúng sang biến môi trường trước khi chạy thật.

## Mục lục

- [Chức năng](#chức-năng)
- [Công nghệ sử dụng](#công-nghệ-sử-dụng)
- [Kiến trúc và cấu trúc dự án](#kiến-trúc-và-cấu-trúc-dự-án)
- [Luồng hoạt động](#luồng-hoạt-động)
- [Yêu cầu](#yêu-cầu)
- [Cài đặt](#cài-đặt)
- [Cấu hình cơ sở dữ liệu](#cấu-hình-cơ-sở-dữ-liệu)
- [Cấu hình API](#cấu-hình-api)
- [Chạy dự án](#chạy-dự-án)
- [Airflow](#airflow)
- [Cấu trúc dữ liệu](#cấu-trúc-dữ-liệu)
- [Khắc phục sự cố](#khắc-phục-sự-cố)
- [Hạn chế hiện tại](#hạn-chế-hiện-tại)
- [Giấy phép](#giấy-phép)

## Chức năng

- Thu thập dữ liệu tốc độ và thời gian di chuyển tại các điểm nóng giao thông ở Hà Nội từ TomTom.
- Thu thập luồng giao thông tại một số điểm từ HERE Traffic API.
- Thu thập sự cố giao thông trong vùng bounding box Hà Nội từ TomTom.
- Chuyển dữ liệu sự cố vào các bảng chiều và bảng sự kiện theo mô hình Star Schema.
- Hiển thị tốc độ mới nhất, lịch sử tốc độ/thời gian di chuyển và các sự cố trên dashboard.
- Định nghĩa DAG Airflow chạy hai luồng TomTom Flow và HERE theo lịch 10 phút.

## Công nghệ sử dụng

| Công nghệ | Vai trò trong dự án |
|---|---|
| **Python** | Ngôn ngữ viết các script thu thập, biến đổi dữ liệu và dashboard. |
| **TomTom Traffic APIs** | Cung cấp dữ liệu tốc độ/luồng giao thông và sự cố giao thông. |
| **HERE Traffic API v7** | Cung cấp dữ liệu luồng giao thông tại các điểm được cấu hình. |
| **Requests** | Gửi HTTP request đến các API giao thông. |
| **MySQL 8.0** | Lưu trữ dữ liệu lưu lượng, sự cố và các bảng phục vụ phân tích. |
| **mysql-connector-python** | Kết nối Python với MySQL để đọc và ghi dữ liệu. |
| **Docker Compose** | Khởi chạy MySQL trong container và duy trì dữ liệu qua volume. |
| **Apache Airflow** | Lên lịch và điều phối các tác vụ ingest TomTom Flow và HERE; Airflow không được khởi chạy bởi Compose hiện tại. |
| **Pandas** | Đọc kết quả truy vấn MySQL thành DataFrame để hiển thị. |
| **Streamlit** | Xây dựng giao diện dashboard tương tác. |
| **Plotly Express** | Vẽ biểu đồ lịch sử tốc độ và thời gian di chuyển. |
| **SQL / Star Schema** | Tổ chức dữ liệu sự cố với bảng fact và các bảng dimension thời gian, địa điểm. |

## Kiến trúc và cấu trúc dự án

```text
.
├── airflow/
│   └── dags/
│       └── tomtom_dag.py       # DAG lên lịch các script ingest
├── dashboard.py                # Dashboard Streamlit
├── docker-compose.yml          # MySQL 8.0
├── ingest_flow.py              # Thu thập tốc độ từ TomTom Flow API
├── ingest_here.py              # Thu thập dữ liệu từ HERE Traffic API
├── ingest_tomtom.py            # Thu thập sự cố từ TomTom Incident API
└── transform_data.py           # Nạp dữ liệu sự cố vào Star Schema
```

## Luồng hoạt động

Sơ đồ dưới đây thể hiện luồng dữ liệu ở mức tổng quan. Airflow chạy định kỳ hai tác vụ TomTom Flow và HERE song song. Thu thập sự cố TomTom (`ingest_tomtom.py`) và biến đổi Star Schema (`transform_data.py`) hiện được chạy thủ công; chúng chưa được đưa vào DAG.

```mermaid
flowchart LR
    subgraph Sources["Nguồn dữ liệu giao thông"]
        TTFlow["TomTom Flow API"]
        TTIncident["TomTom Incident API"]
        HERE["HERE Traffic API"]
    end

    subgraph Orchestration["Lập lịch tùy chọn"]
        AF["Apache Airflow<br/>DAG: mỗi 10 phút"]
    end

    subgraph Ingestion["Thu thập dữ liệu"]
        FlowScript["ingest_flow.py"]
        IncidentScript["ingest_tomtom.py<br/>(chạy thủ công)"]
        HereScript["ingest_here.py"]
    end

    subgraph Storage["Lưu trữ MySQL 8.0"]
        FlowTable[("fact_flow")]
        RawIncident[("traffic_incidents")]
        Dimensions[("dim_time<br/>dim_location")]
        TrafficFact[("fact_traffic")]
    end

    Transform["transform_data.py<br/>(chạy thủ công)"]
    Dashboard["dashboard.py<br/>Streamlit + Pandas + Plotly"]
    User["Người dùng"]

    TTFlow --> FlowScript
    TTIncident --> IncidentScript
    HERE --> HereScript
    AF -. "lập lịch song song" .-> FlowScript
    AF -. "lập lịch song song" .-> HereScript
    FlowScript --> FlowTable
    HereScript --> FlowTable
    IncidentScript --> RawIncident
    RawIncident --> Transform
    Transform --> Dimensions
    Transform --> TrafficFact
    FlowTable --> Dashboard
    Dimensions --> Dashboard
    TrafficFact --> Dashboard
    Dashboard --> User
```

**Tóm tắt các bước xử lý:**

1. Các script gọi API TomTom/HERE và lấy dữ liệu giao thông theo tọa độ hoặc vùng đã cấu hình.
2. Dữ liệu luồng giao thông được ghi vào `fact_flow`; dữ liệu sự cố ban đầu được ghi vào `traffic_incidents`.
3. `transform_data.py` lấy dữ liệu sự cố thô, nạp chiều thời gian và địa điểm, rồi ghi các bản ghi phân tích vào `fact_traffic`.
4. `dashboard.py` truy vấn MySQL, hiển thị chỉ số hiện tại, biểu đồ lịch sử và danh sách sự cố; giao diện tự làm mới khoảng mỗi 60 giây.

## Yêu cầu

- Python 3.9 trở lên (khuyến nghị).
- Docker và Docker Compose plugin.
- Tài khoản/API key hợp lệ cho TomTom và HERE nếu muốn chạy các tác vụ tương ứng.
- Airflow chỉ cần thiết nếu muốn chạy lịch tự động.

Các thư viện Python được mã nguồn sử dụng:

```text
requests
mysql-connector-python
pandas
streamlit
plotly
```

Cài đặt thư viện:

```bash
python -m venv .venv
source .venv/bin/activate        # Linux/macOS
# .venv\Scripts\activate         # Windows PowerShell
python -m pip install requests mysql-connector-python pandas streamlit plotly
```

## Cài đặt

Clone repository và vào thư mục dự án:

```bash
git clone https://github.com/Hau15/traffic_hanoi_project.git
cd traffic_hanoi_project
```

Khởi động MySQL:

```bash
docker compose up -d mysql-db
```

Compose hiện tại tạo MySQL 8.0, database `traffic_db`, ánh xạ cổng `3306` và lưu dữ liệu trong Docker volume `mysql_data`.

> Cấu hình trong `docker-compose.yml` hiện dùng thông tin mặc định, không phù hợp môi trường production. Hãy đổi mật khẩu và không dùng tài khoản `root` cho ứng dụng trong môi trường triển khai thực tế.

## Cấu hình cơ sở dữ liệu

Các script hiện đang kết nối đến `localhost:3306` với database `traffic_db`. Một số script còn ghi thông tin kết nối trực tiếp trong mã nguồn. Cần cập nhật cấu hình trong các script cho khớp môi trường trước khi chạy.

Compose **chỉ khởi tạo database**, không tự tạo toàn bộ bảng mà các script cần. Có thể tạo các bảng tối thiểu dưới đây sau khi MySQL sẵn sàng:

```sql
USE traffic_db;

CREATE TABLE IF NOT EXISTS fact_flow (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    road_name VARCHAR(255) NOT NULL,
    record_time DATETIME NOT NULL,
    current_speed DECIMAL(8, 2) NOT NULL DEFAULT 0,
    free_flow_speed DECIMAL(8, 2) NOT NULL DEFAULT 0,
    travel_time INT NOT NULL DEFAULT 0,
    confidence DECIMAL(5, 4) NULL,
    api_source VARCHAR(32) NULL DEFAULT 'tomtom',
    INDEX idx_flow_road_time (road_name, record_time)
);

CREATE TABLE IF NOT EXISTS traffic_incidents (
    id INT AUTO_INCREMENT PRIMARY KEY,
    incident_id VARCHAR(100) NOT NULL,
    magnitude_of_delay INT DEFAULT 0,
    from_road VARCHAR(255) DEFAULT '',
    to_road VARCHAR(255) DEFAULT '',
    length INT DEFAULT 0,
    delay INT DEFAULT 0,
    record_time DATETIME NOT NULL,
    INDEX idx_incident_record_time (incident_id, record_time)
);

CREATE TABLE IF NOT EXISTS dim_time (
    time_id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    record_time DATETIME NOT NULL,
    record_date DATE NULL,
    record_hour TINYINT NULL,
    day_of_week TINYINT NULL,
    UNIQUE KEY uq_dim_time_record_time (record_time)
);

CREATE TABLE IF NOT EXISTS dim_location (
    location_id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    from_road VARCHAR(255) NOT NULL DEFAULT '',
    to_road VARCHAR(255) NOT NULL DEFAULT '',
    UNIQUE KEY uq_dim_location_roads (from_road, to_road)
);

CREATE TABLE IF NOT EXISTS fact_traffic (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    incident_id VARCHAR(100) NOT NULL,
    time_id BIGINT NOT NULL,
    location_id BIGINT NOT NULL,
    magnitude_of_delay INT DEFAULT 0,
    length INT DEFAULT 0,
    delay INT DEFAULT 0,
    UNIQUE KEY uq_fact_traffic_incident_time (incident_id, time_id),
    INDEX idx_fact_traffic_time (time_id),
    INDEX idx_fact_traffic_location (location_id)
);
```

> Đây là schema tối thiểu tương thích với các câu lệnh hiện có, không phải migration hoàn chỉnh. Nên quản lý schema bằng migration và kiểm thử trên bản sao dữ liệu trước khi triển khai.

## Cấu hình API

Các script cần API key tương ứng:

- `ingest_flow.py`: TomTom Flow API.
- `ingest_tomtom.py`: TomTom Incident Details API.
- `ingest_here.py`: HERE Traffic API.

Mã nguồn hiện tại đang khai báo key trực tiếp trong file. Trước khi chạy, hãy thu hồi/đổi key đã lộ và sửa mã nguồn để đọc key từ biến môi trường hoặc secret manager. Ví dụ lấy biến môi trường trong Python:

```python
import os

TOMTOM_API_KEY = os.environ["TOMTOM_API_KEY"]
HERE_API_KEY = os.environ["HERE_API_KEY"]
```

Có thể khai báo trong terminal cho phiên làm việc hiện tại:

```bash
export TOMTOM_API_KEY="your-new-tomtom-key"
export HERE_API_KEY="your-new-here-key"
```

Trên Windows PowerShell:

```powershell
$env:TOMTOM_API_KEY = "your-new-tomtom-key"
$env:HERE_API_KEY = "your-new-here-key"
```

Chỉ dùng các lệnh này sau khi đã sửa script để đọc các biến môi trường đó. Không commit file `.env` chứa key.

## Chạy dự án

Đảm bảo MySQL đang chạy, schema đã được tạo, thông tin kết nối và API key đã được cấu hình.

Thu thập tốc độ từ TomTom:

```bash
python ingest_flow.py
```

Thu thập sự cố từ TomTom:

```bash
python ingest_tomtom.py
```

Thu thập luồng giao thông từ HERE:

```bash
python ingest_here.py
```

Chuyển dữ liệu sự cố sang Star Schema:

```bash
python transform_data.py
```

Chạy dashboard:

```bash
streamlit run dashboard.py
```

Sau đó mở địa chỉ Streamlit hiển thị trong terminal (thường là `http://localhost:8501`). Dashboard tự tải lại sau khoảng 60 giây.

### Thứ tự dữ liệu gợi ý

1. Chạy `ingest_tomtom.py` để tạo bảng `traffic_incidents` (hoặc tạo bảng bằng schema bên trên) và thu thập sự cố.
2. Chạy `transform_data.py` để nạp các bảng `dim_time`, `dim_location` và `fact_traffic`.
3. Chạy `ingest_flow.py` và/hoặc `ingest_here.py` để ghi dữ liệu vào `fact_flow`.
4. Chạy `dashboard.py` để xem dashboard.

Dashboard cần có dữ liệu trong `fact_flow` và các bảng Star Schema. Nếu chưa có dữ liệu, một số phần có thể hiển thị trống.

## Airflow

DAG `hanoi_traffic_master_pipeline` được định nghĩa trong `airflow/dags/tomtom_dag.py`, đặt lịch 10 phút một lần và chạy các task TomTom Flow và HERE song song.

DAG hiện chứa đường dẫn tuyệt đối của một máy cá nhân (`/home/bui-duc-hau/traffic_hanoi_project/...`). Trước khi sử dụng, cần:

1. Cài đặt và khởi động Airflow theo hướng dẫn tương ứng với môi trường triển khai.
2. Đưa DAG vào thư mục DAG mà Airflow đang theo dõi.
3. Sửa các đường dẫn script trong DAG thành đường dẫn đúng trên máy/worker chạy Airflow.
4. Đảm bảo Python dependencies, quyền truy cập MySQL và API keys có sẵn trong môi trường của worker.
5. Bật DAG trong giao diện Airflow.

`docker-compose.yml` hiện chỉ khởi chạy MySQL, **không** khởi chạy Airflow.

## Cấu trúc dữ liệu

| Bảng | Mục đích |
|---|---|
| `fact_flow` | Lịch sử tốc độ, tốc độ thông thoáng và thời gian di chuyển theo tuyến đường. |
| `traffic_incidents` | Dữ liệu sự cố thô lấy từ TomTom. |
| `dim_time` | Chiều thời gian dùng để phân tích sự cố. |
| `dim_location` | Chiều tuyến đường/vị trí dùng để phân tích sự cố. |
| `fact_traffic` | Bảng sự kiện giao thông được tạo từ dữ liệu sự cố và các bảng chiều. |

## Khắc phục sự cố

- **Không kết nối được MySQL:** kiểm tra `docker compose ps`, cổng `3306`, thông tin đăng nhập và database `traffic_db`.
- **Unknown database/table:** chờ MySQL khởi động xong và tạo các bảng cần thiết theo phần [Cấu hình cơ sở dữ liệu](#cấu-hình-cơ-sở-dữ-liệu).
- **API trả lỗi hoặc không có dữ liệu:** kiểm tra API key, quyền sử dụng dịch vụ, giới hạn request, tham số tọa độ và kết nối Internet.
- **Dashboard báo lỗi bảng/cột:** xác nhận schema khớp với các truy vấn trong `dashboard.py`, và đã chạy các bước ingest/transform cần thiết.
- **Airflow không chạy task:** xác nhận DAG đã được nạp, đường dẫn script đúng trên worker và các biến môi trường/dependencies được cấu hình trong môi trường Airflow.

## Hạn chế hiện tại

- Cấu hình DB và API key đang nằm trong mã nguồn; cần chuyển sang biến môi trường và đổi các key đã commit.
- Docker Compose chưa có health check, khởi tạo schema tự động hoặc dịch vụ Airflow.
- DAG dùng đường dẫn tuyệt đối phụ thuộc máy và chạy các script bằng `python3`.
- Các script hiện chưa có cơ chế cấu hình dùng chung, quản lý lỗi/retry nhất quán hoặc kiểm thử tự động.
- Script HERE tạo `time_id` theo phút, trong khi các đường ingest khác dùng `record_time`; cần thống nhất quy tắc thời gian nếu mở rộng pipeline.

## Giấy phép

Repository hiện chưa khai báo giấy phép. Hãy bổ sung LICENSE nếu muốn quy định rõ cách người khác được sử dụng, sửa đổi hoặc phân phối dự án.
