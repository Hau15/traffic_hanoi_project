"""Ngày nghỉ lễ của Việt Nam, để thống kê và dự báo không lẫn ngày lễ (đường vắng hẳn) với ngày đi làm.

Lịch âm tính theo thuật toán của Hồ Ngọc Đức (https://www.informatik.uni-leipzig.de/~duc/amlich/) với múi giờ
+7 của Việt Nam (lịch âm Trung Quốc dùng +8 nên đôi khi lệch một ngày). Đã đối chiếu: Tết 2023–2030, Giỗ Tổ
2024–2027.

Ngày lễ theo Bộ luật Lao động (Điều 112, Quốc khánh 2 ngày từ 2025): Tết Dương lịch 1/1; Tết Nguyên đán;
Giỗ Tổ 10/3 âm lịch; 30/4; 1/5; Quốc khánh 2/9 và một ngày liền kề. Kỳ nghỉ Tết thật do Chính phủ chốt từng năm,
ở đây lấy mặc định 28 tháng Chạp đến mùng 5 (như năm 2027). Ngày nghỉ bù / hoán đổi chính thức thì thêm tay vào
EXTRA_DAYS_OFF.
"""
import math
from datetime import date, timedelta
from functools import lru_cache

import pandas as pd

TZ = 7.0                   # múi giờ Việt Nam
_EPOCH = 1721425           # số ngày Julius của date.fromordinal(0)
_K0 = 2415021.076998695    # trăng mới gốc của thuật toán (1/1/1900)
_SYNODIC = 29.530588853    # độ dài trung bình một tháng âm (ngày)
TET_BEFORE, TET_AFTER = 2, 4   # nghỉ Tết mặc định: từ mùng 1 - 2 ngày (28 Chạp) đến mùng 1 + 4 ngày (mùng 5)

# Ngày nghỉ theo thông báo chính thức mà quy tắc chung không suy ra được (nghỉ bù, hoán đổi). Nguồn:
# Thông báo 11483/TB-BNV (lịch nghỉ Tết Âm lịch và Quốc khánh 2027).
EXTRA_DAYS_OFF = {
    date(2027, 9, 3): "Quốc khánh (nghỉ thêm)",
}


def _jd(d):
    return d.toordinal() + _EPOCH


def _date(jd):
    return date.fromordinal(int(jd) - _EPOCH)


def _new_moon(k):
    """Thời điểm (số ngày Julius, giờ UTC) của lần trăng mới thứ k kể từ 1/1/1900."""
    t = k / 1236.85
    t2, t3, dr = t * t, t * t * t, math.pi / 180
    jd1 = 2415020.75933 + 29.53058868 * k + 0.0001178 * t2 - 0.000000155 * t3
    jd1 += 0.00033 * math.sin((166.56 + 132.87 * t - 0.009173 * t2) * dr)
    m = 359.2242 + 29.10535608 * k - 0.0000333 * t2 - 0.00000347 * t3          # dị thường trung bình Mặt Trời
    mpr = 306.0253 + 385.81691806 * k + 0.0107306 * t2 + 0.00001236 * t3      # dị thường trung bình Mặt Trăng
    f = 21.2964 + 390.67050646 * k - 0.0016528 * t2 - 0.00000239 * t3         # đối số vĩ độ Mặt Trăng
    c1 = (0.1734 - 0.000393 * t) * math.sin(m * dr) + 0.0021 * math.sin(2 * dr * m)
    c1 += -0.4068 * math.sin(mpr * dr) + 0.0161 * math.sin(dr * 2 * mpr) - 0.0004 * math.sin(dr * 3 * mpr)
    c1 += 0.0104 * math.sin(dr * 2 * f) - 0.0051 * math.sin(dr * (m + mpr))
    c1 += -0.0074 * math.sin(dr * (m - mpr)) + 0.0004 * math.sin(dr * (2 * f + m))
    c1 += -0.0004 * math.sin(dr * (2 * f - m)) - 0.0006 * math.sin(dr * (2 * f + mpr))
    c1 += 0.0010 * math.sin(dr * (2 * f - mpr)) + 0.0005 * math.sin(dr * (2 * mpr + m))
    if t < -11:
        delta_t = 0.001 + 0.000839 * t + 0.0002261 * t2 - 0.00000845 * t3 - 0.000000081 * t * t3
    else:
        delta_t = -0.000278 + 0.000265 * t + 0.000262 * t2
    return jd1 + c1 - delta_t


def _new_moon_day(k):
    """Ngày (số ngày Julius) có trăng mới thứ k, theo giờ Việt Nam."""
    return math.floor(_new_moon(k) + 0.5 + TZ / 24)


