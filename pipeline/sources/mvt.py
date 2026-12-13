"""Giải mã Mapbox Vector Tile (MVT 2.1, định dạng protobuf) ở mức tối thiểu: chỉ lấy đường và thuộc tính.

Tự viết thay vì dùng thư viện mapbox-vector-tile vì thư viện đó kéo theo protobuf, mà Airflow (protobuf 5)
và Streamlit/venv (protobuf >= 6.33) cần hai bản không tương thích. Định dạng MVT đơn giản nên vài chục
dòng là đủ: https://github.com/mapbox/vector-tile-spec/tree/master/2.1

Tọa độ trả về là tọa độ trong tile: (0, 0) là góc TRÊN-trái, (extent, extent) là góc dưới-phải; có thể
âm hoặc vượt extent một chút (vùng đệm quanh tile).
"""
import struct
from dataclasses import dataclass

LINESTRING = 2
# Số hiệu trường trong vector_tile.proto
TILE_LAYERS = 3
LAYER_NAME, LAYER_FEATURES, LAYER_KEYS, LAYER_VALUES, LAYER_EXTENT = 1, 2, 3, 4, 5
FEATURE_TAGS, FEATURE_TYPE, FEATURE_GEOMETRY = 2, 3, 4
MOVE_TO, LINE_TO, CLOSE_PATH = 1, 2, 7


@dataclass
class Feature:
    lines: list        # list đường, mỗi đường là list (x, y) trong tọa độ tile
    properties: dict


def _varint(buf, i):
    result = shift = 0
    while True:
        byte = buf[i]
        i += 1
        result |= (byte & 0x7F) << shift
        if byte < 0x80:
            return result, i
        shift += 7


def _fields(buf):
    """Duyệt một message protobuf: sinh ra (số hiệu trường, giá trị); giá trị là int hoặc bytes."""
    i = 0
    while i < len(buf):
        key, i = _varint(buf, i)
        field, wire = key >> 3, key & 7
        if wire == 0:
            value, i = _varint(buf, i)
        elif wire == 1:
            value, i = buf[i:i + 8], i + 8
        elif wire == 2:
            size, i = _varint(buf, i)
            value, i = buf[i:i + size], i + size
        elif wire == 5:
            value, i = buf[i:i + 4], i + 4
        else:
            raise ValueError(f"kiểu dữ liệu protobuf {wire} không được hỗ trợ")
        yield field, value


def _packed(buf):
    out, i = [], 0
    while i < len(buf):
        value, i = _varint(buf, i)
        out.append(value)
    return out


def _zigzag(n):
    return (n >> 1) ^ -(n & 1)


def _value(buf):
    """Message Value: đúng một trong các trường string/float/double/int/uint/sint/bool."""
    for field, v in _fields(buf):
        if field == 1:
            return bytes(v).decode("utf-8")
        if field == 2:
            return struct.unpack("<f", v)[0]
        if field == 3:
            return struct.unpack("<d", v)[0]
        if field == 4:  # int64: số âm được mã hóa bù hai 64 bit
            return v - (1 << 64) if v >= 1 << 63 else v
        if field == 5:
            return v
        if field == 6:
            return _zigzag(v)
        if field == 7:
            return bool(v)
    return None


def _lines(geometry):
    """Chuỗi lệnh MoveTo/LineTo/ClosePath, tọa độ là độ lệch so với điểm trước (zigzag) -> list đường."""
    lines, x, y, i = [], 0, 0, 0
    while i < len(geometry):
        cmd, count = geometry[i] & 7, geometry[i] >> 3
        i += 1
        if cmd == CLOSE_PATH:
            if lines:
                lines[-1].append(lines[-1][0])
            continue
        for _ in range(count):
            x += _zigzag(geometry[i])
            y += _zigzag(geometry[i + 1])
            i += 2
            if cmd == MOVE_TO:
                lines.append([(x, y)])
            elif lines:
                lines[-1].append((x, y))
    return [line for line in lines if len(line) >= 2]


def decode_lines(data, layer_name):
    """(extent, [Feature]) của các đường (LineString/MultiLineString) trong lớp `layer_name`.

    Tile rỗng hoặc không có lớp đó -> (4096, []).
    """
    for field, layer in _fields(data):
        if field != TILE_LAYERS:
            continue
        name, extent, keys, values, raw_features = None, 4096, [], [], []
        for f, v in _fields(layer):
            if f == LAYER_NAME:
                name = bytes(v).decode("utf-8")
            elif f == LAYER_FEATURES:
                raw_features.append(v)
            elif f == LAYER_KEYS:
                keys.append(bytes(v).decode("utf-8"))
            elif f == LAYER_VALUES:
                values.append(_value(v))
            elif f == LAYER_EXTENT:
                extent = v
        if name != layer_name:
            continue
        features = []
        for raw in raw_features:
            tags, geom_type, geometry = [], None, []
            for f, v in _fields(raw):
                if f == FEATURE_TAGS:
                    tags = _packed(v)
                elif f == FEATURE_TYPE:
                    geom_type = v
                elif f == FEATURE_GEOMETRY:
                    geometry = _packed(v)
            if geom_type != LINESTRING:
                continue
            props = {keys[tags[k]]: values[tags[k + 1]] for k in range(0, len(tags) - 1, 2)}
            features.append(Feature(_lines(geometry), props))
        return extent, features
    return 4096, []
