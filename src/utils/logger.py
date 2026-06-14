"""
M3: Logging System - loguru-based JSON structured logger with daily rotation.
"""
from __future__ import annotations
import sys
from pathlib import Path

from loguru import logger as _loguru_logger


LOG_DIR = Path(__file__).resolve().parent.parent.parent / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

_LOG_FORMAT = (
    "{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <7} | "
    "{name}:{function}:{line} | {message}"
)

# Remove default handler
_loguru_logger.remove()

# Console handler (colored, for dev)
_loguru_logger.add(
    sys.stderr,
    format=_LOG_FORMAT,
    level="INFO",
    colorize=True,
)

# File handler (JSON structured, for production) — tolerate permission errors
try:
    _loguru_logger.add(
        LOG_DIR / "app_{time:YYYY-MM-DD}.json",
        format=_LOG_FORMAT + " | {extra}",
        rotation="00:00",
        retention="30 days",
        level="TRACE",
        serialize=True,
        compression=None,
        encoding="utf-8",
    )
except PermissionError:
    # Sandbox or restricted environment — file logging unavailable, console only
    pass

logger = _loguru_logger
