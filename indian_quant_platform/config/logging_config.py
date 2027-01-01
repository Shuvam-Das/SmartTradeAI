"""Centralized logging configuration with rotating file handler and crash hooks.

Writes structured logs to both console and `storage/platform.log` (5 MB x 5 backups)
and captures uncaught main-thread and background-thread exceptions.
"""

from __future__ import annotations

import logging
import sys
import threading
from logging.handlers import RotatingFileHandler

from indian_quant_platform.config.settings import settings

_LOGGING_INITIALIZED = False


import re as _re


class SecretRedactingFilter(logging.Filter):
    """Redacts encrypted tokens, Bearer headers, and query/body credentials from all logs."""

    _PATTERNS = (
        _re.compile(r"ENC\[fernet:[^\]]+\]"),
        _re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]{8,}", _re.IGNORECASE),
        _re.compile(r"((?:api_key|api_secret|access_token|request_token|bot_token|auth_token)\s*[=:]\s*)[^\s,;]+", _re.IGNORECASE),
    )

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
            redacted = msg
            redacted = self._PATTERNS[0].sub("[REDACTED_ENC_SECRET]", redacted)
            redacted = self._PATTERNS[1].sub(r"\1[REDACTED]", redacted)
            redacted = self._PATTERNS[2].sub(r"\1[REDACTED]", redacted)
            if redacted != msg:
                record.msg = redacted
                record.args = ()
        except Exception:
            pass
        return True


def setup_logging() -> None:
    """Initializes root logger with rotating file handler and uncaught exception hooks."""
    global _LOGGING_INITIALIZED
    if _LOGGING_INITIALIZED:
        return

    settings.log_file.parent.mkdir(parents=True, exist_ok=True)
    level = getattr(logging, settings.log_level.upper(), logging.INFO)

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    # Avoid duplicate handlers if uvicorn/pytest already attached stream handlers
    has_file_handler = any(
        isinstance(h, RotatingFileHandler) and str(getattr(h, "baseFilename", "")) == str(settings.log_file)
        for h in root_logger.handlers
    )
    if not has_file_handler:
        file_handler = RotatingFileHandler(
            filename=str(settings.log_file),
            maxBytes=5 * 1024 * 1024,  # 5 MB
            backupCount=5,
            encoding="utf-8",
        )
        file_handler.setLevel(level)
        file_handler.setFormatter(formatter)
        root_logger.addHandler(file_handler)

    if not any(isinstance(h, logging.StreamHandler) and not isinstance(h, RotatingFileHandler) for h in root_logger.handlers):
        stream_handler = logging.StreamHandler(sys.stdout)
        stream_handler.setLevel(level)
        stream_handler.setFormatter(formatter)
        root_logger.addHandler(stream_handler)

    def _handle_uncaught_exception(exc_type, exc_value, exc_traceback):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return
        root_logger.critical("Uncaught application crash", exc_info=(exc_type, exc_value, exc_traceback))

    def _handle_thread_exception(args):
        root_logger.critical(
            f"Uncaught exception in thread {getattr(args.thread, 'name', 'unknown')}",
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )

    sys.excepthook = _handle_uncaught_exception
    threading.excepthook = _handle_thread_exception
    # Route uvicorn server & access logs into platform.log as well
    file_handlers = [h for h in root_logger.handlers if isinstance(h, RotatingFileHandler)]
    if file_handlers:
        for uv_name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
            uv_logger = logging.getLogger(uv_name)
            if file_handlers[0] not in uv_logger.handlers:
                uv_logger.addHandler(file_handlers[0])

    _LOGGING_INITIALIZED = True
