"""Dữ liệu mẫu dùng chung cho các test (không cần MySQL)."""
import pandas as pd
import pytest

HOURLY_COLUMNS = ["road_name", "day", "hour", "n", "ratio_sum", "speed_sum",
                  "tpk_sum", "fpk_sum", "dpk_sum", "dpk_max"]


def hourly_row(road, day, hour, speed, free, n=6):
    """Một dòng của bảng gộp theo giờ (giống dashboard.data.load_hourly) với n lần đo cùng tốc độ."""
    tpk, fpk = 60 / max(speed, 3), 60 / free
    return {"road_name": road, "day": pd.Timestamp(day), "hour": hour, "n": n,
            "ratio_sum": min(speed / free, 1) * n, "speed_sum": speed * n,
            "tpk_sum": tpk * n, "fpk_sum": fpk * n, "dpk_sum": max(tpk - fpk, 0) * n, "dpk_max": max(tpk - fpk, 0)}


def make_hourly(rows):
    if not rows:
        h = pd.DataFrame({c: pd.Series(dtype=float) for c in HOURLY_COLUMNS})
        h["road_name"] = h["road_name"].astype(str)
        h["day"] = pd.to_datetime(h["day"])
    else:
        h = pd.DataFrame(rows)
    h["weekend"] = h["day"].dt.day_of_week >= 5
    return h


@pytest.fixture
def lengths():
    return pd.Series({"A": 6.0, "B": 3.0})