def _sun_longitude_sector(jdn):
    """Kinh độ Mặt Trời lúc 0h ngày jdn (giờ VN), chia 12 cung 30° -> 0..11 (cung 9 chứa Đông chí)."""
    t = (jdn - 0.5 - TZ / 24 - 2451545.0) / 36525
    t2, dr = t * t, math.pi / 180
    m = 357.52910 + 35999.05030 * t - 0.0001559 * t2 - 0.00000048 * t * t2
    l0 = 280.46645 + 36000.76983 * t + 0.0003032 * t2
    dl = (1.914600 - 0.004817 * t - 0.000014 * t2) * math.sin(dr * m)
    dl += (0.019993 - 0.000101 * t) * math.sin(dr * 2 * m) + 0.000290 * math.sin(dr * 3 * m)
    lon = ((l0 + dl) * dr) % (2 * math.pi)
    return math.floor(lon / math.pi * 6)


def _month11(year):
    """Ngày bắt đầu tháng 11 âm lịch (tháng chứa Đông chí) của năm dương `year`."""
    k = math.floor((_jd(date(year, 12, 31)) - 2415021) / _SYNODIC)
    nm = _new_moon_day(k)
    return _new_moon_day(k - 1) if _sun_longitude_sector(nm) >= 9 else nm


def _leap_offset(a11):
    """Tháng nhuận là tháng thứ mấy sau tháng 11 (tháng đầu tiên không chứa trung khí)."""
    k = math.floor((a11 - _K0) / _SYNODIC + 0.5)
    i, arc = 1, _sun_longitude_sector(_new_moon_day(k + 1))
    while True:
        last, i = arc, i + 1
        arc = _sun_longitude_sector(_new_moon_day(k + i))
        if arc == last or i >= 14:
            return i - 1


def lunar_to_solar(day, month, year, leap=False):
    """Ngày âm lịch (ngày, tháng, năm âm) -> date dương lịch. None nếu tháng nhuận không tồn tại."""
    if month < 11:
        a11, b11 = _month11(year - 1), _month11(year)
    else:
        a11, b11 = _month11(year), _month11(year + 1)
    k = math.floor(0.5 + (a11 - _K0) / _SYNODIC)
    off = (month - 11) % 12
    if b11 - a11 > 365:  # năm âm có tháng nhuận
        leap_off = _leap_offset(a11)
        leap_month = (leap_off - 2) % 12
        if leap and month != leap_month:
            return None
        if leap or off >= leap_off:
            off += 1
    elif leap:
        return None
    return _date(_new_moon_day(k + off) + day - 1)


def tet(year):
    """Mùng 1 Tết Nguyên đán của năm âm lịch bắt đầu trong năm dương `year`."""
    return lunar_to_solar(1, 1, year)


@lru_cache(maxsize=64)
def days_off(year):
    """{date: tên ngày lễ} các ngày nghỉ lễ (không tính thứ Bảy, Chủ nhật thông thường) trong năm dương `year`."""
    out = {date(year, 1, 1): "Tết Dương lịch",
           lunar_to_solar(10, 3, year): "Giỗ Tổ Hùng Vương",
           date(year, 4, 30): "Giải phóng miền Nam",
           date(year, 5, 1): "Quốc tế Lao động",
           date(year, 9, 2): "Quốc khánh"}
    if year >= 2025:
        out[date(year, 9, 1)] = "Quốc khánh"
    for y in (year, year + 1):  # kỳ nghỉ Tết của năm âm sau có thể bắt đầu từ cuối tháng 1 năm nay
        first = tet(y)
        for i in range(-TET_BEFORE, TET_AFTER + 1):
            d = first + timedelta(days=i)
            if d.year == year:
                out[d] = "Tết Nguyên đán"
    out.update({d: name for d, name in EXTRA_DAYS_OFF.items() if d.year == year})
    return dict(sorted(out.items()))


def holiday_name(d):
    """Tên ngày lễ nếu `d` là ngày nghỉ lễ, ngược lại None."""
    d = pd.Timestamp(d).date()
    return days_off(d.year).get(d)


def is_day_off(ts):
    """Series/Index thời điểm -> mảng bool: cuối tuần hoặc ngày nghỉ lễ (đường vắng hơn ngày đi làm)."""
    ts = pd.Series(pd.to_datetime(ts)).reset_index(drop=True)
    days = ts.dt.normalize()
    lookup = {pd.Timestamp(d): True for y in days.dt.year.dropna().unique() for d in days_off(int(y))}
    return ((ts.dt.day_of_week >= 5) | days.map(lookup).fillna(False).astype(bool)).to_numpy()


def holidays_between(start, end):
    """[(date, tên)] các ngày lễ trong [start, end)."""
    start, end = pd.Timestamp(start).date(), pd.Timestamp(end).date()
    return [(d, n) for y in range(start.year, end.year + 1) for d, n in days_off(y).items() if start <= d < end]
