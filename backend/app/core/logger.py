"""Centralized logger with automatic secret redaction (Loguru + stdlib fallback)."""

import logging
import os
import re
import sys

from backend.app.core.config import settings

_SECRET_PATTERNS = (
    re.compile(r"ENC\[fernet:[^\]]+\]"),
    re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]{8,}", re.IGNORECASE),
    re.compile(
        r"((?:api_key|api_secret|access_token|request_token|bot_token|auth_token|password|totp_secret)\s*[=:]\s*)[^\s,;]+",
        re.IGNORECASE,
    ),
)


def redact_secrets(text: str) -> str:
    """Scrub encrypted vault values, Bearer tokens, and credentials from log messages."""
    if not isinstance(text, str):
        return text
    redacted = _SECRET_PATTERNS[0].sub("[REDACTED_ENC_SECRET]", text)
    redacted = _SECRET_PATTERNS[1].sub(r"\1[REDACTED]", redacted)
    redacted = _SECRET_PATTERNS[2].sub(r"\1[REDACTED]", redacted)
    return redacted


try:
    from loguru import logger as loguru_logger
    _HAS_LOGURU = True
except ImportError:
    loguru_logger = None
    _HAS_LOGURU = False


def _loguru_patcher(record):
    record["message"] = redact_secrets(record.get("message", ""))


def setup_logger(name: str = "app"):
    os.makedirs("logs", exist_ok=True)
    if _HAS_LOGURU and loguru_logger is not None:
        loguru_logger.remove()
        loguru_logger.configure(patcher=_loguru_patcher)
        loguru_logger.add(
            sys.stdout,
            level=settings.LOG_LEVEL,
            format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan> - {message}",
            colorize=True,
        )
        loguru_logger.add(
            f"logs/{name}.log",
            level="DEBUG",
            rotation="10 MB",
            retention="7 days",
            compression="zip",
            format="{time:YYYY-MM-DD HH:mm:ss} | {level} | {name} | {message}",
        )
        return loguru_logger

    # Stdlib fallback with identical redaction
    class _RedactFilter(logging.Filter):
        def filter(self, record: logging.LogRecord) -> bool:
            record.msg = redact_secrets(record.getMessage())
            record.args = ()
            return True

    logger = logging.getLogger(name)
    logger.setLevel(getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO))
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.addFilter(_RedactFilter())
        handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"))
        logger.addHandler(handler)
    return logger


def get_logger(name: str):
    if _HAS_LOGURU and loguru_logger is not None:
        return loguru_logger.bind(name=name)
    return logging.getLogger(name)
