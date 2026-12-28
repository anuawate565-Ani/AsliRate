"""Privacy-safe JSON-lines rotating logging setup (§15.4)."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from asli_rate.config import DEFAULT_LOG_PATH

_ALLOWED_FIELDS = (
    "event",
    "request_id",
    "offer_id",
    "status",
    "reason_code",
    "duration_ms",
    "mode",
    "engine_version",
    "apr_convention",
    "gemini_key_present",
    "dropped_key_count",
    "error_code",
    "exc_type",
)


class _JsonLineFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key in _ALLOWED_FIELDS:
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


def configure_logging(log_path: str | None = None) -> logging.Logger:
    logger = logging.getLogger("asli_rate")
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    logger.propagate = False

    path = Path(log_path or DEFAULT_LOG_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    file_handler = RotatingFileHandler(
        path,
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(_JsonLineFormatter())
    logger.addHandler(file_handler)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.WARNING)
    console_handler.setFormatter(_JsonLineFormatter())
    logger.addHandler(console_handler)
    return logger
