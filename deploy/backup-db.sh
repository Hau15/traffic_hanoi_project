#!/usr/bin/env bash
# Sao lưu database hằng ngày trên máy chủ, giữ KEEP_DAYS bản gần nhất.
# Cài lịch chạy 3:15 sáng mỗi ngày (chạy một lần):
#   (crontab -l 2>/dev/null; echo "15 3 * * * $HOME/traffic_hanoi_project/deploy/backup-db.sh >> $HOME/backups/backup.log 2>&1") | crontab -
set -euo pipefail
BACKUP_DIR=${BACKUP_DIR:-$HOME/backups}
KEEP_DAYS=${KEEP_DAYS:-14}
mkdir -p "$BACKUP_DIR"
out="$BACKUP_DIR/traffic_db_$(date +%Y%m%d_%H%M).sql.gz"

# Mật khẩu lấy từ biến môi trường trong container, không xuất hiện trên dòng lệnh
docker exec traffic_mysql sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysqldump -uroot --single-transaction \
  --no-tablespaces --databases "$MYSQL_DATABASE"' | gzip > "$out.part"
mv "$out.part" "$out"   # chỉ đổi tên khi xuất xong: file dở dang không bị nhầm là bản sao lưu
find "$BACKUP_DIR" -name 'traffic_db_*.sql.gz' -mtime "+$KEEP_DAYS" -delete
echo "$(date '+%F %T') sao lưu xong: $out ($(du -h "$out" | cut -f1))"
