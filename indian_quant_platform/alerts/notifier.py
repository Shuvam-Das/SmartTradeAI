"""Alerts and Notifications System.

Dispatches structured event alerts to:
- Real-time in-dashboard notification queue
- Persistent SQLite audit log
- Local Windows desktop toast notifications (via PowerShell / Windows API)

SAFETY: Never generates misleading profit guarantees.
"""

from __future__ import annotations

import enum
import logging
import platform
import subprocess
import threading
import requests
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from indian_quant_platform.config.settings import settings
from indian_quant_platform.data.database import DatabaseManager, get_db

logger = logging.getLogger(__name__)


class AlertSeverity(str, enum.Enum):
    INFO = "INFO"
    SUCCESS = "SUCCESS"
    WARNING = "WARNING"
    DANGER = "DANGER"


@dataclass
class AlertMessage:
    """Standardized alert data model."""
    id: str
    timestamp: datetime
    title: str
    message: str
    severity: AlertSeverity
    category: str  # 'SIGNAL', 'TRADE', 'RISK', 'SYSTEM'
    metadata: Dict[str, Any] = field(default_factory=dict)


class AlertManager:
    """Manages notifications across dashboard, database, and local desktop."""

    _instance: Optional[AlertManager] = None

    def __new__(cls, db: Optional[DatabaseManager] = None) -> AlertManager:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self, db: Optional[DatabaseManager] = None) -> None:
        if self._initialized:
            return
        self.db = db or get_db()
        self._recent_alerts: List[AlertMessage] = []
        self._max_recent = 100
        self._dedup_cache: Dict[str, datetime] = {}
        self._initialized = True

    def notify(
        self,
        title: str,
        message: str,
        severity: AlertSeverity = AlertSeverity.INFO,
        category: str = "SYSTEM",
        metadata: Optional[Dict[str, Any]] = None,
        desktop_toast: bool = False,
        dedup_key: Optional[str] = None,
        cooldown_minutes: int = 60,
    ) -> Optional[AlertMessage]:
        """Emits an alert and broadcasts to all active channels."""
        import uuid
        now = datetime.now()
        if dedup_key:
            last_sent = self._dedup_cache.get(dedup_key)
            if last_sent and (now - last_sent) < timedelta(minutes=cooldown_minutes):
                return None
            self._dedup_cache[dedup_key] = now

        alert_id = str(uuid.uuid4())[:8]

        alert = AlertMessage(
            id=alert_id,
            timestamp=now,
            title=title,
            message=message,
            severity=severity,
            category=category,
            metadata=metadata or {},
        )

        self._recent_alerts.insert(0, alert)
        if len(self._recent_alerts) > self._max_recent:
            self._recent_alerts.pop()

        # Log into system audit trail
        self.db.log_system_event(
            level=severity.value,
            module=f"Alert:{category}",
            message=f"[{title}] {message}",
            details=metadata,
        )

        # Trigger Windows Desktop Notification if on Windows and requested
        if desktop_toast and platform.system() == "Windows":
            self._send_windows_toast(title, message)

        # Dispatch to private Telegram bot if configured
        if desktop_toast and settings.telegram_bot_token and settings.telegram_chat_id:
            threading.Thread(
                target=self._send_telegram_alert,
                args=(title, message, severity.value),
                daemon=True,
            ).start()

        return alert

    def _send_windows_toast(self, title: str, message: str) -> None:
        """Sends native Windows 10/11 toast notification using PowerShell."""
        try:
            clean_title = title.replace('"', '`"')
            clean_msg = message.replace('"', '`"')
            ps_cmd = f"""
            [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;
            $template = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02);
            $textNodes = $template.GetElementsByTagName('text');
            $textNodes.Item(0).AppendChild($template.CreateTextNode('{clean_title}')) > $null;
            $textNodes.Item(1).AppendChild($template.CreateTextNode('{clean_msg}')) > $null;
            $toast = [Windows.UI.Notifications.ToastNotification]::new($template);
            [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('Indian Quant Platform').Show($toast);
            """
            subprocess.Popen(["powershell", "-NoProfile", "-Command", ps_cmd], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as e:
            logger.debug(f"Failed to dispatch Windows toast: {e}")


    def _send_telegram_alert(self, title: str, message: str, severity: str = "INFO") -> bool:
        """Sends a private Telegram message via Bot API (non-blocking)."""
        token = settings.telegram_bot_token
        chat_id = settings.telegram_chat_id
        if not token or not chat_id:
            return False
        try:
            url = f"https://api.telegram.org/bot{token}/sendMessage"
            text = f"[{severity}] {title}\n{message}"
            resp = requests.post(url, json={"chat_id": chat_id, "text": text}, timeout=5)
            return resp.status_code == 200
        except Exception as e:
            logger.debug(f"Telegram alert skipped: {e}")
            return False

    def get_recent_alerts(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Returns alerts formatted for web dashboard consumption."""
        res: List[Dict[str, Any]] = []
        for a in self._recent_alerts[:limit]:
            res.append({
                "id": a.id,
                "timestamp": a.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
                "title": a.title,
                "message": a.message,
                "severity": a.severity.value,
                "category": a.category,
                "metadata": a.metadata,
            })
        return res
