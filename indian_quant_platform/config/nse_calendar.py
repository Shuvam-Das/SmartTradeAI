"""NSE (National Stock Exchange of India) Trading Calendar & Market Hours.

Handles IST timezone, trading sessions, pre-market, regular market hours (09:15 - 15:30 IST),
weekends, and official NSE holidays.
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Dict, Set
import pytz

IST = pytz.timezone("Asia/Kolkata")

# Standard NSE Market Session Timings (IST)
PRE_MARKET_OPEN = time(9, 0)
PRE_MARKET_CLOSE = time(9, 8)
REGULAR_MARKET_OPEN = time(9, 15)
REGULAR_MARKET_CLOSE = time(15, 30)
POST_MARKET_CLOSE = time(16, 0)

# Official NSE Holidays (Sample covering recent and current years)
NSE_HOLIDAYS: Set[date] = {
    # 2025
    date(2025, 1, 26),  # Republic Day
    date(2025, 2, 26),  # Mahashivratri
    date(2025, 3, 14),  # Holi
    date(2025, 3, 31),  # Id-Ul-Fitr
    date(2025, 4, 10),  # Mahavir Jayanti
    date(2025, 4, 14),  # Dr. Baba Saheb Ambedkar Jayanti
    date(2025, 4, 18),  # Good Friday
    date(2025, 5, 1),   # Maharashtra Day
    date(2025, 8, 15),  # Independence Day
    date(2025, 8, 27),  # Ganesh Chaturthi
    date(2025, 10, 2),  # Mahatma Gandhi Jayanti
    date(2025, 10, 21), # Dussehra
    date(2025, 11, 1),  # Diwali Laxmi Pujan
    date(2025, 11, 5),  # Prakash Gurpurb Sri Guru Nanak Dev
    date(2025, 12, 25), # Christmas
    # 2026
    date(2026, 1, 26),  # Republic Day
    date(2026, 2, 16),  # Mahashivratri
    date(2026, 3, 3),   # Holi
    date(2026, 3, 20),  # Id-Ul-Fitr
    date(2026, 4, 3),   # Good Friday
    date(2026, 4, 14),  # Dr. Baba Saheb Ambedkar Jayanti
    date(2026, 5, 1),   # Maharashtra Day
    date(2026, 8, 15),  # Independence Day
    date(2026, 10, 2),  # Mahatma Gandhi Jayanti
    date(2026, 10, 20), # Dussehra
    date(2026, 11, 8),  # Diwali Laxmi Pujan
    date(2026, 11, 24), # Guru Nanak Jayanti
    date(2026, 12, 25), # Christmas
}


def get_current_ist_time() -> datetime:
    """Returns current localized timestamp in Asia/Kolkata."""
    return datetime.now(IST)


def is_trading_day(dt: date | None = None) -> bool:
    """Checks if the given date is a valid NSE trading day (Monday-Friday, not a holiday)."""
    if dt is None:
        dt = get_current_ist_time().date()
    # Monday is 0, Sunday is 6
    if dt.weekday() >= 5:
        return False
    if dt in NSE_HOLIDAYS:
        return False
    return True


def is_market_open(dt: datetime | None = None) -> bool:
    """Checks if NSE is currently open for regular trading (09:15 - 15:30 IST on trading days)."""
    if dt is None:
        dt = get_current_ist_time()
    else:
        if dt.tzinfo is None:
            dt = IST.localize(dt)
        else:
            dt = dt.astimezone(IST)

    if not is_trading_day(dt.date()):
        return False

    current_t = dt.time()
    return REGULAR_MARKET_OPEN <= current_t <= REGULAR_MARKET_CLOSE


def get_market_session_status(dt: datetime | None = None) -> Dict[str, str | bool]:
    from indian_quant_platform.config.settings import settings
    if settings.market_region == "GLOBAL":
        now_ist = get_current_ist_time()
        return {
            "status": "OPEN",
            "is_open": True,
            "session": "Global 24/7 Research Session",
            "ist_time": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
            "next_open": "Always Open",
        }
    if settings.market_region == "US":
        ny_tz = pytz.timezone("America/New_York")
        ny_now = datetime.now(ny_tz)
        is_wkday = ny_now.weekday() < 5
        us_open = is_wkday and (time(9, 30) <= ny_now.time() <= time(16, 0))
        return {
            "status": "OPEN" if us_open else "CLOSED",
            "is_open": us_open,
            "session": "US Regular Session (09:30-16:00 ET)" if us_open else "US Market Closed",
            "ist_time": ny_now.strftime("%Y-%m-%d %H:%M:%S ET"),
            "next_open": "Next weekday 09:30 ET",
        }
    """Returns detailed session status including phase, next event, and trading day flag."""
    if dt is None:
        dt = get_current_ist_time()
    else:
        if dt.tzinfo is None:
            dt = IST.localize(dt)
        else:
            dt = dt.astimezone(IST)

    is_trade_day = is_trading_day(dt.date())
    curr_t = dt.time()

    if not is_trade_day:
        reason = "Weekend" if dt.weekday() >= 5 else "NSE Holiday"
        return {
            "status": "CLOSED",
            "is_open": False,
            "session": reason,
            "ist_time": dt.strftime("%Y-%m-%d %H:%M:%S IST"),
            "next_open": "Next trading day at 09:15 IST",
        }

    if curr_t < PRE_MARKET_OPEN:
        return {
            "status": "PRE_MARKET_WAIT",
            "is_open": False,
            "session": "Before Market Hours",
            "ist_time": dt.strftime("%Y-%m-%d %H:%M:%S IST"),
            "next_open": "Pre-market starts at 09:00 IST",
        }
    elif PRE_MARKET_OPEN <= curr_t < REGULAR_MARKET_OPEN:
        return {
            "status": "PRE_MARKET",
            "is_open": False,
            "session": "Pre-Market Discovery (09:00 - 09:15)",
            "ist_time": dt.strftime("%Y-%m-%d %H:%M:%S IST"),
            "next_open": "Regular session opens at 09:15 IST",
        }
    elif REGULAR_MARKET_OPEN <= curr_t <= REGULAR_MARKET_CLOSE:
        return {
            "status": "OPEN",
            "is_open": True,
            "session": "Regular Market Session",
            "ist_time": dt.strftime("%Y-%m-%d %H:%M:%S IST"),
            "next_open": f"Session closes at {REGULAR_MARKET_CLOSE.strftime('%H:%M')} IST",
        }
    elif REGULAR_MARKET_CLOSE < curr_t <= POST_MARKET_CLOSE:
        return {
            "status": "POST_MARKET",
            "is_open": False,
            "session": "Post-Market Closing Session",
            "ist_time": dt.strftime("%Y-%m-%d %H:%M:%S IST"),
            "next_open": "Next trading day at 09:15 IST",
        }
    else:
        return {
            "status": "CLOSED",
            "is_open": False,
            "session": "Market Closed",
            "ist_time": dt.strftime("%Y-%m-%d %H:%M:%S IST"),
            "next_open": "Next trading day at 09:15 IST",
        }
