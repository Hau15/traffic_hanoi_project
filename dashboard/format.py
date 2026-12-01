"""Định dạng hiển thị kiểu Việt Nam: dấu phẩy thập phân, dấu chấm hàng nghìn, khung giờ."""
import unicodedata

import pandas as pd


def vn_num(value, decimals=1):
    """29.5 -> "29,5"; 1234 -> "1.234" (dấu phẩy thập phân, dấu chấm hàng nghìn)."""
    text = f"{value:,.{decimals}f}"
    return text.replace(",", "_").replace(".", ",").replace("_", ".")


def vn_time(ts):
    return f"{pd.Timestamp(ts):%H:%M %d/%m}"


def fmt_min(x, signed=False):
    """Số phút 1 chữ số thập phân; signed=True thêm dấu + cho số dương; NaN/None -> "—"."""
    if x is None or x != x:
        return "—"
    return f"{'+' if signed and x > 0.05 else ''}{vn_num(x)}"


def hour_range(h):
    return f"{int(h):02d}–{int(h) + 1:02d}h"


def hour_with_delay(hour, delay):
    """Khung giờ kèm số phút chậm thêm, vd. "17–18h (+15,1 phút)"; không có giờ -> "—"."""
    return "—" if hour is None or hour != hour else f"{hour_range(hour)} ({fmt_min(delay, True)} phút)"


def hours_text(hours):
    """{11, 12, ..., 23} -> "11h–23h"; nhiều khoảng rời nhau thì nối bằng dấu phẩy."""
    hours, parts, i = sorted(set(int(x) for x in hours)), [], 0
    while i < len(hours):
        j = i
        while j + 1 < len(hours) and hours[j + 1] == hours[j] + 1:
            j += 1
        parts.append(f"{hours[i]}h" if i == j else f"{hours[i]}h–{hours[j]}h")
        i = j + 1
    return ", ".join(parts)


def fold(text):
    """Chữ thường, bỏ dấu: để tìm "giai phong" vẫn ra "Giải Phóng"."""
    text = unicodedata.normalize("NFD", str(text or "").lower().replace("đ", "d"))
    return "".join(c for c in text if unicodedata.category(c) != "Mn")
