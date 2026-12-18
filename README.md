# Hanoi Traffic Project

Dự án thu thập, lưu trữ, xử lý và trực quan hóa dữ liệu giao thông tại Hà Nội. Dữ liệu được lấy từ các API TomTom và HERE, lưu trong MySQL, xử lý theo mô hình Star Schema và tổng hợp theo giờ cho người phân tích và hiển thị bằng dashboard Streamlit. Apache Airflow chạy toàn bộ pipeline mỗi 10 phút và tạo báo cáo, dọn dữ liệu cũ mỗi đêm. Cả hệ thống (MySQL, Airflow, dashboard) chạy bằng một lệnh `docker compose up`.

> **Lưu ý bảo mật:** API key và thông tin kết nối DB được đọc từ file `.env` (không commit lên git). Các key từng xuất hiện trong lịch sử git đã bị thu hồi. Không bao giờ ghi key vào mã nguồn, README hay commit.

## Mục lục

- [Chức năng](#chức-năng)
- [Công nghệ sử dụng](#công-nghệ-sử-dụng)
- [Kiến trúc và cấu trúc dự án](#kiến-trúc-và-cấu-trúc-dự-án)
- [Luồng hoạt động](#luồng-hoạt-động)
- [Yêu cầu hệ thống](#yêu-cầu-hệ-thống)
- [Cài đặt](#cài-đặt)
- [Cấu hình cơ sở dữ liệu](#cấu-hình-cơ-sở-dữ-liệu)
- [Cấu hình API](#cấu-hình-api)
- [Chạy dự án](#chạy-dự-án)
- [Kiểm thử](#kiểm-thử)
- [Airflow](#airflow)
- [Chia sẻ dashboard qua internet](#chia-sẻ-dashboard-qua-internet)
- [Chạy 24/7 trên máy chủ](#chạy-247-trên-máy-chủ)
- [Dự báo ùn tắc](#dự-báo-ùn-tắc)
- [Thời tiết và ngày lễ](#thời-tiết-và-ngày-lễ)
- [Dữ liệu cho người phân tích](#dữ-liệu-cho-người-phân-tích)
- [Cấu trúc dữ liệu](#cấu-trúc-dữ-liệu)
- [Dung lượng dữ liệu](#dung-lượng-dữ-liệu)
- [Khắc phục sự cố](#khắc-phục-sự-cố)
- [Hạn chế hiện tại](#hạn-chế-hiện-tại)
- [Giấy phép](#giấy-phép)

## Chức năng

- Thu thập dữ liệu tốc độ và thời gian di chuyển tại các điểm nóng giao thông ở Hà Nội từ TomTom.
- Thu thập luồng giao thông tại một số điểm từ HERE Traffic API.
- Thu thập sự cố giao thông trong vùng bounding box Hà Nội từ TomTom.
- Thu thập giao thông mọi con đường trong khoảng Vành đai 3 (TomTom Vector Flow Tiles), gom theo ô lục giác H3.
- Chuyển dữ liệu sự cố vào các bảng chiều và bảng sự kiện theo mô hình Star Schema.
- Bảng tổng hợp theo giờ (data mart) và view cho người phân tích, tải CSV ở tab **Dữ liệu**.
- Báo cáo ngày và tuần tự động (Markdown) mỗi đêm, xem ở tab **Báo cáo**.
- Dự báo 3 giờ tới số phút chậm thêm của từng tuyến, kèm độ chính xác thử lại trên dữ liệu cũ (xem [Dự báo ùn tắc](#dự-báo-ùn-tắc)).
- Thời tiết Hà Nội theo giờ (Open-Meteo, không cần key) và lịch ngày lễ Việt Nam (tự tính lịch âm): biết hôm nay có mưa / nghỉ lễ không, bản đồ mưa dự báo 3 giờ tới, mưa làm từng tuyến chậm thêm bao nhiêu, dự báo tách ngày đi làm với ngày nghỉ (xem [Thời tiết và ngày lễ](#thời-tiết-và-ngày-lễ)).
- Kiểm tra chất lượng dữ liệu mỗi lần chạy, và tự dọn dữ liệu chi tiết cũ mỗi đêm để database không phình (xem [Dung lượng dữ liệu](#dung-lượng-dữ-liệu)).
- Dashboard 5 tab, số liệu tính bằng **phút**: thời gian đi hết đoạn đường mà API đo và số phút chậm thêm so với lúc đường vắng. Hai tab tình hình hiện tại (**Tổng quan**, **Bản đồ**) tự làm mới mỗi 60 giây; ba tab phân tích (**Lịch sử**, **Báo cáo**, **Dữ liệu**) không bị làm mới giữa chừng. Chỉ tab đang mở mới chạy, tab đang mở nằm trên URL (`?tab=...`), và có cảnh báo khi dữ liệu ngừng cập nhật quá 30 phút. **Tổng quan**: tuyến chậm nhất, số tuyến chậm thêm từ 3 phút, sự cố trên tuyến, tình hình toàn nội thành, so với cùng giờ hôm qua, và **dự báo 3 giờ tới** số phút chậm thêm của từng tuyến (mức thường gặp theo giờ và loại ngày cộng phần đang lệch so với bình thường, nhạt dần mỗi giờ; kèm sai số khi thử lại trên dữ liệu cũ, xem `analytics/forecast.py`). **Bản đồ**: lưới toàn nội thành và 17 tuyến tô màu theo tốc độ, chấm sự cố; bên dưới là danh sách sự cố toàn Hà Nội, lọc theo mức độ và tên đường (lọc luôn các chấm trên bản đồ). **Lịch sử**: xem theo **ngày** (chọn trên lịch, mặc định hôm nay, so với cùng thứ tuần trước) hoặc theo **tuần** (chọn trong danh sách, so với tuần trước): độ phủ, giờ tệ nhất, tuyến tệ nhất, giờ nên tránh/nên đi (6h–22h) của từng tuyến, số sự cố trung bình cùng lúc trên tuyến (TomTom đổi mã sự cố liên tục nên không đếm số mã); bản đồ nhiệt phút chậm thêm (hàng = tuyến) là dòng thời gian kéo ngang được: kiểu ngày mỗi cột một giờ, kiểu tuần mỗi cột một ngày (Thứ 2 → Chủ nhật); mở ra thấy đúng ngày / tuần đang chọn, kéo trục ngang để xem các ngày / tuần trước (tối đa 30 ngày / 8 tuần). **Báo cáo** và **Dữ liệu**: xem bên dưới.
- Không có số lượng phương tiện: API TomTom/HERE đang dùng chỉ trả về tốc độ, thời gian di chuyển và mức kẹt xe; số lượt xe (ước tính) là sản phẩm riêng của TomTom (Traffic Volume / Historical Traffic Volumes).
- DAG Airflow chạy toàn bộ pipeline mỗi 10 phút: tốc độ TomTom, tốc độ HERE, lưới toàn nội thành, sự cố TomTom, thời tiết, biến đổi Star Schema, bảng tổng hợp và kiểm tra chất lượng; DAG thứ hai chạy 0h20 mỗi đêm: báo cáo và dọn dữ liệu cũ.

## Công nghệ sử dụng

| Công nghệ | Vai trò trong dự án |
|---|---|
| **Python** | Ngôn ngữ viết các script thu thập, biến đổi dữ liệu và dashboard. |
| **TomTom Traffic APIs** | Cung cấp dữ liệu tốc độ/luồng giao thông và sự cố giao thông. |
| **HERE Traffic API v7** | Cung cấp dữ liệu luồng giao thông tại các điểm được cấu hình. |
| **TomTom Vector Flow Tiles** | Tình trạng mọi con đường trong khoảng Vành đai 3, dạng Mapbox Vector Tile (protobuf), giải mã bằng `pipeline/sources/mvt.py` tự viết. |
| **Open-Meteo** | Thời tiết theo giờ và dự báo mưa theo khu vực (miễn phí, không cần key). |
| **Requests** | Gửi HTTP request đến các API giao thông. |
| **h3** | Lưới ô lục giác H3 (độ phân giải 9) để gom dữ liệu tile và vẽ bản đồ toàn nội thành. |
| **MySQL 8.0** | Lưu trữ dữ liệu lưu lượng, sự cố và các bảng phục vụ phân tích. |
| **mysql-connector-python** | Kết nối Python với MySQL để đọc và ghi dữ liệu. |
| **Docker / Docker Compose** | Một lệnh `docker compose up` chạy MySQL, dashboard và Airflow; dữ liệu giữ trong volume. |
| **Apache Airflow** | Lên lịch và điều phối toàn bộ pipeline thu thập và biến đổi (chạy trong container `traffic_airflow`). |
| **Pandas / NumPy** | Đọc kết quả truy vấn MySQL thành DataFrame, tính số phút chậm thêm, xếp hạng, dự báo, báo cáo. |
| **Parquet (nén zstd)** | Lưu trữ dữ liệu lưới cũ ra thư mục `archive/` trước khi xóa khỏi MySQL (`pipeline/cleanup.py`). |
| **Streamlit** | Xây dựng giao diện dashboard tương tác. |
| **Plotly Express / pydeck** | Vẽ biểu đồ và bản đồ trạng thái giao thông (pydeck được cài kèm Streamlit). |
| **SQL / Star Schema** | Tổ chức dữ liệu sự cố với bảng fact và các bảng dimension thời gian, địa điểm. |
| **Cloudflare Quick Tunnel** | Chia sẻ dashboard qua internet bằng một đường link (tùy chọn, profile `share`). |
| **pytest / ruff / GitHub Actions** | Unit test, kiểm tra code, tự chạy cả hai mỗi lần push. |

## Kiến trúc và cấu trúc dự án

```text
.
├── airflow/dags/
│   ├── tomtom_dag.py              # DAG hanoi_traffic_master_pipeline: toàn bộ pipeline, mỗi 10 phút
│   └── reports_dag.py             # DAG hanoi_traffic_reports: báo cáo + dọn dữ liệu cũ, 0h20 mỗi đêm
├── config.py                      # Đọc .env, cấu hình DB dùng chung, che key trong log
├── roads.py                       # Danh sách tuyến đường + tọa độ (nguồn DUY NHẤT, dùng chung)
├── pipeline/                      # Thu thập + biến đổi dữ liệu: python -m pipeline <job>
│   ├── __main__.py                #   danh sách job: python -m pipeline <job>
│   ├── sources/                   #   mỗi API một adapter: tomtom.py, here.py, tomtom_tiles.py, weather.py (base.py: gọi HTTP chung)
│   │   └── mvt.py                 #     giải mã Mapbox Vector Tile (protobuf) tự viết
│   ├── models.py                  #   FlowReading, Incident: dữ liệu đã chuẩn hóa
│   ├── ingest.py                  #   một vòng lặp thu thập dùng chung, quy tắc xử lý lỗi
│   ├── repository.py, db.py       #   mọi câu SQL của pipeline; kết nối, tạo/bổ sung schema
│   ├── transform.py               #   nạp sự cố mới vào Star Schema (tăng dần)
│   ├── marts.py                   #   bảng tổng hợp theo giờ mart_* và view v_* (mô tả cột: DATASETS)
│   ├── report.py                  #   báo cáo ngày + tuần (Markdown) vào bảng reports
│   ├── quality.py                 #   báo lỗi khi có tuyến lâu không có dữ liệu
│   ├── weather.py                 #   thời tiết theo giờ (Open-Meteo) -> weather_hourly, weather_area_hourly
│   ├── cleanup.py                 #   dọn dữ liệu chi tiết cũ (lưới -> Parquet trong archive/), giữ database gọn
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
│   ├── forecast.py                #   dự báo phút chậm thêm vài giờ tới + chấm điểm trên dữ liệu cũ
│   ├── holidays.py                #   lịch âm (múi giờ +7) và ngày nghỉ lễ Việt Nam
│   ├── weather.py                 #   giờ mưa, mưa làm mỗi tuyến chậm thêm bao nhiêu, tô vùng mưa trên bản đồ
│   ├── heatmap.py                 #   lưới bản đồ nhiệt dòng thời gian (tuyến × từng giờ hoặc từng ngày)
│   └── geo.py, incidents.py       #   độ dài đoạn đường, ghép sự cố với tuyến
├── dashboard/                     # Giao diện Streamlit
│   ├── data.py                    #   MỌI câu SQL của dashboard (có cache)
│   ├── charts.py                  #   dựng biểu đồ Plotly
│   ├── format.py, theme.py        #   định dạng số/giờ kiểu Việt Nam, màu sắc
│   └── tabs/                      #   overview (+ forecast: dự báo 3 giờ tới), traffic_map (+ mưa dự báo, + incidents: danh sách sự cố), history, reports, datasets
├── scripts/share-link.sh          # in link chia sẻ dashboard (Cloudflare Tunnel)
├── tests/                         # pytest (không cần MySQL hay API key)
├── .github/workflows/ci.yml       # GitHub Actions: ruff + pytest mỗi lần push
├── db/init.sql                    # Tạo toàn bộ bảng khi MySQL khởi động lần đầu
├── deploy/                        # Script chạy 24/7 trên máy chủ: cài đặt, chuyển DB, sao lưu
├── docs/deploy-oracle.md          # Hướng dẫn chạy trên Oracle Cloud (Always Free)
├── docker-compose.yml             # MySQL + dashboard + Airflow (+ tunnel chia sẻ, tùy chọn)
├── Dockerfile, Dockerfile.airflow # Image dashboard; image Airflow + thư viện của pipeline
├── requirements.txt               # Thư viện (ghim phiên bản)
├── requirements-dev.txt           # + pytest, ruff
├── ruff.toml, pytest.ini          # Cấu hình kiểm tra code và test
└── .env.example                   # Mẫu file .env (sao chép thành .env)
```

## Luồng hoạt động

Sơ đồ dưới đây thể hiện luồng dữ liệu ở mức tổng quan. Mỗi 10 phút, Airflow chạy song song các tác vụ thu thập tốc độ (TomTom, HERE), lưới toàn nội thành, thời tiết và luồng sự cố; trong luồng sự cố, bước transform chỉ chạy sau khi lấy sự cố thành công. Sau đó bước `marts` làm mới bảng tổng hợp theo giờ (chạy cả khi một nguồn lỗi), cuối cùng là bước kiểm tra chất lượng dữ liệu. Mỗi đêm lúc 0h20, DAG thứ hai tạo báo cáo ngày / tuần từ bảng tổng hợp rồi dọn dữ liệu chi tiết cũ.

```mermaid
flowchart LR
    subgraph Sources["Nguồn dữ liệu giao thông"]
        TTFlow["TomTom Flow API"]
        TTTiles["TomTom Vector Flow Tiles"]
        TTIncident["TomTom Incident API"]
        HERE["HERE Traffic API"]
        OM["Open-Meteo<br/>(thời tiết)"]
    end

    subgraph Orchestration["Lập lịch"]
        AF["Apache Airflow<br/>DAG: mỗi 10 phút"]
        AFR["Apache Airflow<br/>DAG đêm: 0h20"]
    end

    subgraph Ingestion["Thu thập dữ liệu"]
        FlowScript["pipeline tomtom-flow"]
        IncidentScript["pipeline incidents"]
        HereScript["pipeline here-flow"]
        TileScript["pipeline tomtom-tiles"]
        WeatherScript["pipeline weather"]
    end

    subgraph Storage["Lưu trữ MySQL 8.0"]
        FlowTable[("fact_flow")]
        CellTable[("fact_cell_flow<br/>(ô H3)")]
        RawIncident[("traffic_incidents")]
        Dimensions[("dim_time<br/>dim_location")]
        TrafficFact[("fact_traffic")]
        WeatherTable[("weather_hourly<br/>weather_area_hourly")]
        Marts[("mart_* / view v_*<br/>(theo giờ)")]
        Reports[("reports")]
    end

    Transform["pipeline transform"]
    MartJob["pipeline marts"]
    Quality["pipeline quality"]
    ReportJob["pipeline report"]
    Cleanup["pipeline cleanup"]
    Archive[("archive/<br/>Parquet")]
    Dashboard["app.py (dashboard/, analytics/)<br/>Streamlit + Pandas + Plotly"]
    User["Người dùng"]

    TTFlow --> FlowScript
    TTIncident --> IncidentScript
    HERE --> HereScript
    AF -. "lập lịch song song" .-> FlowScript
    AF -. "lập lịch song song" .-> HereScript
    AF -. "lập lịch song song" .-> IncidentScript
    AF -. "lập lịch song song" .-> TileScript
    AF -. "lập lịch song song" .-> WeatherScript
    OM --> WeatherScript
    WeatherScript --> WeatherTable
    WeatherTable --> Dashboard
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
    AFR -.-> Cleanup
    Marts --> ReportJob
    ReportJob --> Reports
    CellTable --> Cleanup
    Cleanup --> Archive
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
2. Dữ liệu tốc độ theo tuyến được ghi vào `fact_flow` (hình dạng đoạn đo vào `road_geometry`); lưới nội thành vào `fact_cell_flow`; dữ liệu sự cố ban đầu được ghi vào `traffic_incidents`; thời tiết theo giờ (Open-Meteo) được ghi vào `weather_hourly`, mưa theo khu vực vào `weather_area_hourly`.
3. `pipeline/transform.py` lấy các dòng sự cố thô **mới** (sau mốc lưu trong `etl_state`), nạp chiều thời gian và địa điểm, rồi ghi các bản ghi phân tích vào `fact_traffic`.
4. `pipeline/marts.py` tính lại 2 giờ gần nhất của các bảng `mart_*` (xóa rồi ghi lại trong một transaction) và tạo các view `v_*`.
5. `pipeline/quality.py` báo lỗi (task đỏ trong Airflow) nếu có tuyến, nguồn sự cố hoặc lưới nội thành quá 30 phút không có dữ liệu mới.
6. Mỗi đêm, `pipeline/report.py` tạo báo cáo ngày và tuần từ bảng mart (lưu vào `reports`), rồi `pipeline/cleanup.py` chuyển lưới cũ ra Parquet và xóa dữ liệu chi tiết cũ (xem [Dung lượng dữ liệu](#dung-lượng-dữ-liệu)).
7. Dashboard (`app.py`) truy vấn MySQL qua `dashboard/data.py`, tính toán bằng `analytics/`, hiển thị chỉ số hiện tại, bản đồ, sự cố, lịch sử theo ngày / tuần, báo cáo và dữ liệu tải về; giao diện tự làm mới khoảng mỗi 60 giây.

## Yêu cầu hệ thống

Cả hệ thống chạy trong Docker, nên máy nào chạy được Docker là cài được. Số liệu dưới đây **đo thật** (`docker stats`) khi đủ 4 dịch vụ đang chạy:

| Dịch vụ | RAM | CPU |
|---|---|---|
| Airflow (lên lịch, thu dữ liệu, báo cáo) | ~975 MB | ~5% |
| MySQL | ~260 MB | < 1% |
| Dashboard (Streamlit) | ~215 MB | < 1% |
| Tunnel chia sẻ (tùy chọn) | ~17 MB | ~0% |
| **Tổng** | **~1,5 GB** | **rất nhẹ** |

Ổ đĩa: các image Docker ~5,2 GB (Airflow 3,0 GB, MySQL 1,1 GB, Dashboard 1,0 GB); dữ liệu ~0,6 GB sau 6 tuần, tăng khoảng 1–2 GB/năm vì dữ liệu chi tiết cũ được dọn tự động (xem [Dung lượng dữ liệu](#dung-lượng-dữ-liệu)).

| | Tối thiểu | Khuyến nghị |
|---|---|---|
| CPU | 2 nhân | 4 nhân |
| RAM | 4 GB | 8 GB (Docker Desktop trên Windows/macOS tốn thêm RAM) |
| Ổ trống | 10 GB | 20 GB |
| Hệ điều hành | Linux (Ubuntu 22.04+), Windows 10/11 có WSL2, macOS | Linux |
| Phần mềm | Docker + Docker Compose v2 (Docker Desktop đã có sẵn cả hai), Git | |
| Mạng | Internet liên tục (gọi API mỗi 10 phút) | |
| Cổng trống | 8501 (dashboard), 8080 (Airflow), 3306 (MySQL) | |
| Tài khoản | API key TomTom và HERE (gói miễn phí) | |

Đã kiểm chứng trên Ubuntu, Docker 29.1, Docker Compose 2.40. Windows và macOS chưa thử trên máy thật.

Chỉ **xem** dashboard thì không cần cài gì: mở link chia sẻ (xem [Chia sẻ dashboard qua internet](#chia-sẻ-dashboard-qua-internet)).

## Cài đặt

**Bước 1: Cài Docker và Git.**

- Ubuntu: `sudo apt install docker.io docker-compose-v2 git`, rồi `sudo usermod -aG docker $USER` và đăng nhập lại (để chạy `docker` không cần `sudo`).
- macOS: cài **Docker Desktop** (docker.com) và Git, gõ các lệnh Linux bên dưới trong Terminal.
- Windows: cài **Docker Desktop** (docker.com, trình cài tự bật WSL2) và **Git for Windows** (git-scm.com). Sau đó chọn một trong hai cách gõ lệnh:
  - **PowerShell** (không cần cài Ubuntu): dùng các khối lệnh **Windows PowerShell** bên dưới. Mở PowerShell thường, **không** chọn *Run as Administrator* (chạy bằng Administrator thì PowerShell đứng ở `C:\Windows\System32`, không nên tải dự án vào đó).
  - **Terminal Ubuntu (WSL)**: dùng các khối lệnh **Linux / macOS / WSL**. Cài Ubuntu bằng `wsl --install` (PowerShell Administrator), rồi bật Docker Desktop → Settings → Resources → WSL integration → Ubuntu.

Lệnh Linux không chạy được trong PowerShell: PowerShell 5.1 không hiểu dấu `&&`, và Windows không có `chmod` (cũng không cần).

**Bước 2: Lấy API key** (miễn phí, mỗi người dùng key của riêng mình):

- TomTom: đăng ký tại developer.tomtom.com → **Dashboard** → **API Keys** (thường có sẵn một key mặc định).
- HERE: đăng ký tại platform.here.com → **Access Manager** → **Apps** → **Create app** → **API Keys** → **Create API key**.

Không chạy hai máy cùng một key: gói miễn phí giới hạn số lượt gọi mỗi ngày, hai máy sẽ hết lượt gấp đôi.

**Bước 3: Tải dự án và cấu hình.**

Linux / macOS / WSL:

```bash
git clone https://github.com/Hau15/traffic_hanoi_project.git
cd traffic_hanoi_project
cp .env.example .env && chmod 600 .env
```

Windows PowerShell:

```powershell
cd $HOME
git clone https://github.com/Hau15/traffic_hanoi_project.git
cd traffic_hanoi_project
Copy-Item .env.example .env
notepad .env
```

Mở `.env`, điền `TOMTOM_API_KEY`, `HERE_API_KEY`, đặt `DB_PASSWORD` và `AIRFLOW_ADMIN_PASSWORD` (xem [Cấu hình API](#cấu-hình-api)). Thiếu key thì hệ thống vẫn chạy, nhưng các task TomTom/HERE báo lỗi (thời tiết vẫn thu được vì Open-Meteo không cần key).

**Bước 4: Chạy cả hệ thống.**

Linux / macOS / WSL:

```bash
mkdir -p archive && chmod 777 archive     # nơi job cleanup lưu dữ liệu cũ (Airflow chạy bằng user khác)
docker compose up -d --build
```

Windows PowerShell:

```powershell
mkdir archive                             # nơi job cleanup lưu dữ liệu cũ
docker compose up -d --build
docker compose ps                         # kiểm tra 3 container đang chạy
```

Trên Windows, nếu `docker compose up` báo thiếu biến dù đã điền `.env`: mở `.env` bằng VS Code, bấm **CRLF** ở góc dưới bên phải, chọn **LF**, lưu lại rồi chạy lại.

Lần đầu mất khoảng 5–15 phút (tải image, cài thư viện). MySQL tự tạo toàn bộ bảng.

**Bước 5: Bật thu dữ liệu.** Mở http://localhost:8080, đăng nhập `admin` / `AIRFLOW_ADMIN_PASSWORD`, **bật (unpause)** hai DAG `hanoi_traffic_master_pipeline` và `hanoi_traffic_reports` (Airflow mặc định để DAG mới ở trạng thái tạm dừng).

**Bước 6: Xem dashboard** tại http://localhost:8501. Dữ liệu bắt đầu từ trống (API giao thông chỉ trả tình hình hiện tại, không lấy lại được quá khứ): sau 10 phút có lần đo đầu tiên, sau 3 ngày có dự báo 3 giờ tới, sau 1 tuần có báo cáo tuần đầy đủ. Thời tiết tự lấy lùi 92 ngày ngay lần chạy đầu. Muốn mang dữ liệu cũ từ máy khác sang: `deploy/migrate.sh` (xem [Chạy 24/7 trên máy chủ](#chạy-247-trên-máy-chủ)).

| Dịch vụ | Container | Địa chỉ |
|---|---|---|
| Dashboard | `traffic_dashboard` | http://localhost:8501 |
| Airflow | `traffic_airflow` | http://localhost:8080 (tài khoản `admin`, mật khẩu `AIRFLOW_ADMIN_PASSWORD` trong `.env`) |
| MySQL 8.0 | `traffic_mysql` | `localhost:3306` |

- Lần đầu (volume trống), MySQL tự tạo toàn bộ bảng từ `db/init.sql`.
- Docker tự khởi động lại các container khi bật máy (`restart: unless-stopped`).
- Dashboard và Airflow chờ MySQL sẵn sàng (health check) rồi mới khởi động.
- Các cổng chỉ mở trên `127.0.0.1`, máy khác trong mạng không truy cập được.
- Container chạy theo giờ Việt Nam (`TZ=Asia/Ho_Chi_Minh`) để thời gian ghi vào DB giống khi chạy script trên máy.
- Dừng: `docker compose stop` (giữ dữ liệu). Xem log: `docker compose logs -f airflow`.

> Cấu hình trong `docker-compose.yml` dùng tài khoản `root` của MySQL và Airflow `standalone` (SQLite, chạy tuần tự): phù hợp môi trường phát triển, không phù hợp production.

## Cấu hình cơ sở dữ liệu

Thông tin kết nối được đọc từ các biến `DB_HOST`, `DB_USER`, `DB_PASSWORD`, `DB_NAME` trong `.env` (mặc định `localhost`, `root`/`root`, `traffic_db`). Tất cả script dùng chung cấu hình này qua `config.py`.

Khi chạy bằng Compose, MySQL tự tạo toàn bộ bảng từ `db/init.sql` ở lần khởi động đầu tiên (volume trống). File này được sinh từ database đang chạy (`SHOW CREATE TABLE`). Pipeline cũng tự tạo/bổ sung `traffic_incidents`, `road_geometry`, `etl_state`, `fact_cell_flow`, `weather_hourly`, `weather_area_hourly` và cột `lat`/`lon` nếu còn thiếu (`pipeline/db.py`); các bảng `mart_*` và `reports` do `pipeline/marts.py`, `pipeline/report.py` tự tạo.

Với MySQL có sẵn ngoài Compose, tạo bảng bằng:

```bash
mysql -uroot -p traffic_db < db/init.sql
```

## Cấu hình API

Các script cần API key tương ứng:

- `tomtom-flow`, `tomtom-tiles`, `incidents`: `TOMTOM_API_KEY` (TomTom Traffic API).
- `here-flow`: `HERE_API_KEY` (HERE Traffic API v7).
- `transform`, `marts`, `report`, `quality`, `cleanup`, `rename-road` không cần key; `weather` dùng Open-Meteo, cũng không cần key.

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

AIRFLOW_ADMIN_PASSWORD=mat-khau-admin-airflow
```

`config.py` tự đọc file `.env` nằm cạnh nó, không cần cài thêm thư viện. Biến môi trường đã đặt sẵn (ví dụ khi chạy trong Docker) được ưu tiên hơn giá trị trong `.env`. Nếu thiếu key, script dừng ngay và báo rõ biến nào còn thiếu.

`.env` đã có trong `.gitignore` và `.dockerignore`: **không commit file này** và không đưa nó vào image Docker.

## Chạy dự án

Đảm bảo MySQL đang chạy, schema đã được tạo, thông tin kết nối và API key đã được cấu hình.

Phần này dành cho người muốn chạy từng job trên máy, ngoài Docker (cài theo [Cài đặt](#cài-đặt) thì Airflow đã tự chạy hết). Cần Python 3.12 (giống image Docker; thư viện ghim phiên bản trong `requirements.txt`):

```bash
python -m venv venv
source venv/bin/activate         # Linux/macOS
# venv\Scripts\activate          # Windows PowerShell
python -m pip install -r requirements.txt
```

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
python -m pipeline weather       # thời tiết theo giờ từ Open-Meteo (lần đầu lấy lùi 92 ngày) + mưa theo khu vực
python -m pipeline cleanup       # lưới quá 60 ngày -> Parquet trong archive/ rồi xóa; sự cố thô quá 7 ngày -> xóa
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
4. `python -m pipeline tomtom-tiles` để ghi lưới nội thành vào `fact_cell_flow`; `python -m pipeline weather` để có thời tiết.
5. `python -m pipeline marts` để làm mới bảng tổng hợp theo giờ, và `python -m pipeline report` để tạo báo cáo.
6. Chạy `streamlit run app.py` để xem dashboard.

Dashboard cần có dữ liệu trong `fact_flow`, `fact_cell_flow` và các bảng Star Schema; tab **Dữ liệu** và **Báo cáo** cần thêm bảng mart và `reports`. Nếu chưa có dữ liệu, một số phần có thể hiển thị trống.

## Kiểm thử

105 unit test (`tests/`) cho phần tính toán của dashboard (`analytics/`, `dashboard/format.py`), pipeline (đọc phản hồi API mẫu, vòng lặp thu thập với nguồn giả, kiểm tra chất lượng, che key trong log), giải mã vector tile và gom ô H3, bảng mart và dữ liệu tải về, báo cáo, dự báo, thời tiết, ngày lễ và dọn dữ liệu. Không cần MySQL hay API key:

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
ingest_weather            (độc lập: lỗi cũng không ảnh hưởng dữ liệu giao thông)
```

DAG thứ hai, `hanoi_traffic_reports` (`airflow/dags/reports_dag.py`), chạy 0h20 mỗi đêm: `pipeline marts` rồi `pipeline report`, sau đó `pipeline cleanup` (dọn dữ liệu chi tiết cũ, xem [Dung lượng dữ liệu](#dung-lượng-dữ-liệu)) và xóa log Airflow cũ hơn 14 ngày.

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

## Chia sẻ dashboard qua internet

Người khác không cần clone dự án: chỉ cần một đường link. Dịch vụ `tunnel` trong `docker-compose.yml` dùng Cloudflare Quick Tunnel (miễn phí, không cần tài khoản, không mở cổng router) để đưa **riêng dashboard** ra internet; Airflow và MySQL vẫn chỉ mở trong máy.

```bash
docker compose --profile share up -d tunnel   # bật (không tự chạy cùng hệ thống)
./scripts/share-link.sh                       # in link https://....trycloudflare.com
docker compose stop tunnel                    # tắt, link ngừng hoạt động
```

Windows PowerShell không chạy được script bash `share-link.sh`; lấy link bằng:

```powershell
docker logs traffic_tunnel 2>&1 | Select-String trycloudflare
```

- Ai có link cũng xem được dashboard (chỉ xem, không sửa được dữ liệu). Link đổi mỗi lần tunnel khởi động lại (máy bật lại, chạy lại lệnh bật), nên phải gửi lại link mới.
- Link chỉ sống khi máy đang bật. Cần link cố định hoặc giới hạn người xem (Cloudflare Access): tạo tài khoản Cloudflare và một tên miền, rồi dùng named tunnel thay cho Quick Tunnel.

## Chạy 24/7 trên máy chủ

Chạy trên laptop thì máy tắt là mất dữ liệu (tab **Dữ liệu** cho thấy độ phủ từng ngày). Hướng dẫn chạy cả hệ thống trên máy ảo miễn phí của Oracle Cloud: [docs/deploy-oracle.md](docs/deploy-oracle.md). Các script đi kèm nằm trong `deploy/`:

- `server-setup.sh`: cài Docker, đặt múi giờ, tạo `.env` với mật khẩu ngẫu nhiên.
- `migrate.sh`: chuyển database từ laptop lên máy chủ, dừng thu thập trên laptop rồi bật trên máy chủ.
- `backup-db.sh`: sao lưu hằng ngày, giữ 14 bản gần nhất.

## Dự báo ùn tắc

Cuối tab **Tổng quan** có phần **Dự báo 3 giờ tới** (`dashboard/tabs/forecast.py`), viết cho người không cần biết mô hình:

- Vài câu tóm tắt bằng lời: đường sắp đông lên hay vắng đi, tuyến và giờ nên tránh, giờ nào dự báo có mưa.
- Bảng số phút chậm thêm của từng tuyến trong 3 giờ trọn kế tiếp (lúc 11:10 thì dự báo 12h, 13h, 14h), làm tròn phút, tô màu theo mức: xanh thông thoáng (< 1 phút), vàng hơi chậm (1–2), cam chậm (3–5), đỏ rất chậm (≥ 6). Màu và cột "Đến …h" (đông hơn / vắng hơn / như bây giờ) tính theo đúng số hiện trong ô. "~" = ít dữ liệu cũ để học.
- Một câu về độ chính xác; cách tính và bảng sai số nằm trong mục bấm mở "Dự báo được tính thế nào?".

Mô hình nằm trong `analytics/forecast.py`:

```
dự báo(giờ t+k) = mức thường gặp(tuyến, loại ngày, giờ t+k) + 0,75^k × độ lệch lúc này
                  + ảnh hưởng của mưa(tuyến) nếu giờ t+k dự báo có mưa
```

- **Mức thường gặp**: trung bình các giờ cùng tuyến, cùng giờ trong ngày, cùng loại ngày (ngày đi làm / ngày nghỉ: cuối tuần hoặc ngày lễ) đã thu. Ít mẫu thì được kéo về trung bình của giờ đó mọi loại ngày, rồi về trung bình cả tuyến. Giờ chưa từng có dữ liệu thì không dự báo (hiện "—").
- **Độ lệch lúc này**: giờ hiện tại (trung bình các lần đo từ đầu giờ) đang chậm hơn hay nhanh hơn mức thường gặp bao nhiêu. Tắc bất thường thường kéo dài thêm một lúc rồi tan, nên độ lệch còn 75% sau mỗi giờ (hệ số chọn bằng cách thử 0,3–1,0 trên dữ liệu cũ).
- **Độ chính xác**: mỗi ngày dashboard thử lại trên toàn bộ dữ liệu cũ (đứng ở từng giờ trong quá khứ, chỉ dùng dữ liệu tới giờ đó để dự báo rồi so với số đo thật) và ghi sai số dưới bảng. Với 16 ngày dữ liệu đầu tiên: sai số trung bình 0,65 / 0,76 / 0,79 phút cho 1 / 2 / 3 giờ tới, so với 0,93 / 1,57 / 1,98 phút nếu đoán "giữ nguyên như hiện tại".
- **Mưa**: giờ mưa trong quá khứ chậm hơn giờ khô bao nhiêu (từng tuyến, thu nhỏ về 0 khi ít giờ mưa), cộng vào những giờ mà dự báo thời tiết có mưa (cột giờ có 🌧). Chỉ bật khi đã có ít nhất 10 ngày mưa trùng với dữ liệu giao thông: thử trên 2 ngày mưa đầu tiên thì lúc mưa đường lại vắng hơn, thêm phần mưa làm dự báo kém đi, nên chưa đủ để kết luận.
- Không dự báo khi chưa đủ 3 ngày dữ liệu hoặc lần đo mới nhất đã cũ quá 30 phút. Mô hình không biết trước tai nạn; dữ liệu càng nhiều ngày thì mức thường gặp càng chuẩn.

## Thời tiết và ngày lễ

**Thời tiết** (`python -m pipeline weather`, Airflow chạy mỗi 10 phút): lượng mưa, nhiệt độ, mây, độ ẩm, gió theo giờ ở điểm giữa nội thành, từ [Open-Meteo](https://open-meteo.com) (miễn phí, không cần đăng ký). Lần chạy đầu lấy lùi 92 ngày nên dữ liệu giao thông cũ cũng có thời tiết; các lần sau ghi lại 2 ngày gần nhất và dự báo 2 ngày tới. Giờ đã qua là số phân tích lại của mô hình thời tiết (không phải trạm đo).

- Tab **Tổng quan**: thời tiết giờ hiện tại, báo trước nếu sắp mưa; cột giờ có 🌧 trong bảng dự báo.
- Tab **Bản đồ**: dải thời tiết bây giờ + 3 giờ tới phía trên bản đồ (biểu tượng, nhiệt độ, lượng mưa), đồng thời là nút chọn giờ cho lớp **Mưa dự báo**: tô xanh những khu vực dự báo có mưa (đậm = mưa nhiều), bật/tắt được. Ngay dưới dải là một câu cho biết giờ đang chọn có mưa không; 3 giờ tới không mưa mà trong 24 giờ tới có thì dải thêm ô "mưa tới" để bấm xem, giờ nào có khu vực mưa thì gắn 💧. Mỗi khu vực ~8 × 9 km, đúng bằng ô của mô hình thời tiết: đủ để thấy mưa sắp kéo vào phía nào của thành phố, không chính xác tới từng con phố. Lần đầu job `weather` dò các ô quanh nội thành (khoảng 15 ô) bằng lưới điểm, sau đó mỗi lần chỉ hỏi đúng các ô đó và lưu vào `weather_area_hourly`; dashboard chỉ đọc database, không gọi API bên ngoài.
- Tab **Lịch sử**: thời tiết và ngày lễ của ngày / tuần đang xem; mục **Mưa ảnh hưởng thế nào tới từng tuyến?** so mỗi tuyến lúc mưa với lúc khô (cùng giờ, cùng loại ngày) trên toàn bộ dữ liệu: vài câu kết luận bằng lời (mưa làm chậm thêm bao nhiêu, tuyến nào bị nặng nhất, dữ liệu đã đủ chưa), bảng hai cột "Khi mưa, tuyến này…" (Chậm hơn x phút / Gần như không đổi / Nhanh hơn) và "Độ tin cậy" theo số giờ mưa đã quan sát; số liệu kỹ thuật nằm trong mục mở rộng "Cách tính".
- **Báo cáo** ngày / tuần: số giờ mưa, tổng lượng mưa, nhiệt độ; báo cáo ngày có thêm cột mưa theo giờ.
- "Giờ mưa" = từ 0,5 mm/giờ trở lên (`analytics/weather.py`).

**Ngày lễ** (`analytics/holidays.py`): Tết Dương lịch, Tết Nguyên đán (mặc định 28 tháng Chạp đến mùng 5), Giỗ Tổ Hùng Vương (10/3 âm lịch), 30/4, 1/5, Quốc khánh (1–2/9). Lịch âm tự tính theo thuật toán của Hồ Ngọc Đức với múi giờ +7 của Việt Nam (lịch Trung Quốc dùng +8 nên đôi khi lệch một ngày, ví dụ Tết 2030: Việt Nam 2/2, Trung Quốc 3/2). Ngày lễ được tính là **ngày nghỉ** như cuối tuần trong thống kê theo loại ngày và trong dự báo; tab Lịch sử và báo cáo ghi rõ ngày lễ, và nhắc khi kỳ so sánh có ngày lễ. Ngày nghỉ bù hay kỳ nghỉ Tết khác mặc định do Chính phủ công bố từng năm: thêm vào `EXTRA_DAYS_OFF` trong `analytics/holidays.py`.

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
| `traffic_incidents` | Dữ liệu sự cố thô lấy từ TomTom (chỉ giữ 7 ngày; bản đã chuẩn hóa nằm trong `fact_traffic`). |
| `dim_time` | Chiều thời gian dùng để phân tích sự cố. |
| `dim_location` | Chiều tuyến đường/vị trí dùng để phân tích sự cố. |
| `fact_traffic` | Bảng sự kiện giao thông được tạo từ dữ liệu sự cố và các bảng chiều (có `lat`/`lon` điểm giữa sự cố). |
| `road_geometry` | Hình dạng mới nhất của đoạn đường mà API dùng để đo tốc độ, dùng để vẽ tuyến trên bản đồ. Tự tạo khi chạy pipeline. |
| `mart_road_hourly`, `mart_cell_hourly`, `mart_incident_hourly`, `mart_coverage_hourly` | Bảng tổng hợp theo giờ (`pipeline marts`), chỉ lưu đại lượng cộng được (tổng, số lần đo) để gộp tiếp theo ngày/tuần vẫn đúng. Tính lại 2 giờ gần nhất sau mỗi lần thu thập. |
| `v_road_hourly`, `v_cell_hourly`, `v_incident_hourly`, `v_coverage_daily` | View dễ đọc cho người phân tích (trung bình, tỉ lệ, độ phủ `completeness`). Mô tả từng cột: `DATASETS` trong `pipeline/marts.py`, hoặc tab **Dữ liệu** của dashboard. |
| `reports` | Báo cáo ngày và tuần dạng Markdown (`pipeline report`), khóa `(kind, period_start)`. |
| `weather_area_hourly` | Lượng mưa theo giờ của từng ô mô hình thời tiết (~8 × 9 km) quanh nội thành, cho lớp Mưa dự báo của tab Bản đồ. |
| `weather_hourly` | Thời tiết Hà Nội theo giờ từ Open-Meteo (`pipeline weather`): giờ đã qua và dự báo 2 ngày tới, ghi đè theo giờ. |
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
| `weather_hourly` | 1 giờ | `weather` |
| `weather_area_hourly` | 1 ô thời tiết trong 1 giờ | `weather` |
| `mart_road_hourly` | 1 tuyến trong 1 giờ | `marts` |
| `mart_cell_hourly` | 1 ô H3 trong 1 giờ | `marts` |
| `mart_incident_hourly` | 1 giờ | `marts` |
| `mart_coverage_hourly` | 1 nguồn trong 1 giờ | `marts` |
| `reports` | 1 báo cáo ngày hoặc tuần | `report` |

## Dung lượng dữ liệu

Mỗi lần thu thập (10 phút) ghi thêm khoảng 185 KB, phần lớn là lưới toàn nội thành (~1.100 ô) và sự cố (~240 dòng). Để database không phình mãi, DAG `hanoi_traffic_reports` dọn mỗi đêm (`pipeline/cleanup.py`):

| Dữ liệu | Giữ trong MySQL | Sau đó |
|---|---|---|
| `fact_cell_flow` (lưới, mỗi 10 phút) | 60 ngày | Xuất ra `archive/fact_cell_flow/YYYY-MM/YYYY-MM-DD.parquet` (nén zstd, nhỏ hơn ~35 lần: một ngày ~0,5 MB) rồi xóa. Số theo giờ còn mãi trong `mart_cell_hourly`. |
| `traffic_incidents` (sự cố thô) | 7 ngày | Xóa, vì `fact_traffic` đã có đủ (chỉ xóa dòng đã transform). |
| `fact_flow`, `fact_traffic`, `mart_*`, `reports` | mãi mãi | |
| `weather_hourly`, `weather_area_hourly` | mãi mãi | Rất nhỏ: khoảng 24 + 360 dòng mỗi ngày. |
| Log Airflow | 14 ngày | Xóa. |
| Binlog MySQL | 3 ngày (`--binlog-expire-logs-seconds` trong `docker-compose.yml`) | MySQL tự xóa. |

- Job chỉ xóa những giờ mà bảng mart đã tổng hợp xong, và chỉ xóa một ngày lưới sau khi file Parquet của ngày đó đã ghi xong và đọc lại đủ số dòng. Chạy lại bao nhiêu lần cũng được.
- **Đừng xóa các bảng `mart_*`**: chúng được làm mới tăng dần; tính lại từ đầu sẽ thiếu những ngày dữ liệu chi tiết đã dọn. Đọc lại dữ liệu lưu trữ: `pd.read_parquet("archive/fact_cell_flow/2026-12")`.
- MySQL không trả lại dung lượng file sau khi xóa (dùng lại chỗ trống cho dữ liệu mới). Muốn thu nhỏ file ngay: `OPTIMIZE TABLE traffic_incidents, fact_cell_flow;`.
- Ước tính sau khi dọn: MySQL gần như đứng yên ở khoảng 0,5–1 GB, thư mục `archive/` thêm khoảng 0,2 GB/năm nếu chạy 24/7.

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
- Hệ thống chạy trên laptop: máy tắt hoặc ngủ thì không thu dữ liệu, khoảng đó để trống (API chỉ trả tình hình tại thời điểm gọi nên không lấy bù được). Độ phủ từng ngày xem ở tab **Dữ liệu**.
- Dự báo dựa trên quy luật theo giờ / loại ngày (ngày lễ tính như ngày nghỉ) và tình hình hiện tại; phần mưa chỉ bật khi có đủ 10 ngày mưa. Thời tiết lấy một điểm cho cả nội thành, nên mưa rào cục bộ có thể không khớp từng tuyến.
- HERE trả về mọi đoạn đường trong bán kính 500 m; script lấy tất cả các đoạn khớp từ khóa trong `HERE_MATCH` (`roads.py`) và tính tốc độ trung bình theo chiều dài, nếu không đoạn nào khớp thì lấy đoạn gần nhất (Cầu Thanh Trì, Cầu Nhật Tân hiện thuộc trường hợp này). Thêm tuyến HERE mới cần kiểm tra trên bản đồ xem đoạn được chọn có đúng không.
- Bước `transform` nối với `dim_location` bằng phép `=` trên `from_road`, `to_road`: nếu API trả tên đường là `NULL`, sự cố đó bị bỏ qua mà không báo lỗi trong khi mốc nạp vẫn tăng (hiện tên trống được lưu là chuỗi rỗng nên chưa mất dòng).
- Ứng dụng kết nối MySQL bằng tài khoản `root`: cần tài khoản quyền hạn chế khi chạy trên máy chủ.
- Thời gian lưu dạng `DATETIME` không kèm múi giờ, phụ thuộc biến `TZ` của máy chạy: chạy ngoài Docker trên máy đặt giờ UTC sẽ lệch 7 giờ.
- Các sự cố thu thập trước ngày 29/11/2026 không có tên đường và `incident_id` (rỗng), do khi đó API TomTom chưa được yêu cầu trả về các trường này.

## Giấy phép

Repository hiện chưa khai báo giấy phép. Hãy bổ sung LICENSE nếu muốn quy định rõ cách người khác được sử dụng, sửa đổi hoặc phân phối dự án.
