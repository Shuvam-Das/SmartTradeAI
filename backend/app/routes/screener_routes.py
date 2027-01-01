"""Screener routes — NSE market scanner with multiple filters."""

from typing import List, Optional
from fastapi import APIRouter, Depends, Query
from backend.app.routes.auth_routes import get_current_user
from backend.app.services.screener import screener
from backend.app.services.candlestick_patterns import (
    detect_patterns,
    get_pattern_description,
)
from backend.app.core.logger import get_logger

router = APIRouter()
logger = get_logger("screener_routes")

VALID_FILTERS = [
    "rsi_oversold",
    "rsi_overbought",
    "volume_spike",
    "macd_bullish",
    "macd_bearish",
    "bb_squeeze",
    "uptrend",
    "downtrend",
    "gainers",
    "losers",
    "big_movers",
    "near_52w_high",
    "near_52w_low",
]


@router.get("/scan")
async def scan_market(
    filters: List[str] = Query(default=None, description=f"Filter from: {VALID_FILTERS}"),
    top_n: int = Query(default=30, le=100),
    user=Depends(get_current_user),
):
    """
    Scan Nifty500 universe. Returns top_n opportunities sorted by momentum score.
    This may take 10-30 seconds on first call (fetches historical data).
    """
    active_filters = filters or []
    invalid = [f for f in active_filters if f not in VALID_FILTERS]
    if invalid:
        return {"error": f"Invalid filters: {invalid}", "valid_filters": VALID_FILTERS}

    results = await screener.run_full_scan(filters=active_filters or None, top_n=top_n)
    return {
        "count": len(results),
        "filters_applied": active_filters,
        "results": [r.to_dict() for r in results],
        "top_buys": [r.to_dict() for r in results if r.action == "BUY"][:5],
        "top_sells": [r.to_dict() for r in results if r.action == "SELL"][:5],
    }


@router.get("/filters")
async def list_filters():
    """Available screener filters."""
    return {
        "filters": VALID_FILTERS,
        "presets": {
            "momentum": ["uptrend", "macd_bullish", "volume_spike"],
            "oversold": ["rsi_oversold", "near_52w_low", "bb_squeeze"],
            "overbought": ["rsi_overbought", "near_52w_high"],
            "reversal": ["rsi_oversold", "macd_bullish"],
            "breakout": ["near_52w_high", "volume_spike", "uptrend"],
        },
    }


@router.get("/patterns/{exchange}/{symbol}")
async def detect_symbol_patterns(exchange: str, symbol: str, user=Depends(get_current_user)):
    """Detect candlestick patterns on a specific symbol (last 30 days)."""
    from backend.app.services.zerodha_service import zerodha_service
    from datetime import date, timedelta
    import pandas as pd

    token = zerodha_service.get_instrument_token(symbol, exchange)
    if not token:
        return {"symbol": symbol, "patterns": [], "error": "Symbol not found"}

    to = date.today().strftime("%Y-%m-%d")
    from_ = (date.today() - timedelta(days=30)).strftime("%Y-%m-%d")
    raw = zerodha_service.get_historical_data(token, from_, to, "day")
    if not raw:
        return {"symbol": symbol, "patterns": []}

    df = pd.DataFrame(raw)
    patterns = detect_patterns(df)

    return {
        "symbol": symbol,
        "exchange": exchange,
        "patterns": patterns,
        "details": [{"pattern": p, **get_pattern_description(p)} for p in patterns],
    }


@router.get("/movers")
async def top_movers(user=Depends(get_current_user)):
    """Top gainers and losers from watchlist right now."""
    from backend.app.services.zerodha_service import zerodha_service
    from backend.app.core.config import settings

    symbols = [f"NSE:{s}" for s in settings.watchlist_symbols]
    try:
        ltp = zerodha_service.get_ltp(symbols) or {}
        ohlc = zerodha_service.get_ohlc(symbols) or {}
    except Exception:
        return {"gainers": [], "losers": [], "note": "Kite not connected — connect Zerodha or use QuantPulse Lab scanner."}

    movers = []
    for sym in settings.watchlist_symbols:
        key = f"NSE:{sym}"
        price = float((ltp.get(key) or {}).get("last_price", 0))
        prev = float(((ohlc.get(key) or {}).get("ohlc") or {}).get("close", price))
        chg = (price - prev) / prev * 100 if prev > 0 else 0
        movers.append({"symbol": sym, "ltp": price, "change_pct": round(chg, 2)})

    movers.sort(key=lambda x: x["change_pct"], reverse=True)
    return {
        "gainers": [m for m in movers if m["change_pct"] > 0][:5],
        "losers": [m for m in movers if m["change_pct"] < 0][-5:][::-1],
    }
