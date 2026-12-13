"""Phần sự cố của tab Bản đồ: danh sách sự cố toàn Hà Nội của lần lấy dữ liệu mới nhất, lọc theo mức độ và
tên đường. Bộ lọc trả về cho tab Bản đồ để lọc luôn các chấm sự cố trên bản đồ."""
from dataclasses import dataclass

import streamlit as st

from analytics.incidents import MAGNITUDE, SEVERITY_RANK
from dashboard.format import fold, vn_num, vn_time


@dataclass(frozen=True)
class IncidentFilter:
    levels: tuple = ()   # rỗng: không lọc theo mức độ
    keyword: str = ""

    def apply(self, df):
        """Lọc bảng có cột magnitude_of_delay, from_road, to_road theo mức độ và tên đường."""
        if self.levels:
            df = df[df["magnitude_of_delay"].fillna(0).astype(int).map(MAGNITUDE).fillna("Chưa rõ")
                    .isin(self.levels)]
        if self.keyword:
            needle = fold(self.keyword)
            df = df[(df["from_road"].map(fold) + " " + df["to_road"].map(fold)).str.contains(needle, regex=False)]
        return df


def render(inc):
    """Vẽ chỉ số, bộ lọc và bảng sự cố; trả về bộ lọc người dùng đã chọn."""
    st.markdown("#### Sự cố giao thông")
    if inc.empty:
        st.success("Hiện không ghi nhận sự cố giao thông nào.")
        return IncidentFilter()

    inc = inc.copy()
    inc["magnitude_of_delay"] = inc["magnitude_of_delay"].fillna(0).astype(int)
    inc["delay"] = inc["delay"].fillna(0)
    inc["level"] = inc["magnitude_of_delay"].map(MAGNITUDE).fillna("Chưa rõ")
    inc["rank"] = inc["magnitude_of_delay"].map(SEVERITY_RANK).fillna(len(MAGNITUDE))
    # 0 giây nghĩa là TomTom chưa ước tính -> hiện "—" thay vì "0 phút"/"None"
    inc["delay_text"] = inc["delay"].map(lambda d: f"{d / 60:.1f}".replace(".", ",") if d > 0 else "—")

    st.caption("Phạm vi: toàn khu vực Hà Nội theo TomTom (kinh độ 105,50–106,20, vĩ độ 20,80–21,30), "
               "không chỉ các tuyến đang theo dõi. Bộ lọc bên dưới lọc cả bảng lẫn các chấm sự cố trên bản đồ.")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Tổng sự cố", len(inc))
    c2.metric("Đóng đường / kéo dài", int((inc["magnitude_of_delay"] == 4).sum()))
    c3.metric("Nghiêm trọng", int((inc["magnitude_of_delay"] == 3).sum()))
    c4.metric("Tổng thời gian trễ", f"{vn_num(inc['delay'].sum() / 60, 0)} phút",
              help="Cộng dồn thời gian trễ TomTom ước tính cho từng sự cố (không gồm đóng đường).")

    counts = inc["level"].value_counts()
    levels = [name for name in MAGNITUDE.values() if name in counts]
    chosen = st.pills("Mức độ", levels, selection_mode="multi", default=levels, key="incident_levels",
                      format_func=lambda name: f"{name} ({counts[name]})")
    keyword = st.text_input("Tìm theo tên đường", key="incident_search",
                            placeholder="vd: Giải Phóng, la thanh…")

    # Bỏ chọn hết mức độ = không hiện sự cố nào (khác với IncidentFilter() mặc định là không lọc)
    flt = IncidentFilter(tuple(chosen) or ("—",), keyword.strip())
    view = flt.apply(inc).sort_values(["rank", "delay", "length"], ascending=[True, False, False])

    st.caption(f"Hiển thị {len(view)}/{len(inc)} sự cố · cập nhật lúc {vn_time(inc['record_time'].max())}")
    if view.empty:
        st.info("Không có sự cố nào khớp bộ lọc.")
        return flt
    st.dataframe(
        view[["level", "from_road", "to_road", "delay_text", "length"]],
        hide_index=True, width="stretch", height=min(38 + 35 * len(view), 560),
        column_config={
            "level": "Mức độ",
            "from_road": "Từ đường",
            "to_road": "Đến đường",
            "delay_text": st.column_config.TextColumn(
                "Trễ (phút)", help="—: TomTom chưa ước tính (thường là đóng đường / công trình)"),
            "length": st.column_config.NumberColumn("Dài (m)", format="%d"),
        },
    )
    return flt
