# Hanoi Traffic Project

Dự án thu thập, lưu trữ, xử lý và trực quan hóa dữ liệu giao thông tại Hà Nội. Dữ liệu được lấy từ các API TomTom và HERE, lưu trong MySQL, xử lý theo mô hình Star Schema và hiển thị bằng dashboard Streamlit. Có thể dùng Airflow để lên lịch chạy các luồng thu thập dữ liệu.

> **Lưu ý bảo mật:** API key và thông tin kết nối DB được đọc từ file `.env` (không commit lên git). Các key từng xuất hiện trong lịch sử git đã bị thu hồi. Không bao giờ ghi key vào mã nguồn, README hay commit.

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
- DAG Airflow chạy toàn bộ pipeline mỗi 10 phút: tốc độ TomTom, tốc độ HERE, sự cố TomTom và biến đổi Star Schema.

## Công nghệ sử dụng

| Công nghệ | Vai trò trong dự án |
|---|---|
| **Python** | Ngôn ngữ viết các script thu thập, biến đổi dữ liệu và dashboard. |
| **TomTom Traffic APIs** | Cung cấp dữ liệu tốc độ/luồng giao thông và sự cố giao thông. |
| **HERE Traffic API v7** | Cung cấp dữ liệu luồng giao thông tại các điểm được cấu hình. |
| **Requests** | Gửi HTTP request đến các API giao thông. |
| **MySQL 8.0** | Lưu trữ dữ liệu lưu lượng, sự cố và các bảng phục vụ phân tích. |
| **mysql-connector-python** | Kết nối Python với MySQL để đọc và ghi dữ liệu. |
| **Docker / Docker Compose** | Compose khởi chạy MySQL và lưu dữ liệu qua volume; `Dockerfile` đóng gói dashboard. |
| **Apache Airflow** | Lên lịch và điều phối toàn bộ pipeline thu thập và biến đổi; Airflow không được khởi chạy bởi Compose hiện tại. |
| **Pandas** | Đọc kết quả truy vấn MySQL thành DataFrame để hiển thị. |
| **Streamlit** | Xây dựng giao diện dashboard tương tác. |
| **Plotly Express / pydeck** | Vẽ biểu đồ và bản đồ trạng thái giao thông (pydeck được cài kèm Streamlit). |
| **SQL / Star Schema** | Tổ chức dữ liệu sự cố với bảng fact và các bảng dimension thời gian, địa điểm. |

## Kiến trúc và cấu trúc dự án

```text
.
├── airflow/
│   └── dags/
│       └── tomtom_dag.py          # DAG lên lịch toàn bộ pipeline
├── config.py                      # Đọc .env, cấu hình DB dùng chung, che key trong log
├── roads.py                       # Danh sách tuyến đường + tọa độ (dùng chung)
├── db_schema.py                   # Tự tạo bảng road_geometry, cột lat/lon cho sự cố
├── .env.example                   # Mẫu file .env (sao chép thành .env)
├── dashboard.py                   # Dashboard Streamlit
├── docker-compose.yml             # MySQL 8.0
├── Dockerfile                     # Image chạy dashboard
├── requirements.txt               # Thư viện Python
├── ingest_tomtom_flow.py          # Thu thập tốc độ từ TomTom Flow API
├── ingest_tomtom_incidents.py     # Thu thập sự cố từ TomTom Incident API
├── ingest_here.py                 # Thu thập tốc độ từ HERE Traffic API
└── transform_data.py              # Nạp dữ liệu sự cố vào Star Schema
```

## Luồng hoạt động

Sơ đồ dưới đây thể hiện luồng dữ liệu ở mức tổng quan. Mỗi 10 phút, Airflow chạy song song hai tác vụ thu thập tốc độ (TomTom, HERE) và luồng sự cố; trong luồng sự cố, `transform_data.py` chỉ chạy sau khi `ingest_tomtom_incidents.py` thành công.

