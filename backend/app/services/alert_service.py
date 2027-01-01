"""
Alert Service — Price, RSI, Volume and Pattern Alerts
Persisted to SQLite. Checked during position monitor loop.
Notifications via Telegram.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional

from backend.app.core.logger import get_logger
from backend.app.notifier import notifier

logger = get_logger("alerts")


@dataclass
class Alert:
    id: str
    symbol: str
    exchange: str
    condition_type: (str)  # PRICE_ABOVE, PRICE_BELOW, RSI_ABOVE, RSI_BELOW, VOLUME_SPIKE, PATTERN
    trigger_value: float
    notes: str
    is_active: bool = True
    is_triggered: bool = False
    created_at: Optional[str] = None


class AlertService:
    """In-memory alert store backed by SQLite."""

    async def create_alert(self, data: Dict) -> Dict:
        """Save a new alert to the database."""
        import uuid
        from backend.app.db.models import AsyncSessionLocal
        from sqlalchemy import text

        alert_id = str(uuid.uuid4())
        async with AsyncSessionLocal() as db:
            await db.execute(
                text(
                    """
                INSERT INTO price_alerts (
                    id, symbol, exchange, condition_type, trigger_value,
                    notes, is_active, is_triggered, created_at
                )
                VALUES (:id, :symbol, :exchange, :condition_type, :trigger_value, :notes, 1, 0, CURRENT_TIMESTAMP)
            """
                ),
                {
                    "id": alert_id,
                    "symbol": data["symbol"],
                    "exchange": data.get("exchange", "NSE"),
                    "condition_type": data["condition_type"],
                    "trigger_value": data["trigger_value"],
                    "notes": data.get("notes", ""),
                },
            )
            await db.commit()
        return {"id": alert_id, **data, "is_triggered": False, "is_active": True}

    async def get_active_alerts(self) -> List[Dict]:
        from backend.app.db.models import AsyncSessionLocal
        from sqlalchemy import text

        async with AsyncSessionLocal() as db:
            result = await db.execute(text("SELECT * FROM price_alerts WHERE is_active=1 AND is_triggered=0"))
            rows = result.mappings().all()
            return [dict(r) for r in rows]

    async def get_all_alerts(self) -> List[Dict]:
        from backend.app.db.models import AsyncSessionLocal
        from sqlalchemy import text

        async with AsyncSessionLocal() as db:
            result = await db.execute(text("SELECT * FROM price_alerts ORDER BY created_at DESC LIMIT 100"))
            rows = result.mappings().all()
            return [dict(r) for r in rows]

    async def delete_alert(self, alert_id: str) -> bool:
        from backend.app.db.models import AsyncSessionLocal
        from sqlalchemy import text

        async with AsyncSessionLocal() as db:
            await db.execute(text("DELETE FROM price_alerts WHERE id=:id"), {"id": alert_id})
            await db.commit()
        return True

    async def mark_triggered(self, alert_id: str) -> None:
        from backend.app.db.models import AsyncSessionLocal
        from sqlalchemy import text

        async with AsyncSessionLocal() as db:
            await db.execute(
                text("UPDATE price_alerts SET is_triggered=1, triggered_at=CURRENT_TIMESTAMP WHERE id=:id"),
                {"id": alert_id},
            )
            await db.commit()

    async def check_all_alerts(self, ltp_data: Dict[str, float]) -> List[Dict]:
        """
        Check all active alerts against current prices.
        Called from orchestrator's position_monitor.
        Returns list of triggered alerts.
        """
        active = await self.get_active_alerts()
        triggered = []

        for alert in active:
            sym = alert["symbol"]
            current = ltp_data.get(sym) or ltp_data.get(f"NSE:{sym}")
            if current is None:
                continue

            condition = alert["condition_type"]
            value = float(alert["trigger_value"])
            fired = False

            if condition == "PRICE_ABOVE" and current > value:
                fired = True
            elif condition == "PRICE_BELOW" and current < value:
                fired = True

            if fired:
                await self.mark_triggered(alert["id"])
                triggered.append(alert)

                # Telegram notification
                emoji = "📈" if condition == "PRICE_ABOVE" else "📉"
                msg = (
                    f"{emoji} *Alert Triggered!*\n"
                    f"Symbol: `{sym}`\n"
                    f"Condition: `{condition}` @ ₹`{value}`\n"
                    f"Current Price: ₹`{current:.2f}`\n"
                )
                if alert.get("notes"):
                    msg += f"Note: _{alert['notes']}_"
                asyncio.create_task(notifier.send_telegram(msg))

        return triggered

    async def ensure_table_exists(self):
        """Create price_alerts table if it does not exist."""
        from backend.app.db.models import AsyncSessionLocal
        from sqlalchemy import text

        async with AsyncSessionLocal() as db:
            await db.execute(
                text(
                    """
                CREATE TABLE IF NOT EXISTS price_alerts (
                    id TEXT PRIMARY KEY,
                    symbol TEXT NOT NULL,
                    exchange TEXT DEFAULT 'NSE',
                    condition_type TEXT NOT NULL,
                    trigger_value REAL NOT NULL,
                    notes TEXT,
                    is_active INTEGER DEFAULT 1,
                    is_triggered INTEGER DEFAULT 0,
                    triggered_at TIMESTAMP,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """
                )
            )
            await db.commit()


alert_service = AlertService()
