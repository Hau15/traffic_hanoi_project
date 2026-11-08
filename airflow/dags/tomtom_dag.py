from airflow import DAG
from airflow.operators.bash import BashOperator
from datetime import datetime, timedelta

default_args = {
    'owner': 'airflow',
    'depends_on_past': False,
    'start_date': datetime(2023, 1, 1),
    'email_on_failure': False,
    'email_on_retry': False,
    'retries': 1,
    'retry_delay': timedelta(minutes=5),
}

# Đường dẫn tuyệt đối trỏ tới 2 file kịch bản Python
PATH_TO_TOMTOM = "/home/bui-duc-hau/traffic_hanoi_project/ingest_flow.py"
PATH_TO_HERE = "/home/bui-duc-hau/traffic_hanoi_project/ingest_here.py"

with DAG(
    'hanoi_traffic_master_pipeline',
    default_args=default_args,
    description='Multi-source Traffic Ingestion',
    schedule_interval=timedelta(minutes=10),
    catchup=False,
) as dag:

    # Task 1: Chạy kịch bản TomTom
    task_tomtom = BashOperator(
        task_id='run_tomtom_api',
        bash_command=f'python3 {PATH_TO_TOMTOM}'
    )

    # Task 2: Chạy kịch bản HERE API
    task_here = BashOperator(
        task_id='run_here_api',
        bash_command=f'python3 {PATH_TO_HERE}'
    )

    # Cấu hình cho 2 kịch bản chạy song song cùng lúc
    [task_tomtom, task_here]