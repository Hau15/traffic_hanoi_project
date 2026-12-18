import os
from datetime import timedelta
from pathlib import Path

import pendulum
from airflow import DAG
from airflow.operators.bash import BashOperator

# Giống tomtom_dag.py. KHÔNG import từ file DAG khác: Airflow sẽ thấy DAG đó ở hai file và bỏ qua nó.
PROJECT_DIR = os.getenv("TRAFFIC_PROJECT_DIR", str(Path(__file__).resolve().parents[2]))
PYTHON = os.getenv("TRAFFIC_PYTHON", f"{PROJECT_DIR}/venv/bin/python")
LOG_KEEP_DAYS = 14

# Báo cáo ngày (hôm qua) và báo cáo tuần (tuần vừa qua): 0h20 mỗi đêm giờ Việt Nam; xong thì dọn dữ liệu chi
# tiết cũ (pipeline/cleanup.py) và log Airflow cũ để ổ đĩa không đầy dần.
# Máy tắt lúc đó thì Airflow chạy bù một lần khi bật lại (catchup=False), và job report tự tạo bù mọi
# ngày / tuần còn thiếu báo cáo, nên tắt máy nhiều ngày cũng không sót.
with DAG(
    "hanoi_traffic_reports",
    description="Báo cáo ngày và tuần (bảng reports, tab Báo cáo), rồi dọn dữ liệu chi tiết cũ và log cũ",
    start_date=pendulum.datetime(2026, 12, 1, tz="Asia/Ho_Chi_Minh"),
    schedule="20 0 * * *",
    catchup=False,
    max_active_runs=1,
    default_args={"owner": "airflow", "retries": 2, "retry_delay": timedelta(minutes=10)},
) as dag:
    reports = BashOperator(
        task_id="build_reports",
        # Làm mới mart trước để báo cáo có đủ những giờ cuối cùng của ngày
        bash_command=f"cd {PROJECT_DIR} && {PYTHON} -m pipeline marts && {PYTHON} -m pipeline report",
        execution_timeout=timedelta(minutes=10),
    )
    # Sau báo cáo: báo cáo hôm qua / tuần trước còn cần dữ liệu chi tiết. Lỗi ở đây không ảnh hưởng báo cáo.
    cleanup = BashOperator(
        task_id="cleanup_old_data",
        bash_command=f"cd {PROJECT_DIR} && {PYTHON} -m pipeline cleanup",
        execution_timeout=timedelta(minutes=30),
    )
    # Log mỗi task (mỗi 10 phút ~7 file) chỉ để xem lỗi: giữ LOG_KEEP_DAYS ngày
    clean_logs = BashOperator(
        task_id="clean_airflow_logs",
        bash_command=(f'find "$AIRFLOW_HOME/logs" -mindepth 1 -type f -mtime +{LOG_KEEP_DAYS} -delete && '
                      'find "$AIRFLOW_HOME/logs" -mindepth 1 -type d -empty -delete'),
        execution_timeout=timedelta(minutes=10),
    )
    reports >> cleanup
