"""Ghi log bằng module logging; mọi dòng log (kể cả traceback) đều được che API key (config.redact)."""
import logging
import sys

from config import redact


class RedactingFormatter(logging.Formatter):
    def format(self, record):
        return redact(super().format(record))


def setup(level=logging.INFO):
    handler = logging.StreamHandler(sys.stdout)  # Airflow hiển thị stdout trong log của task
    handler.setFormatter(RedactingFormatter("%(asctime)s %(levelname)-7s [%(name)s] %(message)s", "%H:%M:%S"))
    logging.basicConfig(level=level, handlers=[handler], force=True)
    # urllib3 ghi URL đầy đủ (có key) ở mức DEBUG; giữ ở WARNING cho chắc
    logging.getLogger("urllib3").setLevel(logging.WARNING)
