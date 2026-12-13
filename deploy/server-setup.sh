#!/usr/bin/env bash
# Cài đặt máy chủ Ubuntu (Oracle Cloud Ampere A1 hoặc VPS bất kỳ) để chạy dự án 24/7.
# Chạy TRÊN MÁY CHỦ, trong thư mục dự án vừa git clone:  bash deploy/server-setup.sh
# Chạy lại nhiều lần vẫn an toàn (bước nào xong rồi thì bỏ qua).
set -euo pipefail
cd "$(dirname "$0")/.."

step() { printf '\n== %s\n' "$*"; }

step "1/5 Cài Docker (gói của Ubuntu, có sẵn bản ARM64)"
if ! command -v docker >/dev/null || ! docker compose version >/dev/null 2>&1; then
  sudo apt-get update -q
  sudo apt-get install -y -q docker.io docker-compose-v2
fi
sudo systemctl enable --now docker   # tự chạy lại sau khi máy chủ khởi động lại
if ! id -nG "$USER" | grep -qw docker; then
  sudo usermod -aG docker "$USER"   # có hiệu lực từ lần đăng nhập SSH sau
fi

step "2/5 Đặt múi giờ Việt Nam (log và lịch chạy dễ đọc; dữ liệu đã theo TZ trong docker-compose.yml)"
sudo timedatectl set-timezone Asia/Ho_Chi_Minh

step "3/5 Tạo file .env (nếu chưa có) với mật khẩu ngẫu nhiên"
if [ ! -f .env ]; then
  umask 077
  sed -e "s/^DB_PASSWORD=.*/DB_PASSWORD=$(openssl rand -hex 16)/" \
      -e "s/^AIRFLOW_ADMIN_PASSWORD=.*/AIRFLOW_ADMIN_PASSWORD=$(openssl rand -hex 12)/" \
      .env.example > .env
  echo "Đã tạo .env (chmod 600). Mật khẩu DB và Airflow đã được sinh ngẫu nhiên."
else
  echo ".env đã có: giữ nguyên."
fi
chmod 600 .env

step "4/5 Kiểm tra API key"
missing=$(grep -E '^(TOMTOM_API_KEY|HERE_API_KEY)=$' .env | cut -d= -f1 || true)
if [ -n "$missing" ]; then
  echo "Còn thiếu: $missing"
  echo "Mở .env để điền:  nano .env   (rồi chạy lại script này)"
  exit 1
fi
echo "Đã có TOMTOM_API_KEY và HERE_API_KEY."

step "5/5 Khởi động MySQL (Airflow và dashboard sẽ bật sau khi chuyển dữ liệu: deploy/migrate.sh)"
if ! docker info >/dev/null 2>&1; then   # phiên SSH hiện tại chưa có quyền nhóm docker
  echo "Đã thêm $USER vào nhóm docker: thoát SSH (exit), đăng nhập lại rồi chạy lại script này."
  exit 0
fi
docker compose up -d --wait mysql-db
docker compose ps
cat <<'EOF'

Xong. Bước tiếp theo, chạy TRÊN LAPTOP (thư mục dự án):
  bash deploy/migrate.sh ubuntu@<IP máy chủ>
Chưa có dữ liệu cũ, hoặc muốn bắt đầu từ đầu: chạy ngay trên máy chủ
  docker compose up -d --build
EOF
