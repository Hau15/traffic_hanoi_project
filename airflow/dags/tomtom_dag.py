from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.bash import BashOperator

PROJECT_DIR = "/home/bui-duc-hau/traffic_hanoi_project"
# Dùng Python trong venv vì Python hệ thống không có mysql-connector
PYTHON = f"{PROJECT_DIR}/venv/bin/python"

default_args = {
    "owner": "airflow",
    "depends_on_past": False,
    "email_on_failure": False,
    "email_on_retry": False,
    "retries": 1,
    "retry_delay": timedelta(minutes=5),
}


def run_script(task_id, script):
    return BashOperator(
        task_id=task_id,
        bash_command=f"cd {PROJECT_DIR} && {PYTHON} {script}",
        execution_timeout=timedelta(minutes=5),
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
    tomtom_flow = run_script("ingest_tomtom_flow", "ingest_tomtom_flow.py")
    here_flow = run_script("ingest_here_flow", "ingest_here.py")

    # Luồng sự cố: lấy dữ liệu thô rồi nạp vào star schema (fact_traffic)
    tomtom_incidents = run_script("ingest_tomtom_incidents", "ingest_tomtom_incidents.py")
    transform = run_script("transform_incidents", "transform_data.py")

    tomtom_incidents >> transform