```mermaid
flowchart LR
    subgraph Sources["Nguồn dữ liệu giao thông"]
        TTFlow["TomTom Flow API"]
        TTIncident["TomTom Incident API"]
        HERE["HERE Traffic API"]
    end

    subgraph Orchestration["Lập lịch"]
        AF["Apache Airflow<br/>DAG: mỗi 10 phút"]
    end

    subgraph Ingestion["Thu thập dữ liệu"]
        FlowScript["ingest_tomtom_flow.py"]
        IncidentScript["ingest_tomtom_incidents.py"]
        HereScript["ingest_here.py"]
    end

    subgraph Storage["Lưu trữ MySQL 8.0"]
        FlowTable[("fact_flow")]
        RawIncident[("traffic_incidents")]
        Dimensions[("dim_time<br/>dim_location")]
        TrafficFact[("fact_traffic")]
    end

    Transform["transform_data.py"]
    Dashboard["dashboard.py<br/>Streamlit + Pandas + Plotly"]
    User["Người dùng"]

    TTFlow --> FlowScript
    TTIncident --> IncidentScript
    HERE --> HereScript
    AF -. "lập lịch song song" .-> FlowScript
    AF -. "lập lịch song song" .-> HereScript
    AF -. "lập lịch song song" .-> IncidentScript
    FlowScript --> FlowTable
    HereScript --> FlowTable
    IncidentScript --> RawIncident
    RawIncident --> Transform
    IncidentScript -. "xong thì chạy" .-> Transform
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

Cài đặt thư viện (danh sách nằm trong `requirements.txt`):

```bash
python -m venv venv
source venv/bin/activate         # Linux/macOS
# venv\Scripts\activate          # Windows PowerShell
python -m pip install -r requirements.txt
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

Thông tin kết nối được đọc từ các biến `DB_HOST`, `DB_USER`, `DB_PASSWORD`, `DB_NAME` trong `.env` (mặc định `localhost`, `root`/`root`, `traffic_db`). Tất cả script dùng chung cấu hình này qua `config.py`.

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

- `ingest_tomtom_flow.py`, `ingest_tomtom_incidents.py`: `TOMTOM_API_KEY` (TomTom Traffic API).
- `ingest_here.py`: `HERE_API_KEY` (HERE Traffic API v7).

Sao chép file mẫu rồi điền key thật:

```bash
cp .env.example .env
chmod 600 .env
```

```dotenv
TOMTOM_API_KEY=your-tomtom-key
HERE_API_KEY=your-here-key

DB_HOST=localhost
DB_USER=root
DB_PASSWORD=root
DB_NAME=traffic_db
```

`config.py` tự đọc file `.env` nằm cạnh nó, không cần cài thêm thư viện. Biến môi trường đã đặt sẵn (ví dụ khi chạy trong Docker) được ưu tiên hơn giá trị trong `.env`. Nếu thiếu key, script dừng ngay và báo rõ biến nào còn thiếu.

`.env` đã có trong `.gitignore` và `.dockerignore`: **không commit file này** và không đưa nó vào image Docker.

## Chạy dự án

Đảm bảo MySQL đang chạy, schema đã được tạo, thông tin kết nối và API key đã được cấu hình.

Thu thập tốc độ từ TomTom:

```bash
python ingest_tomtom_flow.py
```

Thu thập sự cố từ TomTom:

