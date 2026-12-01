from datetime import date

import pytest

from analytics import heatmap, metrics, periods
from tests.conftest import hourly_row, make_hourly


@pytest.mark.parametrize("period, expected", [
    (periods.standard_period("Ngày", date(2026, 12, 1)), ["Giờ"]),
    (periods.standard_period("Tuần", date(2026, 11, 23)), ["Giờ", "Ngày"]),
    # Lỗi cũ: tuần vắt qua 2 tháng từng hiện thêm "Tháng" nhưng chỉ ra 1 cột
    (periods.standard_period("Tuần", date(2026, 12, 1)), ["Giờ", "Ngày"]),
    (periods.standard_period("Tháng", date(2026, 11, 1)), ["Giờ", "Ngày", "Tuần", "Thứ trong tuần"]),
    (periods.standard_period("Năm", date(2026, 1, 1)), ["Giờ", "Tuần", "Tháng", "Thứ trong tuần"]),
    (periods.custom_period(date(2026, 10, 20), date(2026, 12, 1)), heatmap.HEAT_COLUMNS),
])
def test_only_meaningful_column_types(period, expected):
    assert heatmap.heat_column_options(period.start, period.end) == expected


# Tháng 11/2026 bắt đầu chủ nhật, kết thúc thứ 2 nên vắt qua 6 tuần (tính từ thứ 2)
@pytest.mark.parametrize("column, n_columns", [("Giờ", 24), ("Ngày", 30), ("Tuần", 6), ("Thứ trong tuần", 7)])
def test_columns_cover_whole_period(column, n_columns):
    p = periods.standard_period("Tháng", date(2026, 11, 1))
    _, keys, labels = heatmap.heat_columns(make_hourly([hourly_row("A", "2026-11-30", 18, 30, 60)]),
                                           column, p.start, p.end)
    assert len(keys) == len(labels) == n_columns


def test_grid_marks_low_data_cells_and_filters_window(lengths):
    p = periods.standard_period("Tuần", date(2026, 11, 23))
    h = metrics.with_km(make_hourly([
        hourly_row("A", "2026-11-23", 16, 30, 60), hourly_row("A", "2026-11-23", 17, 30, 60),  # đủ 2 giờ đo
        hourly_row("A", "2026-11-24", 16, 30, 60),                                             # chỉ 1 giờ
        hourly_row("A", "2026-11-24", 10, 5, 60),                                              # ngoài khung giờ
    ]), lengths)
    grid = heatmap.heat_grid(h, "Ngày", "Cao điểm chiều (16–19h)", ["A", "B"], p.start, p.end)
    assert grid.delay.shape == (2, 7)
    assert grid.delay.iloc[0, 0] == pytest.approx(6)
    assert grid.low.iloc[0, 1] and grid.n_low == 1 and grid.delay.isna().iloc[0, 1]
    assert grid.hours.iloc[0, 1] == 1  # giờ 10h ngoài khung không được tính
    assert grid.delay.loc["B"].isna().all()  # tuyến không có dữ liệu vẫn có hàng
    assert heatmap.color_max(grid) == pytest.approx(6)  # chỉ có 1 ô hiện số: 6 phút
