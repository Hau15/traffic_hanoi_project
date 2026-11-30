"""Cấu hình dùng chung: đọc biến môi trường từ file .env cạnh file này."""
import os
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent / ".env"


def _load_env(path):
    # Không có hoặc không đọc được (vd. trong container Airflow: .env thuộc user khác với
    # quyền 600) thì bỏ qua; khi đó cấu hình phải đến từ biến môi trường (docker-compose).
    if not path.exists() or not os.access(path, os.R_OK):
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        # Biến môi trường đã đặt sẵn (vd. trong Docker) được ưu tiên hơn .env
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


_load_env(ENV_FILE)


def require(name):
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Thiếu biến môi trường {name}. Hãy khai báo trong file .env")
    return value


DB_CONFIG = {
    "host": os.getenv("DB_HOST", "localhost"),
    "user": os.getenv("DB_USER", "root"),
    "password": os.getenv("DB_PASSWORD", "root"),
    "database": os.getenv("DB_NAME", "traffic_db"),
}


SECRET_NAMES = ("TOMTOM_API_KEY", "HERE_API_KEY")


def redact(text):
    """Che các giá trị bí mật (API key, mật khẩu) trước khi in ra log."""
    text = str(text)
    for name in SECRET_NAMES:
        value = os.getenv(name)
        if value and len(value) >= 4:
            text = text.replace(value, "***")
    return text
