"""System Watchdog, Business-Hours Keep-Awake & Sleep-Gap Detector.

Ensures the local Windows 10/11 workstation:
1. Stays awake on priority ONLY during Indian market/business hours (08:45–15:45 IST
   on NSE trading days) via Windows `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)`
   and `ABOVE_NORMAL_PRIORITY_CLASS`.
2. Releases the wake lock automatically outside business hours (evenings, weekends, NSE holidays)
   so the PC can sleep normally.
3. Detects if the PC ever slept, hibernated, or froze while the user was away (wall-clock gap > 90s),
   logs the exact outage window, and fires an immediate Dashboard + Telegram warning.
"""

from __future__ import annotations

import ctypes
import logging
import os
import sys
import threading
import time
from datetime import datetime, time as dt_time
from typing import Any, Dict, List, Optional

from indian_quant_platform.alerts.notifier import AlertManager, AlertSeverity
from indian_quant_platform.config.nse_calendar import IST, get_current_ist_time, is_trading_day

logger = logging.getLogger(__name__)

# Windows API constants
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ABOVE_NORMAL_PRIORITY_CLASS = 0x00008000
NORMAL_PRIORITY_CLASS = 0x00000020

BUSINESS_START = dt_time(8, 45)
BUSINESS_END = dt_time(15, 45)


def get_active_business_window_label() -> str:
    from indian_quant_platform.config.settings import settings
    has_mcx = any(str(s).upper().startswith("MCX:") for s in settings.watchlist) or os.getenv("KEEP_AWAKE_MCX", "false").lower() in ("1", "true", "yes")
    if settings.market_region in ("US", "GLOBAL"):
        return "08:45 - 23:55 IST (India + Global Exchanges)"
    if has_mcx:
        return "08:45 - 23:35 IST (NSE/BSE/NFO/BFO/CDS + MCX)"
    return "08:45 - 15:45 IST (NSE/BSE/NFO/BFO/CDS Trading Days)"


def is_business_hours(ist_dt: Optional[datetime] = None) -> bool:
    """Returns True during active exchange business hours (NSE/BSE/NFO/BFO/CDS, plus MCX/Global if configured)."""
    from indian_quant_platform.config.settings import settings
    now_ist = ist_dt or get_current_ist_time()
    if now_ist.tzinfo is None:
        now_ist = IST.localize(now_ist)
    if not is_trading_day(now_ist):
        return False
    t = now_ist.time()
    has_mcx = any(str(s).upper().startswith("MCX:") for s in settings.watchlist) or os.getenv("KEEP_AWAKE_MCX", "false").lower() in ("1", "true", "yes")
    if settings.market_region in ("US", "GLOBAL"):
        return BUSINESS_START <= t <= dt_time(23, 55)
    if has_mcx:
        return BUSINESS_START <= t <= dt_time(23, 35)
    return BUSINESS_START <= t <= BUSINESS_END


