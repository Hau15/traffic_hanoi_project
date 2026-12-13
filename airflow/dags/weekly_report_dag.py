import os
from datetime import timedelta
from pathlib import Path

import pendulum
from airflow import DAG
from airflow.operators.bash import BashOperator

# Giống tomtom_dag.py. KHÔNG import từ file DAG khác: Airflow sẽ thấy DAG đó ở hai file và bỏ qua nó.
PROJECT_DIR = os.getenv("TRAFFIC_PROJECT_DIR", str(Path(__file__).resolve().parents[2]))
PYTHON = os.getenv("TRAFFIC_PYTHON", f"{PROJECT_DIR}/venv/bin/python")

# Báo cáo tuần (pipeline/report.py) cho tuần vừa kết thúc: 7h sáng thứ Hai giờ Việt Nam.
# Máy tắt lúc đó thì Airflow chạy bù một lần khi bật lại (catchup=False: chỉ lần gần nhất).
with DAG(
    "hanoi_traffic_weekly_report",
    description="Báo cáo tuần giao thông Hà Nội (lưu vào bảng report_weekly, xem ở tab Báo cáo tuần)",
    start_date=pendulum.datetime(2026, 12, 1, tz="Asia/Ho_Chi_Minh"),
    schedule="0 7 * * 1",
    catchup=False,
    max_active_runs=1,
    default_args={"owner": "airflow", "retries": 2, "retry_delay": timedelta(minutes=10)},
) as dag:
    BashOperator(
        task_id="build_weekly_report",
        # Làm mới mart trước để báo cáo có đủ những giờ cuối cùng của tuần
        bash_command=f"cd {PROJECT_DIR} && {PYTHON} -m pipeline marts && {PYTHON} -m pipeline report",
        execution_timeout=timedelta(minutes=10),
    )
