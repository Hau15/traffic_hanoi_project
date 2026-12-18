# Hanoi Traffic Project

Dự án thu thập, lưu trữ, xử lý và trực quan hóa dữ liệu giao thông tại Hà Nội. Dữ liệu được lấy từ các API TomTom và HERE, lưu trong MySQL, xử lý theo mô hình Star Schema và tổng hợp theo giờ cho người phân tích và hiển thị bằng dashboard Streamlit. Apache Airflow chạy toàn bộ pipeline mỗi 10 phút và tạo báo cáo ngày/tuần mỗi đêm. Cả hệ thống (MySQL, Airflow, dashboard) chạy bằng một lệnh `docker compose up`.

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
- [Chạy 24/7 trên máy chủ](#chạy-247-trên-máy-chủ)
- [Dữ liệu cho người phân tích](#dữ-liệu-cho-người-phân-tích)
- [Cấu trúc dữ liệu](#cấu-trúc-dữ-liệu)
- [Khắc phục sự cố](#khắc-phục-sự-cố)
- [Hạn chế hiện tại](#hạn-chế-hiện-tại)
- [Giấy phép](#giấy-phép)

## Chức năng

- Thu thập dữ liệu tốc độ và thời gian di chuyển tại các điểm nóng giao thông ở Hà Nội từ TomTom.
- Thu thập luồng giao thông tại một số điểm từ HERE Traffic API.
- Thu thập sự cố giao thông trong vùng bounding box Hà Nội từ TomTom.
- Thu thập tình trạng giao thông của **mọi con đường nội thành** từ TomTom Vector Flow Tiles (49 tile, định dạng protobuf), gom theo lưới ô lục giác H3.
- Chuyển dữ liệu sự cố vào các bảng chiều và bảng sự kiện theo mô hình Star Schema (nạp tăng dần, chạy lại không trùng dữ liệu).
- Tổng hợp theo giờ (data mart) và view dễ đọc cho người phân tích; báo cáo ngày và tuần dạng Markdown tự tạo mỗi đêm.
- Kiểm tra chất lượng dữ liệu sau mỗi lần chạy: báo lỗi khi một tuyến hoặc một nguồn quá 30 phút không có dữ liệu mới.
- Dashboard 5 tab, số liệu tính bằng **phút**: thời gian đi hết đoạn đường mà API đo và số phút chậm thêm so với lúc đường vắng. Hai tab tình hình hiện tại (**Tổng quan**, **Bản đồ**) tự làm mới mỗi 60 giây; ba tab phân tích (**Lịch sử**, **Báo cáo**, **Dữ liệu**) không bị làm mới giữa chừng. Chỉ tab đang mở mới chạy, tab đang mở nằm trên URL (`?tab=...`), và có cảnh báo khi dữ liệu ngừng cập nhật quá 30 phút. **Tổng quan**: tuyến chậm nhất, số tuyến chậm thêm từ 3 phút, sự cố trên tuyến, tình hình toàn nội thành, so với cùng giờ hôm qua. **Bản đồ**: lưới toàn nội thành và 17 tuyến tô màu theo tốc độ, chấm sự cố; bên dưới là danh sách sự cố toàn Hà Nội, lọc theo mức độ và tên đường (lọc luôn các chấm trên bản đồ). **Lịch sử**: xem theo **ngày** (chọn trên lịch, mặc định hôm nay, so với cùng thứ tuần trước) hoặc theo **tuần** (chọn trong danh sách, so với tuần trước): độ phủ, giờ tệ nhất, tuyến tệ nhất, giờ nên tránh/nên đi (6h–22h) của từng tuyến, số sự cố trung bình cùng lúc trên tuyến (TomTom đổi mã sự cố liên tục nên không đếm số mã); bản đồ nhiệt phút chậm thêm (hàng = tuyến) là dòng thời gian kéo ngang được: kiểu ngày mỗi cột một giờ, kiểu tuần mỗi cột một ngày (Thứ 2 → Chủ nhật); mở ra thấy đúng ngày / tuần đang chọn, kéo trục ngang để xem các ngày / tuần trước (tối đa 30 ngày / 8 tuần). **Báo cáo** và **Dữ liệu**: xem bên dưới.
- Không có số lượng phương tiện: API TomTom/HERE đang dùng chỉ trả về tốc độ, thời gian di chuyển và mức kẹt xe; số lượt xe (ước tính) là sản phẩm riêng của TomTom (Traffic Volume / Historical Traffic Volumes).
- Hai DAG Airflow: `hanoi_traffic_master_pipeline` chạy mỗi 10 phút (tốc độ TomTom, tốc độ HERE, lưới nội thành, sự cố → Star Schema, bảng tổng hợp theo giờ, kiểm tra chất lượng); `hanoi_traffic_reports` chạy 0h20 mỗi đêm (báo cáo ngày và tuần).

## Công nghệ sử dụng

| Công nghệ | Vai trò trong dự án |
|---|---|
| **Python** | Ngôn ngữ viết các script thu thập, biến đổi dữ liệu và dashboard. |
| **TomTom Traffic APIs** | Cung cấp dữ liệu tốc độ/luồng giao thông và sự cố giao thông. |
| **HERE Traffic API v7** | Cung cấp dữ liệu luồng giao thông tại các điểm được cấu hình. |
| **TomTom Vector Flow Tiles** | Tình trạng mọi con đường nội thành dạng Mapbox Vector Tile (protobuf), giải mã bằng `pipeline/sources/mvt.py` tự viết. |
| **Requests** | Gửi HTTP request đến các API giao thông. |
| **h3** | Lưới ô lục giác H3 (độ phân giải 9) để gom dữ liệu tile và vẽ bản đồ toàn nội thành. |
| **MySQL 8.0** | Lưu trữ dữ liệu lưu lượng, sự cố và các bảng phục vụ phân tích. |
| **mysql-connector-python** | Kết nối Python với MySQL để đọc và ghi dữ liệu. |
| **Docker / Docker Compose** | Một lệnh `docker compose up` chạy MySQL, dashboard và Airflow; dữ liệu giữ trong volume. |
| **Apache Airflow** | Lên lịch và điều phối toàn bộ pipeline thu thập và biến đổi (chạy trong container `traffic_airflow`). |
| **Pandas / NumPy** | Đọc kết quả truy vấn MySQL thành DataFrame, tính số phút chậm thêm, xếp hạng, báo cáo. |
| **Streamlit** | Xây dựng giao diện dashboard tương tác. |
| **Plotly Express / pydeck** | Vẽ biểu đồ và bản đồ trạng thái giao thông (pydeck được cài kèm Streamlit). |
| **SQL / Star Schema** | Tổ chức dữ liệu sự cố với bảng fact và các bảng dimension thời gian, địa điểm. |
| **pytest / ruff / GitHub Actions** | Unit test, kiểm tra code, tự chạy cả hai mỗi lần push. |

## Kiến trúc và cấu trúc dự án

```text
.
├── airflow/dags/
│   ├── tomtom_dag.py              # DAG hanoi_traffic_master_pipeline: toàn bộ pipeline, mỗi 10 phút
│   └── reports_dag.py             # DAG hanoi_traffic_reports: báo cáo ngày + tuần, 0h20 mỗi đêm
├── config.py                      # Đọc .env, cấu hình DB dùng chung, che key trong log
├── roads.py                       # Danh sách tuyến đường + tọa độ (nguồn DUY NHẤT, dùng chung)
├── pipeline/                      # Thu thập + biến đổi dữ liệu: python -m pipeline <job>
│   ├── __main__.py                #   danh sách job (tomtom-flow, here-flow, tomtom-tiles, incidents, transform, marts, report, quality, rename-road)
│   ├── sources/                   #   mỗi API một adapter: tomtom.py, here.py, tomtom_tiles.py (base.py: gọi HTTP chung)
│   │   └── mvt.py                 #     giải mã Mapbox Vector Tile (protobuf) tự viết
│   ├── models.py                  #   FlowReading, Incident: dữ liệu đã chuẩn hóa
│   ├── ingest.py                  #   một vòng lặp thu thập dùng chung, quy tắc xử lý lỗi
│   ├── repository.py, db.py       #   mọi câu SQL của pipeline; kết nối, tạo/bổ sung schema
│   ├── transform.py               #   nạp sự cố mới vào Star Schema (tăng dần)
│   ├── marts.py                   #   bảng tổng hợp theo giờ mart_* và view v_* (mô tả cột: DATASETS)
│   ├── report.py                  #   báo cáo ngày + tuần (Markdown) vào bảng reports
│   ├── quality.py                 #   báo lỗi khi có tuyến lâu không có dữ liệu
│   ├── rename.py                  #   đổi tên tuyến mà giữ nguyên lịch sử
│   └── log.py                     #   logging, che API key trong mọi dòng log
├── app.py                         # Điểm vào dashboard: streamlit run app.py
├── .streamlit/config.toml         # Cấu hình Streamlit (ẩn nút Deploy)
├── analytics/                     # Tính toán thuần (pandas), không phụ thuộc Streamlit/MySQL
│   ├── periods.py                 #   ngày / tuần đang xem, kỳ so sánh, độ phủ
│   ├── metrics.py                 #   phút đi/chậm thêm, ngưỡng trạng thái, xếp hạng tuyến, so sánh công bằng
│   ├── grid.py                    #   lưới H3 toàn nội thành: tổng hợp theo trọng số chiều dài, màu ô
│   ├── export.py                  #   bộ dữ liệu tải về ở tab Dữ liệu (CSV)
│   ├── report.py                  #   số liệu của báo cáo ngày / tuần (đọc từ bảng mart)
│   ├── heatmap.py                 #   lưới bản đồ nhiệt dòng thời gian (tuyến × từng giờ hoặc từng ngày)
│   └── geo.py, incidents.py       #   độ dài đoạn đường, ghép sự cố với tuyến
├── dashboard/                     # Giao diện Streamlit
│   ├── data.py                    #   MỌI câu SQL của dashboard (có cache)
│   ├── charts.py                  #   dựng biểu đồ Plotly
│   ├── format.py, theme.py        #   định dạng số/giờ kiểu Việt Nam, màu sắc
│   └── tabs/                      #   overview, traffic_map (+ incidents: danh sách sự cố dưới bản đồ), history, reports, datasets
├── tests/                         # pytest (không cần MySQL hay API key)
├── .github/workflows/ci.yml       # GitHub Actions: ruff + pytest mỗi lần push
├── db/init.sql                    # Tạo toàn bộ bảng khi MySQL khởi động lần đầu
├── deploy/                        # Script chạy 24/7 trên máy chủ: cài đặt, chuyển DB, sao lưu
├── docs/deploy-oracle.md          # Hướng dẫn chạy trên Oracle Cloud (Always Free)
├── docker-compose.yml             # MySQL + dashboard + Airflow
├── Dockerfile, Dockerfile.airflow # Image dashboard; image Airflow + thư viện của pipeline
├── requirements.txt               # Thư viện (ghim phiên bản)
├── requirements-dev.txt           # + pytest, ruff
├── ruff.toml, pytest.ini          # Cấu hình kiểm tra code và test
└── .env.example                   # Mẫu file .env (sao chép thành .env)
```

## Luồng hoạt động

Sơ đồ dưới đây thể hiện luồng dữ liệu ở mức tổng quan. Mỗi 10 phút, Airflow chạy song song ba tác vụ thu thập tốc độ (TomTom, HERE, lưới nội thành) và luồng sự cố; trong luồng sự cố, bước transform chỉ chạy sau khi lấy sự cố thành công. Sau đó bước `marts` làm mới bảng tổng hợp theo giờ (chạy cả khi một nguồn lỗi), cuối cùng là bước kiểm tra chất lượng dữ liệu. Mỗi đêm lúc 0h20, DAG thứ hai tạo báo cáo ngày và tuần từ bảng tổng hợp.

```mermaid
flowchart LR
    subgraph Sources["Nguồn dữ liệu giao thông"]
        TTFlow["TomTom Flow API"]
        TTTiles["TomTom Vector Flow Tiles"]
        TTIncident["TomTom Incident API"]
        HERE["HERE Traffic API"]
    end

    subgraph Orchestration["Lập lịch"]
        AF["Apache Airflow<br/>DAG: mỗi 10 phút"]
        AFR["Apache Airflow<br/>DAG báo cáo: 0h20"]
    end

    subgraph Ingestion["Thu thập dữ liệu"]
        FlowScript["pipeline tomtom-flow"]
        IncidentScript["pipeline incidents"]
        HereScript["pipeline here-flow"]
        TileScript["pipeline tomtom-tiles"]
    end

    subgraph Storage["Lưu trữ MySQL 8.0"]
        FlowTable[("fact_flow")]
        CellTable[("fact_cell_flow<br/>(ô H3)")]
        RawIncident[("traffic_incidents")]
        Dimensions[("dim_time<br/>dim_location")]
        TrafficFact[("fact_traffic")]
        Marts[("mart_* / view v_*<br/>(theo giờ)")]
        Reports[("reports")]
    end

    Transform["pipeline transform"]
    MartJob["pipeline marts"]
    ReportJob["pipeline report"]
    Quality["pipeline quality"]
    Dashboard["app.py (dashboard/, analytics/)<br/>Streamlit + Pandas + Plotly"]
    User["Người dùng"]

    TTFlow --> FlowScript
    TTIncident --> IncidentScript
    HERE --> HereScript
    AF -. "lập lịch song song" .-> FlowScript
    AF -. "lập lịch song song" .-> HereScript
    AF -. "lập lịch song song" .-> IncidentScript
    AF -. "lập lịch song song" .-> TileScript
    FlowScript --> FlowTable
    HereScript --> FlowTable
    TTTiles --> TileScript
    TileScript --> CellTable
    IncidentScript --> RawIncident
    RawIncident --> Transform
    IncidentScript -. "xong thì chạy" .-> Transform
    Transform --> Dimensions
    Transform --> TrafficFact
    FlowTable --> MartJob
    CellTable --> MartJob
    RawIncident --> MartJob
    MartJob --> Marts
    AF -. "sau cùng" .-> Quality
    AFR -.-> ReportJob
    Marts --> ReportJob
    ReportJob --> Reports
    FlowTable --> Dashboard
    CellTable --> Dashboard
    Dimensions --> Dashboard
    TrafficFact --> Dashboard
    Marts --> Dashboard
    Reports --> Dashboard
    Dashboard --> User
```

**Tóm tắt các bước xử lý:**

1. Các job trong `pipeline/` gọi API TomTom/HERE qua các adapter trong `pipeline/sources/` và lấy dữ liệu giao thông theo tọa độ hoặc vùng đã cấu hình.
2. Dữ liệu tốc độ theo tuyến được ghi vào `fact_flow` (hình dạng đoạn đo vào `road_geometry`); lưới nội thành vào `fact_cell_flow`; dữ liệu sự cố ban đầu được ghi vào `traffic_incidents`.
3. `pipeline/transform.py` lấy các dòng sự cố thô **mới** (sau mốc lưu trong `etl_state`), nạp chiều thời gian và địa điểm, rồi ghi các bản ghi phân tích vào `fact_traffic`.
4. `pipeline/marts.py` tính lại 2 giờ gần nhất của các bảng `mart_*` (xóa rồi ghi lại trong một transaction) và tạo các view `v_*`.
5. `pipeline/quality.py` báo lỗi (task đỏ trong Airflow) nếu có tuyến, nguồn sự cố hoặc lưới nội thành quá 30 phút không có dữ liệu mới.
6. Mỗi đêm, `pipeline/report.py` tạo báo cáo ngày và tuần từ bảng mart, lưu vào `reports`.
7. Dashboard (`app.py`) truy vấn MySQL qua `dashboard/data.py`, tính toán bằng `analytics/`, hiển thị chỉ số hiện tại, bản đồ, sự cố, lịch sử theo ngày / tuần, báo cáo và dữ liệu tải về; giao diện tự làm mới khoảng mỗi 60 giây.

## Yêu cầu

- Python 3.12 (giống image Docker; thư viện đã ghim phiên bản trong `requirements.txt`).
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

Khi chạy bằng Compose, MySQL tự tạo toàn bộ bảng từ `db/init.sql` ở lần khởi động đầu tiên (volume trống). File này được sinh từ database đang chạy (`SHOW CREATE TABLE`). Pipeline cũng tự tạo/bổ sung `traffic_incidents`, `road_geometry`, `etl_state`, `fact_cell_flow` và cột `lat`/`lon` nếu còn thiếu (`pipeline/db.py`).

Với MySQL có sẵn ngoài Compose, tạo bảng bằng:

```bash
mysql -uroot -p traffic_db < db/init.sql
```

## Cấu hình API

Các script cần API key tương ứng:

- `tomtom-flow`, `tomtom-tiles`, `incidents`: `TOMTOM_API_KEY` (TomTom Traffic API).
- `here-flow`: `HERE_API_KEY` (HERE Traffic API v7).
- `transform`, `quality`, `rename-road` không cần key.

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

Mỗi bước của pipeline là một job, chạy từ thư mục dự án:

```bash
python -m pipeline tomtom-flow   # tốc độ 12 tuyến từ TomTom
python -m pipeline here-flow     # tốc độ 5 tuyến từ HERE
python -m pipeline tomtom-tiles  # mọi con đường nội thành (TomTom Vector Flow Tiles) theo ô H3
python -m pipeline incidents     # sự cố toàn Hà Nội từ TomTom
python -m pipeline transform     # nạp sự cố mới vào Star Schema
python -m pipeline marts         # bảng tổng hợp theo giờ cho người phân tích (mart_*, view v_*)
python -m pipeline report        # báo cáo ngày + tuần còn thiếu, làm mới hôm qua và tuần vừa qua (report 2026-12-01: ngày đó và tuần chứa nó; report all: tạo lại tất cả)
python -m pipeline quality       # kiểm tra tuyến nào lâu không có dữ liệu
```

Đổi tên một tuyến mà không tách lịch sử: sửa tên trong `roads.py`, rồi chạy

```bash
python -m pipeline rename-road "Tên cũ" "Tên mới"
```

Chạy dashboard:

```bash
streamlit run app.py
```

Sau đó mở địa chỉ Streamlit hiển thị trong terminal (thường là `http://localhost:8501`). Dashboard tự tải lại sau khoảng 60 giây.

Cách đơn giản nhất là chạy cả hệ thống bằng `docker compose up -d` (xem [Cài đặt](#cài-đặt)); các lệnh trên dùng khi muốn chạy từng bước trên máy (MySQL ở `localhost:3306`).

### Thứ tự dữ liệu gợi ý

1. `python -m pipeline incidents` để thu thập sự cố (tự tạo bảng `traffic_incidents` nếu chưa có).
2. `python -m pipeline transform` để nạp các bảng `dim_time`, `dim_location` và `fact_traffic`.
3. `python -m pipeline tomtom-flow` và/hoặc `here-flow` để ghi dữ liệu vào `fact_flow`.
4. `python -m pipeline tomtom-tiles` để ghi lưới nội thành vào `fact_cell_flow`.
5. `python -m pipeline marts` để làm mới bảng tổng hợp theo giờ, và `python -m pipeline report` để tạo báo cáo.
6. Chạy `streamlit run app.py` để xem dashboard.

Dashboard cần có dữ liệu trong `fact_flow`, `fact_cell_flow` và các bảng Star Schema; tab **Dữ liệu** và **Báo cáo** cần thêm bảng mart và `reports`. Nếu chưa có dữ liệu, một số phần có thể hiển thị trống.

## Kiểm thử

66 unit test (`tests/`) cho phần tính toán của dashboard (`analytics/`, `dashboard/format.py`), pipeline (đọc phản hồi API mẫu, vòng lặp thu thập với nguồn giả, kiểm tra chất lượng, che key trong log), giải mã vector tile và gom ô H3 (`test_tiles.py`), bảng mart và dữ liệu tải về (`test_marts_export.py`), báo cáo ngày/tuần (`test_report.py`). Không cần MySQL hay API key:

```bash
pip install -r requirements-dev.txt
ruff check .   # kiểm tra code
pytest
```

GitHub Actions (`.github/workflows/ci.yml`) chạy hai lệnh trên mỗi lần push.

Quy ước khi sửa code:

- Thêm nguồn dữ liệu tốc độ mới: viết một lớp trong `pipeline/sources/` có `name`, `roads` và `fetch(road_name) -> FlowReading` (xem `base.py`), rồi thêm một job trong `pipeline/__main__.py` và một task trong DAG. Vòng lặp, xử lý lỗi và ghi DB dùng lại `pipeline/ingest.py`.

- Câu SQL mới đặt trong `dashboard/data.py`; công thức, cách xếp hạng, cách gộp dữ liệu đặt trong `analytics/` (không import `streamlit`), kèm test trong `tests/`.
- File trong `dashboard/tabs/` chỉ ghép dữ liệu, tính toán và hiển thị.
- Khi sửa một lỗi tính toán, thêm một test tái hiện lỗi đó (xem các test có ghi "Lỗi cũ").

## Airflow

DAG `hanoi_traffic_master_pipeline` được định nghĩa trong `airflow/dags/tomtom_dag.py`, chạy 10 phút một lần (tối đa một lượt chạy cùng lúc):

```text
ingest_tomtom_flow        ─────────────────────────┐
ingest_here_flow          ─────────────────────────┤
ingest_tomtom_tiles       ─────────────────────────┼──► build_marts ──► check_data_quality
ingest_tomtom_incidents ──► transform_incidents ───┘
```

DAG thứ hai, `hanoi_traffic_reports` (`airflow/dags/reports_dag.py`), chạy 0h20 mỗi đêm: `pipeline marts` rồi `pipeline report`.

- Mỗi task chạy `python -m pipeline <job>`. Khi chạy bằng Compose, task chạy code trong `/opt/project` (thư mục dự án gắn vào container, chỉ đọc) bằng Python của image Airflow. Khi chạy Airflow trên máy, task dùng Python trong `venv/` của dự án. Có thể ghi đè bằng biến `TRAFFIC_PROJECT_DIR` và `TRAFFIC_PYTHON`.
- Mỗi task có giới hạn 5 phút.
- Job báo lỗi (exit code 1) khi gặp lỗi DB, khi API sự cố lỗi, hoặc khi **không tuyến nào** lấy được tốc độ (ví dụ key hết hạn). Lỗi lẻ tẻ ở một vài tuyến chỉ được ghi cảnh báo. Task lỗi được Airflow chạy lại 1 lần sau 5 phút.
- `check_data_quality` chạy cả khi task trước lỗi, và báo đỏ khi có tuyến (trong `roads.py`), sự cố hoặc lưới toàn thành phố **quá 30 phút** không có dữ liệu mới hoặc chưa từng có dữ liệu. Một lần lỗi lẻ do mạng không làm task này đỏ.
- API key trong thông báo lỗi được thay bằng `***` trước khi ghi vào log.
- `transform` chạy tăng dần: chỉ xử lý các dòng `traffic_incidents` có `id` lớn hơn mốc trong bảng `etl_state`; việc nạp dữ liệu và cập nhật mốc nằm trong cùng một transaction.

Chạy Airflow trên máy (không dùng Docker), chỉ nên chọn một trong hai cách để tránh thu thập trùng:

```bash
AIRFLOW_HOME=$PWD/airflow venv/bin/airflow standalone
```

REST API của Airflow trong Compose chấp nhận đăng nhập bằng tài khoản admin, ví dụ kích hoạt một lượt chạy:

```bash
curl -u admin:$AIRFLOW_ADMIN_PASSWORD -X POST -H 'Content-Type: application/json' -d '{}' \
  http://localhost:8080/api/v1/dags/hanoi_traffic_master_pipeline/dagRuns
```

## Chạy 24/7 trên máy chủ

Chạy trên laptop thì máy tắt là mất dữ liệu (tab **Dữ liệu** cho thấy độ phủ từng ngày). Hướng dẫn chạy cả hệ thống trên máy ảo miễn phí của Oracle Cloud: [docs/deploy-oracle.md](docs/deploy-oracle.md). Các script đi kèm nằm trong `deploy/`:

- `server-setup.sh`: cài Docker, đặt múi giờ, tạo `.env` với mật khẩu ngẫu nhiên.
- `migrate.sh`: chuyển database từ laptop lên máy chủ, dừng thu thập trên laptop rồi bật trên máy chủ.
- `backup-db.sh`: sao lưu hằng ngày, giữ 14 bản gần nhất.

## Dữ liệu cho người phân tích

Tab **Báo cáo** của dashboard: báo cáo **theo ngày** và **theo tuần** (chọn kỳ, đọc, tải về `.md`). Mỗi đêm lúc 0h20, DAG `hanoi_traffic_reports` tạo báo cáo cho hôm qua và tuần vừa qua, đồng thời tạo bù mọi ngày / tuần còn thiếu (máy tắt nhiều ngày cũng không sót). Báo cáo lưu ở bảng `reports`. Nội dung:

- **Độ tin cậy**: báo cáo ngày ghi % số lần đo trong ngày (dưới 75% thì "chỉ để tham khảo"); báo cáo tuần ghi số ngày đủ dữ liệu (dưới 4/7 thì "chỉ để tham khảo").
- **Tóm tắt**: số phút chậm thêm giờ cao điểm so với kỳ trước (báo cáo ngày so với **cùng thứ tuần trước**, báo cáo tuần so với tuần trước; chỉ so trên khung giờ cả hai kỳ đều có dữ liệu), khung giờ tệ nhất, tuyến tệ nhất, điểm nóng, số sự cố đang diễn ra cùng lúc.
- Báo cáo ngày có thêm **diễn biến từng giờ** (phút chậm thêm và số sự cố).
- **Độ phủ dữ liệu**, **xếp hạng 17 tuyến** (giờ nên tránh / nên đi), **10 điểm nóng toàn nội thành** (kèm tuyến gần nhất và liên kết bản đồ).

Tab **Dữ liệu** của dashboard:

- **Độ phủ dữ liệu**: mỗi nguồn thu được bao nhiêu phần trăm số lần đo trong từng ngày (ô trắng = máy tắt, không có dữ liệu). Chỉ nên so sánh giữa các ngày có độ phủ cao.
- **4 bộ dữ liệu theo giờ**: tốc độ 17 tuyến, lưới toàn nội thành (ô H3, kèm mã H3 dạng chuỗi và tọa độ tâm ô để mở bằng kepler.gl/QGIS), sự cố toàn Hà Nội, độ phủ theo ngày. Chọn khoảng ngày, lọc giờ có độ phủ thấp, xem trước và **tải CSV** (UTF-8 có BOM, mở thẳng bằng Excel).
- **Mô tả các cột** của từng bộ dữ liệu.

Truy vấn trực tiếp bằng SQL: dùng các view `v_*` (xem bảng dưới).

## Cấu trúc dữ liệu

| Bảng | Mục đích |
|---|---|
| `fact_flow` | Lịch sử tốc độ, tốc độ thông thoáng và thời gian di chuyển theo tuyến đường. |
| `fact_cell_flow` | Giao thông toàn nội thành theo ô lục giác H3 (cạnh ~200 m), mỗi 10 phút: chiều dài đường có dữ liệu, đang đóng, đang kẹt (mét) và tỉ lệ tốc độ hiện tại / lúc đường vắng. Nguồn: TomTom Vector Flow Tiles, 49 tile mỗi lần (hạn mức tile riêng 50.000/ngày). |
| `traffic_incidents` | Dữ liệu sự cố thô lấy từ TomTom. |
| `dim_time` | Chiều thời gian dùng để phân tích sự cố. |
| `dim_location` | Chiều tuyến đường/vị trí dùng để phân tích sự cố. |
| `fact_traffic` | Bảng sự kiện giao thông được tạo từ dữ liệu sự cố và các bảng chiều (có `lat`/`lon` điểm giữa sự cố). |
| `road_geometry` | Hình dạng mới nhất của đoạn đường mà API dùng để đo tốc độ, dùng để vẽ tuyến trên bản đồ. Tự tạo khi chạy pipeline. |
| `mart_road_hourly`, `mart_cell_hourly`, `mart_incident_hourly`, `mart_coverage_hourly` | Bảng tổng hợp theo giờ (`pipeline marts`), chỉ lưu đại lượng cộng được (tổng, số lần đo) để gộp tiếp theo ngày/tuần vẫn đúng. Tính lại 2 giờ gần nhất sau mỗi lần thu thập. |
| `v_road_hourly`, `v_cell_hourly`, `v_incident_hourly`, `v_coverage_daily` | View dễ đọc cho người phân tích (trung bình, tỉ lệ, độ phủ `completeness`). Mô tả từng cột: `DATASETS` trong `pipeline/marts.py`, hoặc tab **Dữ liệu** của dashboard. |
| `reports` | Báo cáo ngày và tuần dạng Markdown (`pipeline report`), khóa `(kind, period_start)`. |
| `etl_state` | Mốc `id` cuối cùng của `traffic_incidents` đã được `pipeline transform` nạp vào Star Schema. |

### Mô hình hình sao của dữ liệu sự cố

Chỉ có hai khóa ngoại thật trong database: `fact_traffic.time_id → dim_time` và `fact_traffic.location_id → dim_location`. Các bảng còn lại liên hệ qua giá trị (ví dụ `road_name`) và chống trùng bằng khóa chính / `UNIQUE` kết hợp `INSERT IGNORE`.

```mermaid
erDiagram
    dim_time ||--o{ fact_traffic : "time_id"
    dim_location ||--o{ fact_traffic : "location_id"
    dim_time {
        int time_id PK
        datetime record_time UK
        date record_date
        int record_hour
        int day_of_week
    }
    dim_location {
        int location_id PK
        varchar from_road UK
        varchar to_road UK
    }
    fact_traffic {
        int fact_id PK
        varchar incident_id
        int time_id FK
        int location_id FK
        int magnitude_of_delay
        int length
        int delay
        double lat
        double lon
    }
```

Độ chi tiết (grain) của các bảng chính:

| Bảng | 1 dòng là | Ghi bởi job |
|---|---|---|
| `traffic_incidents`, `fact_traffic` | 1 sự cố trong 1 lần thu thập | `incidents`, `transform` |
| `fact_flow` | 1 tuyến trong 1 lần đo | `tomtom-flow`, `here-flow` |
| `fact_cell_flow` | 1 ô H3 trong 1 lần đo | `tomtom-tiles` |
| `mart_road_hourly` | 1 tuyến trong 1 giờ | `marts` |
| `mart_cell_hourly` | 1 ô H3 trong 1 giờ | `marts` |
| `mart_incident_hourly` | 1 giờ | `marts` |
| `mart_coverage_hourly` | 1 nguồn trong 1 giờ | `marts` |
| `reports` | 1 báo cáo ngày hoặc tuần | `report` |

## Khắc phục sự cố

- **Không kết nối được MySQL:** kiểm tra `docker compose ps`, cổng `3306`, thông tin đăng nhập và database `traffic_db`.
- **Unknown database/table:** chờ MySQL khởi động xong; nếu volume đã có từ trước khi có `db/init.sql`, tạo bảng bằng `db/init.sql` (xem [Cấu hình cơ sở dữ liệu](#cấu-hình-cơ-sở-dữ-liệu)).
- **`Thiếu biến môi trường ...`:** chưa có file `.env` hoặc thiếu key trong đó; xem phần [Cấu hình API](#cấu-hình-api).
- **API trả lỗi hoặc không có dữ liệu:** kiểm tra API key, quyền sử dụng dịch vụ, giới hạn request, tham số tọa độ và kết nối Internet. Lỗi `401 Unauthorized` nghĩa là key sai hoặc đã bị thu hồi.
- **Dashboard báo lỗi bảng/cột:** xác nhận schema khớp với các truy vấn trong `dashboard/data.py`, và đã chạy các bước ingest/transform cần thiết.
- **Task `check_data_quality` đỏ:** mở log của task để xem tuyến nào thiếu dữ liệu. Nếu một tuyến *chưa từng* có dữ liệu, thường là do tọa độ hoặc từ khóa HERE trong `roads.py` sai; nếu nhiều tuyến cùng thiếu, xem log các task thu thập (key, mạng).
- **Muốn chạy tay một job trong container** (ví dụ khi demo): `docker compose exec airflow bash -c "cd /opt/project && python -m pipeline transform"`. Nên tạm dừng (pause) DAG trước để không chạy trùng với lịch.
- **Airflow không chạy task:** xác nhận DAG đã được bật (unpause) và không có lỗi nạp DAG (`docker compose exec airflow airflow dags list-import-errors`); xem log task trong giao diện Airflow.
- **Giờ trên dashboard lệch 7 tiếng:** container phải có `TZ=Asia/Ho_Chi_Minh` (đã đặt trong `docker-compose.yml`).

## Hạn chế hiện tại

- Airflow chạy chế độ `standalone` (SQLite, chạy tuần tự từng task): đủ cho môi trường phát triển, không phù hợp production.
- Bước `transform` nối với `dim_location` bằng phép `=` trên `from_road`, `to_road`: nếu API trả tên đường là `NULL`, sự cố đó bị bỏ qua mà không báo lỗi trong khi mốc nạp vẫn tăng (hiện tên trống được lưu là chuỗi rỗng nên chưa mất dòng).
- Ứng dụng kết nối MySQL bằng tài khoản `root` (mật khẩu mặc định `root` nếu không khai báo): cần tài khoản quyền hạn chế khi chạy trên máy chủ.
- Thời gian lưu dạng `DATETIME` không kèm múi giờ, phụ thuộc biến `TZ` của máy chạy: chạy ngoài Docker trên máy đặt giờ UTC sẽ lệch 7 giờ.
- Chưa có chính sách lưu giữ dữ liệu: các bảng chi tiết (`fact_cell_flow`, `traffic_incidents`, `fact_traffic`) tăng liên tục mỗi 10 phút, lớn nhất là `fact_cell_flow`. Hướng xử lý: chỉ giữ dữ liệu chi tiết một khoảng thời gian (bảng mart đã giữ số liệu theo giờ) hoặc chia bảng theo tháng.
- Dữ liệu chỉ liên tục khi máy chạy 24/7 (xem [Chạy 24/7 trên máy chủ](#chạy-247-trên-máy-chủ)); khi máy tắt, `catchup=False` nên không chạy bù vì API chỉ trả dữ liệu hiện tại.
- HERE trả về mọi đoạn đường trong bán kính 500 m; script lấy tất cả các đoạn khớp từ khóa trong `HERE_MATCH` (`roads.py`) và tính tốc độ trung bình theo chiều dài, nếu không đoạn nào khớp thì lấy đoạn gần nhất (Cầu Thanh Trì, Cầu Nhật Tân hiện thuộc trường hợp này). Thêm tuyến HERE mới cần kiểm tra trên bản đồ xem đoạn được chọn có đúng không.
- Các sự cố thu thập trước ngày 29/11/2026 không có tên đường và `incident_id` (rỗng), do khi đó API TomTom chưa được yêu cầu trả về các trường này.

## Giấy phép

Repository hiện chưa khai báo giấy phép. Hãy bổ sung LICENSE nếu muốn quy định rõ cách người khác được sử dụng, sửa đổi hoặc phân phối dự án.
