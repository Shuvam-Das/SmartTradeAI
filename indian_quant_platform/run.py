"""Single-command launcher for India Quant Lab.

Usage (from parent directory):
    .venv\\Scripts\\python.exe -m indian_quant_platform.run

Handles path setup, .env loading, browser launch, logging, and clean Ctrl+C shutdown.
"""

from __future__ import annotations

import logging
import sys
import threading
import time
import webbrowser
from pathlib import Path

# Ensure parent directory is on sys.path
PACKAGE_DIR = Path(__file__).resolve().parent
ROOT_DIR = PACKAGE_DIR.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import uvicorn
from indian_quant_platform.config.logging_config import setup_logging
from indian_quant_platform.config.settings import settings

setup_logging()
logger = logging.getLogger("indian_quant_platform.launcher")


def _open_browser_when_ready(url: str) -> None:
    time.sleep(1.5)
    try:
        webbrowser.open(url)
    except Exception:
        pass


def main() -> None:
    import os
    from indian_quant_platform.config.tls_cert import ensure_local_tls_cert

    use_https = os.getenv("ENABLE_HTTPS", "true").strip().lower() in ("1", "true", "yes", "on")
    ssl_kwargs = {}
    scheme = "http"
    if use_https:
        custom_cert = os.getenv("SSL_CERTFILE", "").strip()
        custom_key = os.getenv("SSL_KEYFILE", "").strip()
        if custom_cert and custom_key:
            cert_path, key_path = Path(custom_cert), Path(custom_key)
        else:
            cert_path, key_path = ensure_local_tls_cert()
        ssl_kwargs = {"ssl_certfile": str(cert_path), "ssl_keyfile": str(key_path)}
        scheme = "https"

    url = f"{scheme}://{settings.host}:{settings.port}"
    logger.info(f"Starting {settings.app_name} at {url} (Press Ctrl+C to stop cleanly)")
    threading.Thread(target=_open_browser_when_ready, args=(url,), daemon=True).start()
    try:
        uvicorn.run(
            "indian_quant_platform.web.api:app",
            host=settings.host,
            port=settings.port,
            log_level=settings.log_level.lower(),
            **ssl_kwargs,
        )
    except KeyboardInterrupt:
        logger.info("Shutdown requested by user (Ctrl+C). Exiting cleanly.")
    except Exception as e:
        logger.critical(f"Server crashed during startup/runtime: {e}", exc_info=True)
        raise


if __name__ == "__main__":
    main()
