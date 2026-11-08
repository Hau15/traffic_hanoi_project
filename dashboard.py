import streamlit as st
import pandas as pd
import mysql.connector
import time
import plotly.express as px  # ĐÃ THÊM: Thư viện vẽ biểu đồ Plotly

st.set_page_config(page_title="Hanoi Traffic Dashboard", layout="wide")
st.title("🚗 Bảng điều khiển Giao thông Hà Nội (Real-time)")

def get_connection():
    return mysql.connector.connect(host='localhost', user='root', password='root', database='traffic_db')

def load_current_flow():
    conn = get_connection()
    query = """
        SELECT f.road_name, f.current_speed, f.free_flow_speed, f.travel_time, f.record_time
        FROM fact_flow f
        INNER JOIN (
            SELECT road_name, MAX(record_time) as max_time
            FROM fact_flow
            GROUP BY road_name
        ) latest ON f.road_name = latest.road_name AND f.record_time = latest.max_time
    """
    df = pd.read_sql(query, conn)
    conn.close()
    return df

def load_historical_flow():
    conn = get_connection()
    query = """
        SELECT road_name, current_speed, travel_time, record_time
        FROM fact_flow
        ORDER BY record_time ASC
    """
    df = pd.read_sql(query, conn)
    conn.close()
    return df

def load_incident_data():
    conn = get_connection()
    query = """
        SELECT l.from_road, l.to_road, f.delay 
        FROM fact_traffic f
        JOIN dim_location l ON f.location_id = l.location_id
        JOIN dim_time t ON f.time_id = t.time_id
        WHERE t.record_time = (SELECT MAX(record_time) FROM dim_time)
        ORDER BY f.delay DESC LIMIT 5
    """
    df = pd.read_sql(query, conn)
    conn.close()
    return df

# Lấy dữ liệu từ Database
df_current = load_current_flow()
df_hist = load_historical_flow()
df_incident = load_incident_data()

if not df_current.empty:
    st.caption(f"Cập nhật mới nhất lúc: {df_current['record_time'].iloc[0]}")

# Tạo 3 Tab chuyên nghiệp
tab1, tab2, tab3 = st.tabs(["🚦 Tốc độ di chuyển", "⏳ Mật độ & Lưu lượng", "⚠️ Cảnh báo sự cố"])

# --- TAB 1: TỐC ĐỘ ---
with tab1:
    if not df_current.empty:
        cols = st.columns(4)
        for index, row in df_current.iterrows():
            with cols[index % 4]:
                speed = row['current_speed']
                max_speed = row['free_flow_speed']
                ratio = speed / max_speed if max_speed > 0 else 1
                
                status = "🟢 Thoáng" if ratio > 0.7 else "🟡 Chậm" if ratio > 0.4 else "🔴 Ùn Tắc"
                
                st.metric(label=row['road_name'], value=f"{speed} km/h", delta=f"{status} (Tối đa: {max_speed})", delta_color="off")
        
        st.divider()
        st.subheader("📈 Biểu đồ biến động tốc độ")
        
        all_roads = df_hist['road_name'].unique()
        selected_roads_speed = st.multiselect(
            "📍 Chọn tuyến đường để hiển thị (Tốc độ):",
            options=all_roads,
            default=all_roads[:5] 
        )
        
        # ĐÃ SỬA: Vẽ bằng Plotly
        df_hist_filtered_speed = df_hist[df_hist['road_name'].isin(selected_roads_speed)]
        fig_speed = px.line(df_hist_filtered_speed, x='record_time', y='current_speed', color='road_name')
        fig_speed.update_layout(height=400, xaxis_title="Thời gian", yaxis_title="Tốc độ (km/h)", legend_title="Tuyến đường")
        st.plotly_chart(fig_speed, use_container_width=True)

# --- TAB 2: LƯU LƯỢNG (THỜI GIAN) ---
with tab2:
    if not df_current.empty:
        cols = st.columns(4)
        for index, row in df_current.iterrows():
            with cols[index % 4]:
                travel_time = row['travel_time']
                st.metric(label=row['road_name'], value=f"{travel_time} giây", delta="Thời gian qua đoạn", delta_color="off")
        
        st.divider()
        st.subheader("📈 Biểu đồ mật độ (Thời gian di chuyển)")
        
        selected_roads_time = st.multiselect(
            "📍 Chọn tuyến đường để hiển thị (Thời gian):",
            options=all_roads,
            default=all_roads[:5] 
        )
        
        # ĐÃ SỬA: Vẽ bằng Plotly
        df_hist_filtered_time = df_hist[df_hist['road_name'].isin(selected_roads_time)]
        fig_time = px.line(df_hist_filtered_time, x='record_time', y='travel_time', color='road_name')
        fig_time.update_layout(height=400, xaxis_title="Thời gian", yaxis_title="Thời gian di chuyển (giây)", legend_title="Tuyến đường")
        st.plotly_chart(fig_time, use_container_width=True)

# --- TAB 3: SỰ CỐ ---
with tab3:
    if df_incident.empty or df_incident['delay'].max() == 0:
        st.success("Tuyệt vời! Hiện tại không ghi nhận sự cố kẹt xe bất thường nào từ TomTom API.")
    else:
        st.dataframe(df_incident, use_container_width=True)

# Tự động làm mới
time.sleep(60)
st.rerun()