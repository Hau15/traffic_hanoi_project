import pandas as pd

from dashboard.tabs.incidents import IncidentFilter

INC = pd.DataFrame({"magnitude_of_delay": [3, 1, None], "from_road": ["Giải Phóng", "Kim Mã", None],
                    "to_road": ["Kim Đồng", "Đào Tấn", "La Thành"]})


def test_default_filter_keeps_everything():
    assert len(IncidentFilter().apply(INC)) == 3


def test_filter_by_level_and_accent_insensitive_road_name():
    assert list(IncidentFilter(("Nghiêm trọng",)).apply(INC)["from_road"]) == ["Giải Phóng"]
    assert list(IncidentFilter((), "kim").apply(INC)["from_road"]) == ["Giải Phóng", "Kim Mã"]  # khớp cả "Kim Đồng"
    assert list(IncidentFilter((), "la thanh").apply(INC)["to_road"]) == ["La Thành"]          # tên đường trống
