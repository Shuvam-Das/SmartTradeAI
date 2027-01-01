"""
Earnings Calendar Service
Fetches NSE earnings/result dates from yfinance and NSEINDIA.
Used to filter out stocks with upcoming earnings that might cause gaps.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional
import pandas as pd

from backend.app.core.logger import get_logger

logger = get_logger("earnings")


class EarningsCalendar:
    def __init__(self):
        self._cache: Dict[str, dict] = {}
        self._cache_date: Optional[date] = None

    async def get_upcoming_earnings(
        self,
        symbols: Optional[List[str]] = None,
        days_ahead: int = 7,
    ) -> List[Dict]:
        """
        Fetch upcoming earnings/result dates for given symbols.
        Uses yfinance as primary source.
        """
        if symbols is None:
            from backend.app.core.config import settings

            symbols = settings.watchlist_symbols

        results: List[Dict] = []
        cutoff = date.today() + timedelta(days=days_ahead)

        for sym in symbols[:30]:  # rate-limit
            try:
                data = await asyncio.to_thread(self._fetch_calendar, sym)
                if data and data.get("earnings_date"):
                    ed = data["earnings_date"]
                    if isinstance(ed, str):
                        ed = date.fromisoformat(ed[:10])
                    if date.today() <= ed <= cutoff:
                        results.append(
                            {
                                "symbol": sym,
                                "earnings_date": str(ed),
                                "eps_estimate": data.get("eps_estimate"),
                                "days_away": (ed - date.today()).days,
                            }
                        )
            except Exception as e:
                logger.debug("Earnings fetch failed for %s: %s", sym, e)

        results.sort(key=lambda x: x.get("days_away", 99))
        return results

    def _fetch_calendar(self, symbol: str) -> Optional[Dict]:
        """Fetch earnings calendar from yfinance (blocking)."""
        try:
            import yfinance as yf

            ticker = yf.Ticker(f"{symbol}.NS")
            cal = ticker.calendar
            if cal is None or cal.empty:
                return None

            # Handle both dict and DataFrame responses from yfinance
            if isinstance(cal, pd.DataFrame):
                row = cal.iloc[0] if len(cal) > 0 else None
                if row is None:
                    return None
                earnings_date = row.get("Earnings Date") or row.get("earnings_date")
            elif isinstance(cal, dict):
                earnings_date = (
                    cal.get("Earnings Date")
                    or cal.get("earningsDate")
                    or (cal.get("earnings", {}) or {}).get("earningsDate")
                )
            else:
                return None

            if earnings_date is None:
                return None

            # Handle list/scalar
            if isinstance(earnings_date, list):
                earnings_date = earnings_date[0] if earnings_date else None
            if earnings_date is None:
                return None

            # Convert to date
            if hasattr(earnings_date, "date"):
                earnings_date = earnings_date.date()
            elif isinstance(earnings_date, str):
                earnings_date = date.fromisoformat(earnings_date[:10])

            return {"earnings_date": str(earnings_date)}
        except Exception:
            return None

    async def is_earnings_safe(self, symbol: str, lookahead_days: int = 3) -> Dict:
        """
        Check if it is safe to initiate a new position in this symbol.
        Returns: safe=True if no earnings within `lookahead_days` days.
        """
        upcoming = await self.get_upcoming_earnings([symbol], days_ahead=lookahead_days)
        has_earnings = any(u["symbol"] == symbol for u in upcoming)
        return {
            "symbol": symbol,
            "safe_to_trade": not has_earnings,
            "warning": (f"Earnings in {upcoming[0]['days_away']} days" if has_earnings else None),
        }


earnings_calendar = EarningsCalendar()
