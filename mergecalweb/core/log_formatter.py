import logging
from typing import Any

from pythonjsonlogger.json import JsonFormatter


class RailwayJsonFormatter(JsonFormatter):
    """Adds the `level` field Railway reads to set each line's severity."""

    def add_fields(
        self,
        log_data: dict[str, Any],
        record: logging.LogRecord,
        message_dict: dict[str, Any],
    ) -> None:
        super().add_fields(log_data, record, message_dict)
        if record.levelno >= logging.ERROR:
            log_data["level"] = "error"
        elif record.levelno >= logging.WARNING:
            log_data["level"] = "warn"
        elif record.levelno >= logging.INFO:
            log_data["level"] = "info"
        else:
            log_data["level"] = "debug"