class SystemWatchdog:
    """Monitors process liveness, detects sleep/freeze gaps, and enforces business-hours keep-awake."""

    def __init__(
        self,
        alert_manager: Optional[AlertManager] = None,
        heartbeat_interval_sec: int = 30,
        gap_threshold_sec: int = 90,
    ) -> None:
        self.alert_manager = alert_manager or AlertManager()
        self.heartbeat_interval_sec = max(5, heartbeat_interval_sec)
        self.gap_threshold_sec = max(self.heartbeat_interval_sec + 15, gap_threshold_sec)
        self.keep_awake_enabled = os.getenv("KEEP_AWAKE_BUSINESS_HOURS", "true").strip().lower() in ("1", "true", "yes", "on")
        self.telegram_heartbeat_minutes = int(os.getenv("TELEGRAM_HEARTBEAT_MINUTES", "0") or "0")

        self._started_at_wall = time.time()
        self._last_wall = self._started_at_wall
        self._last_heartbeat_ist: datetime = get_current_ist_time()
        self._last_tg_heartbeat_wall = self._started_at_wall

        self.keep_awake_active = False
        self.process_priority = "NORMAL"
        self.sleep_gaps: List[Dict[str, Any]] = []

        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    def _apply_windows_power_state(self, active: bool) -> None:
        """Applies or releases Windows sleep prevention and process priority."""
        self.keep_awake_active = active
        self.process_priority = "ABOVE_NORMAL" if active else "NORMAL"
        if sys.platform != "win32":
            return
        try:
            kernel32 = ctypes.windll.kernel32
            flags = (ES_CONTINUOUS | ES_SYSTEM_REQUIRED) if active else ES_CONTINUOUS
            kernel32.SetThreadExecutionState(flags)
            prio = ABOVE_NORMAL_PRIORITY_CLASS if active else NORMAL_PRIORITY_CLASS
            kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), prio)
        except Exception as e:
            logger.debug(f"Windows power/priority state update skipped: {e}")

    def tick(self, now_wall: Optional[float] = None, now_ist: Optional[datetime] = None) -> Dict[str, Any]:
        """Executes one watchdog check: updates keep-awake state and checks for sleep/freeze gaps."""
        with self._lock:
            cur_wall = now_wall if now_wall is not None else time.time()
            cur_ist = now_ist or get_current_ist_time()
            elapsed = cur_wall - self._last_wall
            biz_active = is_business_hours(cur_ist)

            want_awake = bool(self.keep_awake_enabled and biz_active)
            if want_awake != self.keep_awake_active:
                self._apply_windows_power_state(want_awake)
                logger.info(
                    f"Business-hours power policy updated: keep_awake={want_awake}, priority={self.process_priority}"
                )

            gap_detected = False
            if elapsed > self.gap_threshold_sec:
                gap_detected = True
                slept_ist = datetime.fromtimestamp(self._last_wall, tz=IST)
                gap_info = {
                    "slept_at_ist": slept_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
                    "woke_at_ist": cur_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
                    "gap_seconds": round(elapsed, 1),
                    "during_business_hours": biz_active,
                }
                self.sleep_gaps.append(gap_info)
                if len(self.sleep_gaps) > 50:
                    self.sleep_gaps = self.sleep_gaps[-50:]
                logger.warning(f"SYSTEM SLEEP / FREEZE GAP DETECTED: {gap_info}")
                self.alert_manager.notify(
                    "System Sleep / Freeze Detected",
                    f"PC paused/slept for {round(elapsed / 60.0, 1)} min ({gap_info['slept_at_ist']} -> {gap_info['woke_at_ist']}).",
                    AlertSeverity.WARNING,
                    "SYSTEM",
                )

            # Optional periodic Telegram alive heartbeat during business hours
            if (
                self.telegram_heartbeat_minutes > 0
                and biz_active
                and (cur_wall - self._last_tg_heartbeat_wall) >= (self.telegram_heartbeat_minutes * 60)
            ):
                self._last_tg_heartbeat_wall = cur_wall
                self.alert_manager.notify(
                    "QuantPulse Alive Heartbeat",
                    f"System ALIVE & monitoring market ({cur_ist.strftime('%H:%M IST')}). Sleep gaps today: {len(self.sleep_gaps)}.",
                    AlertSeverity.INFO,
                    "SYSTEM",
                )

            self._last_wall = cur_wall
            self._last_heartbeat_ist = cur_ist
            return {
                "gap_detected": gap_detected,
                "business_hours_active": biz_active,
                "keep_awake_active": self.keep_awake_active,
                "process_priority": self.process_priority,
            }

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self.tick()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="SystemWatchdogThread")
        self._thread.start()
        logger.info("SystemWatchdog started (business-hours keep-awake + sleep-gap detector).")

    def stop(self) -> None:
        self._running = False
        self._apply_windows_power_state(False)
        logger.info("SystemWatchdog stopped and Windows wake lock released.")

    def _loop(self) -> None:
        while self._running:
            time.sleep(self.heartbeat_interval_sec)
            if not self._running:
                break
            try:
                self.tick()
            except Exception as e:
                logger.debug(f"Watchdog tick error: {e}")

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            now_ist = get_current_ist_time()
            biz_active = is_business_hours(now_ist)
            return {
                "status": "ALIVE",
                "business_hours_active": biz_active,
                "business_window_ist": get_active_business_window_label(),
                "keep_awake_enabled": self.keep_awake_enabled,
                "keep_awake_active": self.keep_awake_active,
                "process_priority": self.process_priority,
                "last_heartbeat_ist": self._last_heartbeat_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
                "uptime_seconds": round(time.time() - self._started_at_wall, 1),
                "sleep_gaps_detected": len(self.sleep_gaps),
                "recent_gaps": list(reversed(self.sleep_gaps[-10:])),
            }