```bash
python ingest_tomtom_incidents.py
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

Chạy dashboard bằng Docker (truyền cấu hình qua `--env-file` vì `.env` không nằm trong image):

```bash
docker build -t traffic-dashboard .
docker run --env-file .env --network host traffic-dashboard
```

`--network host` cho phép container kết nối MySQL ở `localhost:3306` (Linux). Trên macOS/Windows, đặt `DB_HOST=host.docker.internal` và dùng `-p 8501:8501` thay cho `--network host`.

### Thứ tự dữ liệu gợi ý

1. Chạy `ingest_tomtom_incidents.py` để tạo bảng `traffic_incidents` (hoặc tạo bảng bằng schema bên trên) và thu thập sự cố.
2. Chạy `transform_data.py` để nạp các bảng `dim_time`, `dim_location` và `fact_traffic`.
3. Chạy `ingest_tomtom_flow.py` và/hoặc `ingest_here.py` để ghi dữ liệu vào `fact_flow`.
4. Chạy `dashboard.py` để xem dashboard.

Dashboard cần có dữ liệu trong `fact_flow` và các bảng Star Schema. Nếu chưa có dữ liệu, một số phần có thể hiển thị trống.

## Airflow

DAG `hanoi_traffic_master_pipeline` được định nghĩa trong `airflow/dags/tomtom_dag.py`, chạy 10 phút một lần (tối đa một lượt chạy cùng lúc):

```text
ingest_tomtom_flow        (song song)
ingest_here_flow          (song song)
ingest_tomtom_incidents ──► transform_incidents
```

- Mỗi task chạy script bằng Python trong `venv/` của dự án và có giới hạn 5 phút.
- Script báo lỗi (exit code 1) khi gặp lỗi DB, khi API sự cố lỗi, hoặc khi **tất cả** các điểm thu thập tốc độ đều lỗi (ví dụ key hết hạn). Lỗi lẻ tẻ ở một vài điểm chỉ được ghi cảnh báo. Task lỗi được Airflow chạy lại 1 lần sau 5 phút.
- API key trong thông báo lỗi được thay bằng `***` trước khi ghi vào log.

DAG dùng đường dẫn tuyệt đối của máy phát triển (`PROJECT_DIR` trong DAG). Trên máy khác, cần:

1. Cài đặt và khởi động Airflow, trỏ `dags_folder` tới `airflow/dags` của dự án.
2. Sửa `PROJECT_DIR` trong DAG thành đường dẫn dự án trên máy/worker chạy Airflow.
3. Tạo `venv/` và file `.env` trong thư mục dự án.
4. Bật DAG trong giao diện Airflow.

`docker-compose.yml` hiện chỉ khởi chạy MySQL, **không** khởi chạy Airflow.

## Cấu trúc dữ liệu

| Bảng | Mục đích |
|---|---|
| `fact_flow` | Lịch sử tốc độ, tốc độ thông thoáng và thời gian di chuyển theo tuyến đường. |
| `traffic_incidents` | Dữ liệu sự cố thô lấy từ TomTom. |
| `dim_time` | Chiều thời gian dùng để phân tích sự cố. |
| `dim_location` | Chiều tuyến đường/vị trí dùng để phân tích sự cố. |
| `fact_traffic` | Bảng sự kiện giao thông được tạo từ dữ liệu sự cố và các bảng chiều (có `lat`/`lon` điểm giữa sự cố). |
| `road_geometry` | Hình dạng mới nhất của đoạn đường mà API dùng để đo tốc độ, dùng để vẽ tuyến trên bản đồ. Tự tạo khi chạy script. |

## Khắc phục sự cố

- **Không kết nối được MySQL:** kiểm tra `docker compose ps`, cổng `3306`, thông tin đăng nhập và database `traffic_db`.
- **Unknown database/table:** chờ MySQL khởi động xong và tạo các bảng cần thiết theo phần [Cấu hình cơ sở dữ liệu](#cấu-hình-cơ-sở-dữ-liệu).
- **`Thiếu biến môi trường ...`:** chưa có file `.env` hoặc thiếu key trong đó; xem phần [Cấu hình API](#cấu-hình-api).
- **API trả lỗi hoặc không có dữ liệu:** kiểm tra API key, quyền sử dụng dịch vụ, giới hạn request, tham số tọa độ và kết nối Internet. Lỗi `401 Unauthorized` nghĩa là key sai hoặc đã bị thu hồi.
- **Dashboard báo lỗi bảng/cột:** xác nhận schema khớp với các truy vấn trong `dashboard.py`, và đã chạy các bước ingest/transform cần thiết.
- **Airflow không chạy task:** xác nhận DAG đã được nạp, `PROJECT_DIR` đúng trên worker, `venv/` và `.env` tồn tại trong thư mục dự án.

## Hạn chế hiện tại

- Docker Compose chưa có health check, khởi tạo schema tự động, dịch vụ dashboard hoặc Airflow.
- DAG dùng đường dẫn tuyệt đối phụ thuộc máy.
- Chưa có kiểm thử tự động.
- `transform_data.py` quét lại toàn bộ `traffic_incidents` mỗi lần chạy, sẽ chậm dần khi dữ liệu tăng.
- HERE trả về mọi đoạn đường trong bán kính 500 m; script chọn đoạn theo từ khóa trong `HERE_MATCH` (`roads.py`), nếu không khớp thì lấy đoạn gần nhất. Tọa độ điểm đo của Cầu Thanh Trì và Cầu Nhật Tân chưa nằm đúng trên cầu.
- Các sự cố thu thập trước ngày 29/11/2026 không có tên đường, do khi đó API TomTom chưa được yêu cầu trả về trường `from`/`to`.

## Giấy phép

Repository hiện chưa khai báo giấy phép. Hãy bổ sung LICENSE nếu muốn quy định rõ cách người khác được sử dụng, sửa đổi hoặc phân phối dự án.
