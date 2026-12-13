# Chạy 24/7 trên Oracle Cloud (Always Free)

Mục tiêu: dữ liệu được thu đủ 144 lần mỗi ngày, không phụ thuộc laptop bật hay tắt. Cả hệ thống
(MySQL + Airflow + dashboard) chạy trên một máy ảo ARM miễn phí bằng đúng file `docker-compose.yml` như trên laptop.

Thời gian: khoảng 30–45 phút. Bạn cần một thẻ Visa/Mastercard để Oracle xác minh danh tính (gói Always Free không trừ tiền).

## 1. Tạo tài khoản

1. Đăng ký tại <https://www.oracle.com/cloud/free/>.
2. **Home region** chọn **Singapore** (gần Việt Nam). Region này **không đổi được** về sau, và tài nguyên miễn phí chỉ có ở home region.

## 2. Tạo máy ảo

Vào **Compute → Instances → Create instance**:

| Mục | Chọn |
|---|---|
| Image | **Canonical Ubuntu 24.04** (bản aarch64) |
| Shape | **VM.Standard.A1.Flex**: **2 OCPU, 12 GB RAM** (tối đa của gói Always Free) |
| Networking | Để mặc định (tạo VCN mới, có public IPv4) |
| SSH keys | Dán khóa công khai của laptop (xem bên dưới) |
| Boot volume | 50 GB (gói miễn phí cho tổng cộng 200 GB) |

Tạo SSH key trên laptop nếu chưa có, rồi copy nội dung file `.pub` vào ô SSH keys:

```bash
ssh-keygen -t ed25519
cat ~/.ssh/id_ed25519.pub
```

Nếu báo **"Out of capacity"**: Oracle đang hết máy ARM ở vùng đó. Thử lại sau vài giờ, hoặc chọn availability domain khác.

**Không cần mở thêm cổng nào.** Mặc định chỉ có cổng SSH (22). Dashboard và Airflow chỉ nghe trên `127.0.0.1`
của máy chủ và được xem qua đường hầm SSH (bước 5), nên không lộ ra Internet.

### Tránh bị Oracle thu hồi máy

Oracle có thể thu hồi máy Always Free nếu **trong 7 ngày** cả ba chỉ số sau đều dưới 20%: CPU (phân vị 95), mạng và
RAM (riêng với máy A1). Dự án này dùng khoảng 2,4 GB RAM trên 12 GB (khoảng 20–25% khi tính cả hệ điều hành), tức **sát ngưỡng**.

Cách an toàn: **nâng tài khoản lên Pay As You Go** (Billing → Upgrade). Các tài nguyên trong hạn mức Always Free vẫn
miễn phí. Hãy đặt thêm **Budget alert** khoảng 1 USD để được báo ngay nếu có gì phát sinh chi phí. Chính sách có thể
thay đổi: kiểm tra lại trang [Always Free Resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm).

## 3. Cài đặt máy chủ

Trên laptop, đăng nhập vào máy chủ (IP lấy ở trang chi tiết instance):

```bash
ssh ubuntu@<IP>
```

Trên máy chủ:

```bash
git clone https://github.com/Hau15/traffic_hanoi_project.git
cd traffic_hanoi_project
bash deploy/server-setup.sh
```

Script này làm các việc sau:

1. Cài Docker.
2. Đặt múi giờ Việt Nam.
3. Tạo `.env`, trong đó **mật khẩu MySQL và Airflow được sinh ngẫu nhiên**.
4. Dừng lại và yêu cầu bạn điền API key:

```bash
nano .env        # điền TOMTOM_API_KEY và HERE_API_KEY, Ctrl+O để lưu, Ctrl+X để thoát
exit             # lần đầu cần đăng nhập lại để dùng được docker
ssh ubuntu@<IP>
cd traffic_hanoi_project && bash deploy/server-setup.sh   # chạy lại: lần này khởi động MySQL
```

Xem mật khẩu Airflow đã được sinh: `grep AIRFLOW_ADMIN_PASSWORD .env`.

## 4. Chuyển dữ liệu từ laptop lên

Chạy **trên laptop**, trong thư mục dự án:

```bash
bash deploy/migrate.sh ubuntu@<IP>
```

Script làm theo thứ tự sau:

1. Dừng Airflow trên laptop để không thu thập ở hai nơi.
2. Xuất database.
3. Gửi lên máy chủ và nạp vào.
4. Bật Airflow và dashboard trên máy chủ.
5. In số dòng các bảng ở hai bên để bạn đối chiếu. Máy chủ có thể nhiều hơn vài dòng nếu đã kịp chạy một lượt thu thập.

Thời gian máy không thu thập chỉ vài phút. Nếu script dừng giữa chừng, dữ liệu trên laptop vẫn còn nguyên. Khi đó
bật lại thu thập trên laptop bằng `docker compose start airflow` rồi chạy lại script.

Sau khi xong, **không bật lại Airflow trên laptop**. Nếu có hai nơi cùng thu thập, dữ liệu sẽ bị chia ra hai database
khác nhau. Muốn tắt hẳn mọi thứ trên laptop (vẫn giữ dữ liệu cũ trong volume): `docker compose down`.

## 5. Xem dashboard và Airflow

Từ laptop, mở đường hầm SSH (giữ cửa sổ terminal này mở):

```bash
ssh -N -L 8501:localhost:8501 -L 8080:localhost:8080 ubuntu@<IP>
```

Rồi mở <http://localhost:8501> (dashboard) và <http://localhost:8080> (Airflow, tài khoản `admin`).

## 6. Sao lưu hằng ngày

Trên máy chủ, chạy lệnh này **một lần** để cài lịch sao lưu lúc 3:15 sáng, giữ 14 ngày gần nhất trong `~/backups`:

```bash
mkdir -p ~/backups
(crontab -l 2>/dev/null; echo "15 3 * * * $HOME/traffic_hanoi_project/deploy/backup-db.sh >> $HOME/backups/backup.log 2>&1") | crontab -
```

Nên tải bản sao lưu về laptop định kỳ, vì máy chủ hỏng thì bản sao lưu trên đó cũng mất theo:

```bash
scp ubuntu@<IP>:backups/traffic_db_*.sql.gz ~/traffic_backups/
```

## Cập nhật code sau này

Mỗi lần push code mới lên GitHub, chạy trên máy chủ:

```bash
cd ~/traffic_hanoi_project && git pull && docker compose up -d --build
```

Nếu chỉ sửa DAG hoặc pipeline thì không cần `--build`. Thư mục dự án được gắn thẳng vào container Airflow, nên
`git pull` là đủ. Nếu sửa dashboard hoặc requirements thì phải build lại.

## Kiểm tra hệ thống còn khỏe

- Tab **Dữ liệu** của dashboard: các ô độ phủ của những ngày gần đây phải đậm (gần 100%).
- Airflow: task `check_data_quality` báo đỏ khi một nguồn quá 30 phút không có dữ liệu mới.
- Trên máy chủ: `docker compose ps` (cả 3 container đều phải `Up`), `df -h` (dung lượng đĩa còn trống).
