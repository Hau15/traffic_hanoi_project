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
- [Kiểm thử](#kiểm-thử)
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
- Dashboard 4 tab, số liệu tính bằng **phút**: thời gian đi hết đoạn đường mà API đo và số phút chậm thêm so với lúc đường vắng. **Tổng quan**: tuyến chậm nhất, số tuyến chậm thêm từ 3 phút, sự cố trên tuyến, so với cùng giờ hôm qua. **Lịch sử**: tự chọn ngày/tuần/tháng/năm hoặc một khoảng tùy ý, lọc ngày thường/cuối tuần, giờ nên tránh/nên đi (6h–22h) của từng tuyến, số sự cố trung bình cùng lúc trên tuyến (TomTom đổi mã sự cố liên tục nên không đếm số mã), bản đồ nhiệt phút chậm thêm trong đúng kỳ đã chọn (hàng = tuyến, cột = giờ / ngày / tuần / tháng / thứ trong tuần tùy độ dài kỳ, so sánh trên cùng một khung giờ như cao điểm chiều 16–19h, ô có dưới 2 giờ đo để xám), so sánh với kỳ trước trên các khung giờ trùng nhau. **Bản đồ** và **Sự cố**.
- Không có số lượng phương tiện: API TomTom/HERE đang dùng chỉ trả về tốc độ, thời gian di chuyển và mức kẹt xe; số lượt xe (ước tính) là sản phẩm riêng của TomTom (Traffic Volume / Historical Traffic Volumes).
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
| **Docker / Docker Compose** | Một lệnh `docker compose up` chạy MySQL, dashboard và Airflow; dữ liệu giữ trong volume. |
| **Apache Airflow** | Lên lịch và điều phối toàn bộ pipeline thu thập và biến đổi (chạy trong container `traffic_airflow`). |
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
├── app.py                         # Điểm vào dashboard: streamlit run app.py
├── analytics/                     # Tính toán thuần (pandas), không phụ thuộc Streamlit/MySQL
│   ├── periods.py                 #   kỳ ngày/tuần/tháng/năm/tùy chọn, kỳ trước, độ phủ
│   ├── metrics.py                 #   phút đi/chậm thêm, xếp hạng tuyến, so sánh công bằng
│   ├── heatmap.py, series.py      #   lưới bản đồ nhiệt, chuỗi cho biểu đồ đường
│   └── geo.py, incidents.py       #   độ dài đoạn đường, ghép sự cố với tuyến
├── dashboard/                     # Giao diện Streamlit
│   ├── data.py                    #   MỌI câu SQL của dashboard (có cache)
│   ├── charts.py                  #   dựng biểu đồ Plotly
│   ├── format.py, theme.py        #   định dạng số/giờ kiểu Việt Nam, màu sắc
│   └── tabs/                      #   overview, history, traffic_map, incidents: mỗi tab một file
├── tests/                         # pytest cho analytics/ và format (không cần MySQL)
├── requirements-dev.txt           # Thư viện để chạy test
├── db/init.sql                    # Tạo toàn bộ bảng khi MySQL khởi động lần đầu
├── docker-compose.yml             # MySQL + dashboard + Airflow
├── Dockerfile                     # Image chạy dashboard
├── Dockerfile.airflow             # Image Airflow + thư viện của các script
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
    Dashboard["app.py (dashboard/, analytics/)<br/>Streamlit + Pandas + Plotly"]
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
3. `transform_data.py` lấy các dòng sự cố thô **mới** (sau mốc lưu trong `etl_state`), nạp chiều thời gian và địa điểm, rồi ghi các bản ghi phân tích vào `fact_traffic`.
4. Dashboard (`app.py`) truy vấn MySQL qua `dashboard/data.py`, tính toán bằng `analytics/`, hiển thị chỉ số hiện tại, biểu đồ lịch sử và danh sách sự cố; giao diện tự làm mới khoảng mỗi 60 giây.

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

Tạo file `.env` (xem [Cấu hình API](#cấu-hình-api)), rồi chạy cả hệ thống bằng một lệnh:

```bash
cp .env.example .env && chmod 600 .env   # rồi điền key thật và AIRFLOW_ADMIN_PASSWORD
docker compose up -d --build
```

| Dịch vụ | Container | Địa chỉ |
|---|---|---|
| Dashboard | `traffic_dashboard` | http://localhost:8501 |
| Airflow | `traffic_airflow` | http://localhost:8080 (tài khoản `admin`, mật khẩu `AIRFLOW_ADMIN_PASSWORD` trong `.env`) |
| MySQL 8.0 | `traffic_mysql` | `localhost:3306` |

- Lần đầu (volume trống), MySQL tự tạo toàn bộ bảng từ `db/init.sql`.
- Dashboard và Airflow chờ MySQL sẵn sàng (health check) rồi mới khởi động. Lần đầu, vào giao diện Airflow để **bật (unpause)** DAG `hanoi_traffic_master_pipeline`.
- Các cổng chỉ mở trên `127.0.0.1`, máy khác trong mạng không truy cập được.
- Container chạy theo giờ Việt Nam (`TZ=Asia/Ho_Chi_Minh`) để thời gian ghi vào DB giống khi chạy script trên máy.
- Dừng: `docker compose stop` (giữ dữ liệu). Xem log: `docker compose logs -f airflow`.

> Cấu hình trong `docker-compose.yml` dùng tài khoản `root` của MySQL và Airflow `standalone` (SQLite, chạy tuần tự): phù hợp môi trường phát triển, không phù hợp production.

## Cấu hình cơ sở dữ liệu

Thông tin kết nối được đọc từ các biến `DB_HOST`, `DB_USER`, `DB_PASSWORD`, `DB_NAME` trong `.env` (mặc định `localhost`, `root`/`root`, `traffic_db`). Tất cả script dùng chung cấu hình này qua `config.py`.

Khi chạy bằng Compose, MySQL tự tạo toàn bộ bảng từ `db/init.sql` ở lần khởi động đầu tiên (volume trống). File này được sinh từ database đang chạy (`SHOW CREATE TABLE`). Các script cũng tự tạo/bổ sung `road_geometry`, `etl_state` và cột `lat`/`lon` nếu còn thiếu (`db_schema.py`, `transform_data.py`).

Với MySQL có sẵn ngoài Compose, tạo bảng bằng:

```bash
mysql -uroot -p traffic_db < db/init.sql
```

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
streamlit run app.py
```

Sau đó mở địa chỉ Streamlit hiển thị trong terminal (thường là `http://localhost:8501`). Dashboard tự tải lại sau khoảng 60 giây.

Cách đơn giản nhất là chạy cả hệ thống bằng `docker compose up -d` (xem [Cài đặt](#cài-đặt)); các lệnh trên dùng khi muốn chạy từng script trên máy (MySQL ở `localhost:3306`).

### Thứ tự dữ liệu gợi ý

1. Chạy `ingest_tomtom_incidents.py` để tạo bảng `traffic_incidents` (hoặc tạo bảng bằng schema bên trên) và thu thập sự cố.
2. Chạy `transform_data.py` để nạp các bảng `dim_time`, `dim_location` và `fact_traffic`.
3. Chạy `ingest_tomtom_flow.py` và/hoặc `ingest_here.py` để ghi dữ liệu vào `fact_flow`.
4. Chạy `streamlit run app.py` để xem dashboard.

Dashboard cần có dữ liệu trong `fact_flow` và các bảng Star Schema. Nếu chưa có dữ liệu, một số phần có thể hiển thị trống.

## Kiểm thử

Phần tính toán của dashboard (`analytics/`) và phần định dạng (`dashboard/format.py`) có unit test, chạy không cần MySQL:

```bash
pip install -r requirements-dev.txt
pytest
```

Hoặc chạy ngay trong container dashboard: `docker compose exec dashboard sh -c "pip install -q pytest && pytest"`.

Quy ước khi sửa dashboard:

- Câu SQL mới đặt trong `dashboard/data.py`; công thức, cách xếp hạng, cách gộp dữ liệu đặt trong `analytics/` (không import `streamlit`), kèm test trong `tests/`.
- File trong `dashboard/tabs/` chỉ ghép dữ liệu, tính toán và hiển thị.
- Khi sửa một lỗi tính toán, thêm một test tái hiện lỗi đó (xem các test có ghi "Lỗi cũ").

## Airflow

DAG `hanoi_traffic_master_pipeline` được định nghĩa trong `airflow/dags/tomtom_dag.py`, chạy 10 phút một lần (tối đa một lượt chạy cùng lúc):

```text
ingest_tomtom_flow        (song song)
ingest_here_flow          (song song)
ingest_tomtom_incidents ──► transform_incidents
```

- Khi chạy bằng Compose, task chạy script trong `/opt/project` (thư mục dự án gắn vào container, chỉ đọc) bằng Python của image Airflow. Khi chạy Airflow trên máy, task dùng Python trong `venv/` của dự án. Có thể ghi đè bằng biến `TRAFFIC_PROJECT_DIR` và `TRAFFIC_PYTHON`.
- Mỗi task có giới hạn 5 phút.
- Script báo lỗi (exit code 1) khi gặp lỗi DB, khi API sự cố lỗi, hoặc khi **tất cả** các điểm thu thập tốc độ đều lỗi (ví dụ key hết hạn). Lỗi lẻ tẻ ở một vài điểm chỉ được ghi cảnh báo. Task lỗi được Airflow chạy lại 1 lần sau 5 phút.
- API key trong thông báo lỗi được thay bằng `***` trước khi ghi vào log.
- `transform_data.py` chạy tăng dần: chỉ xử lý các dòng `traffic_incidents` có `id` lớn hơn mốc trong bảng `etl_state`; việc nạp dữ liệu và cập nhật mốc nằm trong cùng một transaction.

Chạy Airflow trên máy (không dùng Docker), chỉ nên chọn một trong hai cách để tránh thu thập trùng:

```bash
AIRFLOW_HOME=$PWD/airflow venv/bin/airflow standalone
```

REST API của Airflow trong Compose chấp nhận đăng nhập bằng tài khoản admin, ví dụ kích hoạt một lượt chạy:

```bash
curl -u admin:$AIRFLOW_ADMIN_PASSWORD -X POST -H 'Content-Type: application/json' -d '{}' \
  http://localhost:8080/api/v1/dags/hanoi_traffic_master_pipeline/dagRuns
```

## Cấu trúc dữ liệu

| Bảng | Mục đích |
|---|---|
| `fact_flow` | Lịch sử tốc độ, tốc độ thông thoáng và thời gian di chuyển theo tuyến đường. |
| `traffic_incidents` | Dữ liệu sự cố thô lấy từ TomTom. |
| `dim_time` | Chiều thời gian dùng để phân tích sự cố. |
| `dim_location` | Chiều tuyến đường/vị trí dùng để phân tích sự cố. |
| `fact_traffic` | Bảng sự kiện giao thông được tạo từ dữ liệu sự cố và các bảng chiều (có `lat`/`lon` điểm giữa sự cố). |
| `road_geometry` | Hình dạng mới nhất của đoạn đường mà API dùng để đo tốc độ, dùng để vẽ tuyến trên bản đồ. Tự tạo khi chạy script. |
| `etl_state` | Mốc `id` cuối cùng của `traffic_incidents` đã được `transform_data.py` nạp vào Star Schema. |

## Khắc phục sự cố

- **Không kết nối được MySQL:** kiểm tra `docker compose ps`, cổng `3306`, thông tin đăng nhập và database `traffic_db`.
- **Unknown database/table:** chờ MySQL khởi động xong; nếu volume đã có từ trước khi có `db/init.sql`, tạo bảng bằng `db/init.sql` (xem [Cấu hình cơ sở dữ liệu](#cấu-hình-cơ-sở-dữ-liệu)).
- **`Thiếu biến môi trường ...`:** chưa có file `.env` hoặc thiếu key trong đó; xem phần [Cấu hình API](#cấu-hình-api).
- **API trả lỗi hoặc không có dữ liệu:** kiểm tra API key, quyền sử dụng dịch vụ, giới hạn request, tham số tọa độ và kết nối Internet. Lỗi `401 Unauthorized` nghĩa là key sai hoặc đã bị thu hồi.
- **Dashboard báo lỗi bảng/cột:** xác nhận schema khớp với các truy vấn trong `dashboard/data.py`, và đã chạy các bước ingest/transform cần thiết.
- **Airflow không chạy task:** xác nhận DAG đã được bật (unpause) và không có lỗi nạp DAG (`docker compose exec airflow airflow dags list-import-errors`); xem log task trong giao diện Airflow.
- **Giờ trên dashboard lệch 7 tiếng:** container phải có `TZ=Asia/Ho_Chi_Minh` (đã đặt trong `docker-compose.yml`).

## Hạn chế hiện tại

- Airflow chạy chế độ `standalone` (SQLite, chạy tuần tự từng task): đủ cho môi trường phát triển, không phù hợp production.
- Chưa có kiểm thử tự động.
- HERE trả về mọi đoạn đường trong bán kính 500 m; script lấy tất cả các đoạn khớp từ khóa trong `HERE_MATCH` (`roads.py`) và tính tốc độ trung bình theo chiều dài, nếu không đoạn nào khớp thì lấy đoạn gần nhất (Cầu Thanh Trì, Cầu Nhật Tân hiện thuộc trường hợp này). Thêm tuyến HERE mới cần kiểm tra trên bản đồ xem đoạn được chọn có đúng không.
- Các sự cố thu thập trước ngày 29/11/2026 không có tên đường và `incident_id` (rỗng), do khi đó API TomTom chưa được yêu cầu trả về các trường này.

## Giấy phép

Repository hiện chưa khai báo giấy phép. Hãy bổ sung LICENSE nếu muốn quy định rõ cách người khác được sử dụng, sửa đổi hoặc phân phối dự án.
