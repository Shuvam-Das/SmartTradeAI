"""
Notification Service
Handles multi-channel alerts: Telegram, Logs, and potentially Discord.
"""

import asyncio
import logging
from typing import Optional
import httpx
from backend.app.core.config import settings
from backend.app.core.logger import get_logger

logger = get_logger("notifier")


class Notifier:
    """
    Resilient notification service.
    Sends alerts via Telegram and local logs.
    Ensures that a failed notification does not crash the trading loop.
    """

    def __init__(self):
        self.telegram_token = settings.TELEGRAM_BOT_TOKEN if hasattr(settings, "TELEGRAM_BOT_TOKEN") else None
        self.telegram_chat_id = settings.TELEGRAM_CHAT_ID if hasattr(settings, "TELEGRAM_CHAT_ID") else None
        self.is_enabled = bool(self.telegram_token and self.telegram_chat_id)

    async def send_telegram(self, message: str):
        """Send a message via Telegram bot."""
        # Always log to local console first
        logger.info(f"NOTIFY: {message}")

        if not self.is_enabled:
            return

        try:
            url = f"https://api.telegram.org/bot{self.telegram_token}/sendMessage"
            payload = {
                "chat_id": self.telegram_chat_id,
                "text": message,
                "parse_mode": "Markdown",
            }
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(url, json=payload)
                if response.status_code != 200:
                    logger.warning(f"Telegram failed ({response.status_code}): {response.text}")
        except Exception as e:
            logger.debug(f"Telegram alert error (non-fatal): {e}")

    async def send_error(self, error_msg: str):
        """Send an urgent error alert."""
        await self.send_telegram(f"[ALERT] *CRITICAL ERROR*\n{error_msg}")

    async def send_trade(self, trade_details: str):
        """Send a trade execution alert."""
        await self.send_telegram(f"[OK] *TRADE EXECUTED*\n{trade_details}")


# Singleton instance
notifier = Notifier()
