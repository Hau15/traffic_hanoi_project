"""python -m pipeline <job>: xem danh sách job trong pipeline/__init__.py."""
import argparse
import logging
import sys

from pipeline import log as pipeline_log


def main(argv=None):
    jobs = {
        "tomtom-flow": lambda: _flow("tomtom"),
        "here-flow": lambda: _flow("here"),
        "tomtom-tiles": _tiles,
        "incidents": _incidents,
        "transform": _transform,
        "marts": _marts,
        "report": lambda: _report(args.names),
        "quality": _quality,
        "cleanup": _cleanup,
        "weather": _weather,
        "rename-road": lambda: _rename(args.names),
    }
    parser = argparse.ArgumentParser(prog="python -m pipeline", description="Pipeline giao thông Hà Nội")
    parser.add_argument("job", choices=jobs)
    parser.add_argument("names", nargs="*", help='rename-road: "Tên cũ" "Tên mới"; report: [YYYY-MM-DD | all]')
    args = parser.parse_args(argv)
    allowed = {"rename-road": {2}, "report": {0, 1}}.get(args.job, {0})
    if len(args.names) not in allowed:
        parser.error('rename-road cần đúng 2 tên: "Tên cũ" "Tên mới"; report nhận tối đa 1 tham số '
                     '(YYYY-MM-DD hoặc all); các job khác không nhận thêm tham số')
    pipeline_log.setup()
    try:
        jobs[args.job]()
    except Exception:  # kèm traceback (đã che key); Airflow thấy mã thoát 1 là task lỗi
        logging.getLogger("pipeline").exception("Job %s lỗi", args.job)
        return 1
    return 0


# Import trong hàm: job nào cần key nào thì mới đọc key đó (vd. chạy transform không cần HERE_API_KEY)
def _flow(name):
    from pipeline.ingest import run_flow_ingest
    from pipeline.sources.here import HereFlowSource
    from pipeline.sources.tomtom import TomTomFlowSource
    run_flow_ingest(TomTomFlowSource() if name == "tomtom" else HereFlowSource())


def _tiles():
    from pipeline.ingest import run_cell_ingest
    from pipeline.sources.tomtom_tiles import TomTomTileSource
    run_cell_ingest(TomTomTileSource())


def _incidents():
    from pipeline.ingest import run_incident_ingest
    run_incident_ingest()


def _transform():
    from pipeline.transform import run_transform
    run_transform()


def _marts():
    from pipeline.marts import run_marts
    run_marts()


def _report(names):
    from pipeline.report import run_report
    run_report(names[0] if names else None)


def _quality():
    from pipeline.quality import run_quality_check
    run_quality_check()


def _cleanup():
    from pipeline.cleanup import run_cleanup
    run_cleanup()


def _weather():
    from pipeline.weather import run_weather
    run_weather()


def _rename(names):
    from pipeline.rename import run_rename
    run_rename(*names)


if __name__ == "__main__":
    sys.exit(main())
