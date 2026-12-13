"""Test pipeline không gọi API thật và không cần MySQL: dùng phản hồi mẫu và nguồn giả."""
import logging
from datetime import datetime, timedelta

import pytest

from pipeline import ingest, log as pipeline_log
from pipeline.models import FlowReading, NoData, SourceError
from pipeline.quality import find_problems
from pipeline.sources import here, tomtom


def here_result(desc, speed, free, length, lat=21.0, lng=105.8):
    points = [{"lat": lat, "lng": lng}, {"lat": lat + 0.001, "lng": lng}]
    return {"location": {"description": desc, "length": length, "shape": {"links": [{"points": points}]}},
            "currentFlow": {"speed": speed, "freeFlow": free}}


def test_tomtom_flow_parsing():
    data = {"flowSegmentData": {"currentSpeed": 25, "freeFlowSpeed": 40, "currentTravelTime": 120,
                                "confidence": 0.9,
                                "coordinates": {"coordinate": [{"latitude": 21.0, "longitude": 105.8}]}}}
    r = tomtom.parse_flow("A", data)
    assert (r.speed_kmh, r.free_flow_kmh, r.travel_time_s, r.source) == (25, 40, 120, "tomtom")
    assert r.paths == [[[105.8, 21.0]]]
    with pytest.raises(SourceError):  # trước đây phản hồi rỗng bị ghi thành tốc độ 0
        tomtom.parse_flow("A", {})


def test_tomtom_incidents_parsing():
    data = {"incidents": [
        {"geometry": {"type": "LineString", "coordinates": [[105.1, 21.1], [105.2, 21.2], [105.3, 21.3]]},
         "properties": {"id": "x", "magnitudeOfDelay": 3, "from": "A", "to": "B", "length": 12.6, "delay": None}},
        {"geometry": None, "properties": {}},
    ]}
    a, b = tomtom.parse_incidents(data)
    assert (a.lat, a.lon, a.length_m, a.delay_s, a.magnitude) == (21.2, 105.2, 13, 0, 3)
    assert (b.lat, b.lon, b.incident_id) == (None, None, "")
    with pytest.raises(SourceError):
        tomtom.parse_incidents({"error": "x"})


def test_here_takes_all_segments_matching_keyword():
    results = [here_result("Cau Nhat Tan", 10, 20, 1000), here_result("Ngo 12", 1, 20, 50),
               here_result("Nhat Tan (South)", 20, 20, 3000)]
    chosen = here.pick_results(results, 21.0, 105.8, "Nhat Tan")
    assert [r["location"]["description"] for r in chosen] == ["Cau Nhat Tan", "Nhat Tan (South)"]
    speed, free = here.combine_flow(chosen)
    assert speed == pytest.approx((10 * 1000 + 20 * 3000) / 4000)  # trung bình theo chiều dài
    reading = here.to_reading("Cầu Nhật Tân", chosen)
    assert reading.speed_kmh == round(speed * 3.6) and reading.travel_time_s == round(4000 / speed)
    assert reading.note == "2 đoạn, 4.0 km" and len(reading.paths) == 2


def test_here_falls_back_to_nearest_segment():
    far = here_result("Xa", 10, 20, 100, lat=21.01)
    near = here_result("Gan", 15, 20, 100, lat=21.0001)
    assert here.pick_results([far, near], 21.0, 105.8, "khong khop") == [near]


def test_here_empty_result_is_no_data():
    with pytest.raises(NoData):
        here.to_reading("A", here.pick_results([], 21.0, 105.8, "x"))


class FakeSource:
    """Nguồn giả theo giao diện FlowSource: cho thấy vòng lặp thu thập không phụ thuộc API cụ thể."""
    name = "Fake"

    def __init__(self, outcomes):
        self.outcomes = outcomes
        self.roads = {road: (21.0, 105.8) for road in outcomes}

    def fetch(self, road_name):
        outcome = self.outcomes[road_name]
        if isinstance(outcome, Exception):
            raise outcome
        return FlowReading(road_name, "fake", outcome, 40, None)


def test_one_failing_road_does_not_stop_the_others():
    readings, result = ingest.collect(FakeSource({"A": 30, "B": SourceError("HTTP 500"), "C": NoData("rỗng")}))
    assert [r.road_name for r in readings] == ["A"]
    assert (result.saved, result.failed, result.no_data) == (["A"], ["B"], ["C"])


def test_quality_check_flags_missing_and_stale_roads():
    now = datetime(2026, 12, 1, 15, 0)
    latest = {"A": now - timedelta(minutes=10), "B": now - timedelta(hours=3)}
    feeds = {"Sự cố": now - timedelta(minutes=5), "Lưới": now - timedelta(minutes=45)}
    problems = find_problems(latest, feeds, now, roads=["A", "B", "Quốc lộ 1A"])
    assert len(problems) == 3
    assert problems[0].startswith("B: không có dữ liệu mới từ 12:00 01/12 (3 giờ trước)")
    assert problems[1].startswith("Quốc lộ 1A: chưa từng có dữ liệu")
    assert problems[2] == "Lưới: không có dữ liệu mới từ 14:15 01/12 (45 phút trước)"
    assert find_problems({"A": now}, {"Sự cố": None}, now, roads=["A"]) == ["Sự cố: chưa từng có dữ liệu"]
    assert find_problems({"A": now - timedelta(minutes=25)}, {"Sự cố": now}, now, roads=["A"]) == []  # lỡ 1–2 lần


def test_logs_never_contain_api_key(monkeypatch, capsys):
    monkeypatch.setenv("TOMTOM_API_KEY", "SECRET-KEY-123")
    pipeline_log.setup()
    try:
        raise ValueError("https://api.tomtom.com/x?key=SECRET-KEY-123")
    except ValueError:
        logging.getLogger("t").exception("gọi lỗi với key=%s", "SECRET-KEY-123")
    out = capsys.readouterr().out
    assert "SECRET-KEY-123" not in out and out.count("***") >= 3


class FakeCursor:
    """Ghi lại các câu SQL; rowcount giả để kiểm tra logic đổi tên mà không cần MySQL."""
    def __init__(self, new_has_geometry):
        self.sql, self.new_has_geometry, self.rowcount = [], new_has_geometry, 0

    def execute(self, sql, params=()):
        self.sql.append((" ".join(sql.split()), params))
        self.rowcount = 7 if sql.startswith("UPDATE fact_flow") else 1

    def fetchone(self):
        return (1 if self.new_has_geometry else 0,)


def test_rename_updates_every_table():
    from pipeline.rename import rename_road
    cur = FakeCursor(new_has_geometry=False)
    assert rename_road(cur, "Cũ", "Mới") == {"fact_flow": 7, "road_geometry": 1}
    assert not any(s.startswith("DELETE") for s, _ in cur.sql)
    # Tên mới đã có hình dạng (khóa chính trùng): bỏ bản của tên cũ trước khi đổi
    cur = FakeCursor(new_has_geometry=True)
    rename_road(cur, "Cũ", "Mới")
    assert cur.sql[1] == ("DELETE FROM road_geometry WHERE road_name = %s", ("Cũ",))
    with pytest.raises(ValueError):
        rename_road(cur, "A", "A")
