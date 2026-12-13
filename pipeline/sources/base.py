"""Giao diện chung của các nguồn tốc độ và hàm gọi HTTP dùng chung."""
from typing import Protocol

import requests

from config import redact
from pipeline.models import FlowReading, SourceError

TIMEOUT_S = 15


class FlowSource(Protocol):
    """Nguồn tốc độ (Strategy/Adapter): pipeline.ingest.run_flow_ingest chạy được với mọi lớp có dạng này."""
    name: str    # tên hiển thị trong log, vd. "TomTom"
    roads: dict  # {tên tuyến: (vĩ độ, kinh độ)}, lấy từ roads.py

    def fetch(self, road_name: str) -> FlowReading:
        """Đo một tuyến. Lỗi API -> SourceError; API không có dữ liệu cho tuyến -> NoData."""
        ...


def _get(url, params, timeout, ok=(200,)):
    """GET; mọi lỗi mạng/HTTP thành SourceError đã che API key (bỏ traceback gốc có URL)."""
    try:
        response = requests.get(url, params=params, timeout=timeout)
    except requests.RequestException as e:
        raise SourceError(f"lỗi kết nối: {redact(e)}") from None
    if response.status_code not in ok:
        raise SourceError(f"HTTP {response.status_code}: {redact(response.text[:200])}")
    return response


def get_bytes(url, params, timeout=TIMEOUT_S):
    """GET dữ liệu nhị phân (vd. vector tile). 204 No Content (tile không có đường nào) -> b""."""
    return _get(url, params, timeout, ok=(200, 204)).content


def get_json(url, params, timeout=TIMEOUT_S):
    """GET và trả về JSON (lỗi -> SourceError như _get)."""
    response = _get(url, params, timeout)
    try:
        return response.json()
    except ValueError:
        raise SourceError(f"phản hồi không phải JSON: {redact(response.text[:200])}") from None
