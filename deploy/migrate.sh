#!/usr/bin/env bash
# Chuyển toàn bộ dữ liệu từ laptop lên máy chủ rồi để máy chủ thu thập thay laptop.
# Chạy TRÊN LAPTOP, trong thư mục dự án:  bash deploy/migrate.sh ubuntu@<IP> [thư mục dự án trên máy chủ]
#
# Thứ tự (để không thu thập trùng ở hai nơi và mất ít dữ liệu nhất):
#   1. máy chủ: MySQL đã chạy (deploy/server-setup.sh)
#   2. laptop: DỪNG Airflow (ngừng thu thập)
#   3. laptop: xuất database -> gửi lên -> máy chủ: nạp vào
#   4. máy chủ: bật Airflow + dashboard, so số dòng hai bên
# Lỗi giữa chừng: laptop chưa bị xóa gì; bật lại thu thập trên laptop bằng  docker compose start airflow
set -euo pipefail
cd "$(dirname "$0")/.."

SERVER=${1:?Cách dùng: bash deploy/migrate.sh ubuntu@<IP máy chủ> [thư mục trên máy chủ]}
REMOTE_DIR=${2:-traffic_hanoi_project}
DUMP=traffic_db_$(date +%Y%m%d_%H%M).sql.gz
# Mật khẩu lấy từ biến môi trường trong container, không xuất hiện trên dòng lệnh / trong log
MYSQL_AS_ROOT='MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec'

step() { printf '\n== %s\n' "$*"; }
trap 'echo; echo "!! Dừng giữa chừng. Dữ liệu trên laptop còn nguyên; thu thập lại trên laptop: docker compose start airflow"' ERR

count_rows() {  # số dòng các bảng chính, để so hai bên
  echo "SELECT 'fact_flow', COUNT(*) FROM fact_flow UNION ALL SELECT 'traffic_incidents', COUNT(*) FROM traffic_incidents
        UNION ALL SELECT 'fact_cell_flow', COUNT(*) FROM fact_cell_flow UNION ALL SELECT 'fact_traffic', COUNT(*) FROM fact_traffic"
}

step "1/5 Kiểm tra máy chủ $SERVER"
ssh "$SERVER" "cd $REMOTE_DIR && test -f .env && docker compose up -d --wait mysql-db >/dev/null && echo 'MySQL trên máy chủ: sẵn sàng'"

step "2/5 Dừng thu thập trên laptop (Airflow)"
docker compose stop airflow

step "3/5 Xuất database trên laptop -> $DUMP"
docker exec traffic_mysql sh -c "$MYSQL_AS_ROOT mysqldump -uroot --single-transaction --no-tablespaces \
  --databases \"\$MYSQL_DATABASE\"" | gzip > "$DUMP"
ls -lh "$DUMP"

step "4/5 Gửi lên máy chủ và nạp vào MySQL"
scp "$DUMP" "$SERVER:$REMOTE_DIR/"
ssh "$SERVER" "cd $REMOTE_DIR && gunzip -c $DUMP | docker exec -i traffic_mysql sh -c '$MYSQL_AS_ROOT mysql -uroot' \
  && mkdir -p ~/backups && mv $DUMP ~/backups/"

step "5/5 Bật Airflow + dashboard trên máy chủ (lần đầu build image mất vài phút)"
ssh "$SERVER" "cd $REMOTE_DIR && docker compose up -d --build --wait"
echo "Số dòng   laptop | máy chủ:"
paste <(count_rows | docker exec -i traffic_mysql sh -c "$MYSQL_AS_ROOT mysql -uroot -N traffic_db") \
      <(count_rows | ssh "$SERVER" "docker exec -i traffic_mysql sh -c '$MYSQL_AS_ROOT mysql -uroot -N traffic_db'" | cut -f2)

trap - ERR
cat <<EOF

Xong: máy chủ đang thu thập dữ liệu 24/7. Bản sao database: ~/backups/$DUMP trên máy chủ, ./$DUMP trên laptop.
Airflow trên laptop đã dừng, ĐỪNG bật lại (sẽ thu thập ở hai nơi, dữ liệu bị chia đôi).
Tắt hẳn mọi thứ trên laptop (giữ nguyên dữ liệu cũ trong volume):  docker compose down
Xem dashboard / Airflow của máy chủ:  ssh -N -L 8501:localhost:8501 -L 8080:localhost:8080 $SERVER
  rồi mở http://localhost:8501 và http://localhost:8080
EOF
