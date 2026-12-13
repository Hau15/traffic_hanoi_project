"""Màu sắc dùng chung: dải màu theo tỉ lệ tốc độ, màu sự cố, bản đồ nhiệt."""

INCIDENT_RGB = [124, 58, 237]  # tím: tách biệt với dải màu của tuyến đường


def hex_to_rgb(color):
    return [int(color[i:i + 2], 16) for i in (1, 3, 5)]


def rgb_hex(rgb):
    return "#" + "".join(f"{c:02x}" for c in rgb)


# Mốc màu cho dải màu liên tục: tỉ lệ tốc độ hiện tại / lúc vắng -> màu (đỏ = tắc, xanh = thông thoáng)
GRADIENT = [(0.25, hex_to_rgb("#c92a2a")), (0.50, hex_to_rgb("#e8590c")),
            (0.75, hex_to_rgb("#e0a100")), (1.00, hex_to_rgb("#2e9e5b"))]


def ratio_to_rgb(ratio):
    """Nội suy màu theo tỉ lệ tốc độ, để phân biệt cả các tuyến cùng trạng thái."""
    if ratio <= GRADIENT[0][0]:
        return GRADIENT[0][1]
    for (r0, c0), (r1, c1) in zip(GRADIENT, GRADIENT[1:]):
        if ratio <= r1:
            t = (ratio - r0) / (r1 - r0)
            return [round(a + (b - a) * t) for a, b in zip(c0, c1)]
    return GRADIENT[-1][1]


HEAT_COLORS = [[0, "#ffffff"], [0.25, "#fdd0a2"], [0.5, "#fd8d3c"], [0.75, "#d94801"], [1, "#7f2704"]]
NO_DATA_GREY = "#e9ecef"    # nền: ô không có dữ liệu
