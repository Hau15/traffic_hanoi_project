import os
from datetime import datetime, timedelta
from pathlib import Path

from airflow import DAG
from airflow.operators.bash import BashOperator
from airflow.utils.trigger_rule import TriggerRule

# Thư mục dự án = hai cấp trên thư mục chứa DAG (<dự án>/airflow/dags/tomtom_dag.py).
# Có thể ghi đè bằng biến môi trường, ví dụ trong docker-compose.
PROJECT_DIR = os.getenv("TRAFFIC_PROJECT_DIR", str(Path(__file__).resolve().parents[2]))
# Chạy trên máy: Python trong venv (Python hệ thống không có mysql-connector).
# Trong container Airflow: TRAFFIC_PYTHON=python (thư viện đã cài sẵn trong image).
PYTHON = os.getenv("TRAFFIC_PYTHON", f"{PROJECT_DIR}/venv/bin/python")

default_args = {
    "owner": "airflow",
    "depends_on_past": False,
    "email_on_failure": False,
    "email_on_retry": False,
    "retries": 1,
    "retry_delay": timedelta(minutes=5),
}


def run_job(task_id, job, **kwargs):
    """Mỗi task chạy một job của pipeline: python -m pipeline <job> (xem pipeline/__init__.py)."""
    return BashOperator(
        task_id=task_id,
        bash_command=f"cd {PROJECT_DIR} && {PYTHON} -m pipeline {job}",
        execution_timeout=timedelta(minutes=5),
        **kwargs,
    )


with DAG(
    "hanoi_traffic_master_pipeline",
    default_args=default_args,
    description="Thu thập dữ liệu giao thông Hà Nội từ TomTom và HERE",
    start_date=datetime(2023, 1, 1),
    schedule=timedelta(minutes=10),
    catchup=False,
    max_active_runs=1,
) as dag:

    # Luồng tốc độ (fact_flow): chạy song song, độc lập
    tomtom_flow = run_job("ingest_tomtom_flow", "tomtom-flow")
    here_flow = run_job("ingest_here_flow", "here-flow")
    # Toàn thành phố theo ô H3 (fact_cell_flow): hạn mức tile riêng, không ảnh hưởng 2 task trên
    tomtom_tiles = run_job("ingest_tomtom_tiles", "tomtom-tiles")

    # Luồng sự cố: lấy dữ liệu thô rồi nạp vào star schema (fact_traffic)
    tomtom_incidents = run_job("ingest_tomtom_incidents", "incidents")
    transform = run_job("transform_incidents", "transform")
    tomtom_incidents >> transform

    # Thời tiết (Open-Meteo, không cần key): độc lập, lỗi cũng không ảnh hưởng dữ liệu giao thông
    run_job("ingest_weather", "weather")

    # Kiểm tra cuối: chạy cả khi task trước lỗi (all_done), báo đỏ nếu có tuyến lâu không có dữ liệu.
    # Không thử lại: dữ liệu thiếu thì chạy lại ngay cũng không khác.
    quality = run_job("check_data_quality", "quality", trigger_rule=TriggerRule.ALL_DONE, retries=0)

    # Bảng tổng hợp theo giờ cho người phân tích (pipeline/marts.py): làm mới với những gì đã thu được,
    # kể cả khi một nguồn lỗi (all_done); tính lại 2 giờ gần nhất nên lần sau tự bù phần thiếu.
    marts = run_job("build_marts", "marts", trigger_rule=TriggerRule.ALL_DONE)
    [tomtom_flow, here_flow, tomtom_tiles, transform] >> marts >> quality
