"""Market data routes — live prices, historical, instruments, options."""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from backend.app.routes.auth_routes import get_current_user
from backend.app.services.zerodha_service import zerodha_service
from backend.app.core.config import settings

router = APIRouter()


@router.get("/quote/{exchange}/{symbol}")
async def get_quote(exchange: str, symbol: str):
    """Full market quote for a symbol."""
    data = zerodha_service.get_quote([f"{exchange}:{symbol}"])
    return data


@router.get("/ltp")
async def get_ltp(symbols: List[str] = Query(default=None)):
    """Last traded price for multiple symbols."""
    if not symbols:
        symbols = [f"NSE:{s}" for s in settings.watchlist_symbols]
    return zerodha_service.get_ltp(symbols)


@router.get("/ohlc")
async def get_ohlc(symbols: List[str] = Query(default=None)):
    if not symbols:
        symbols = [f"NSE:{s}" for s in settings.watchlist_symbols]
    return zerodha_service.get_ohlc(symbols)


@router.get("/historical/{exchange}/{symbol}")
async def get_historical(
    exchange: str,
    symbol: str,
    from_date: str = Query(..., description="YYYY-MM-DD"),
    to_date: str = Query(..., description="YYYY-MM-DD"),
    interval: str = Query("day", description="day,60minute,15minute,5minute,3minute,minute"),
):
    """Historical OHLCV candles."""
    token = zerodha_service.get_instrument_token(symbol, exchange)
    if not token:
        raise HTTPException(404, f"Symbol {symbol} not found on {exchange}")
    data = zerodha_service.get_historical_data(token, from_date, to_date, interval)
    return {"symbol": symbol, "exchange": exchange, "interval": interval, "data": data}


@router.get("/depth/{exchange}/{symbol}")
async def get_depth(exchange: str, symbol: str):
    """Level 2 order book (market depth)."""
    return zerodha_service.get_market_depth([f"{exchange}:{symbol}"])


@router.get("/indices")
async def get_indices():
    """Nifty50, BankNifty, IT, FMCG, VIX, etc."""
    return zerodha_service.get_nifty_indices()


@router.get("/instruments/search")
async def search_instruments(q: str = Query(..., min_length=2), exchange: str = "NSE"):
    """Search instruments by symbol or company name."""
    return zerodha_service.search_instruments(q, exchange)


@router.get("/instruments/{exchange}")
async def list_instruments(exchange: str = "NSE"):
    """All instruments for an exchange."""
    return zerodha_service.get_all_instruments(exchange)[:500]  # Cap for response size


@router.get("/options/{symbol}")
async def get_options_chain(symbol: str, expiry: Optional[str] = None):
    """Options chain for a symbol (NFO)."""
    instruments = zerodha_service.get_all_instruments("NFO")
    options = [
        i
        for i in instruments
        if i.get("name", "").upper() == symbol.upper() and i.get("instrument_type") in ("CE", "PE")
    ]
    if expiry:
        options = [o for o in options if str(o.get("expiry", "")) == expiry]
    return {
        "symbol": symbol,
        "expiry": expiry,
        "options": sorted(options, key=lambda x: (str(x.get("expiry")), x.get("strike", 0)))[:100],
    }


@router.get("/watchlist")
async def get_watchlist_prices():
    """LTP for all configured watchlist symbols."""
    symbols = [f"NSE:{s}" for s in settings.watchlist_symbols]
    try:
        ltp_data = zerodha_service.get_ltp(symbols)
        return {
            "symbols": settings.watchlist_symbols,
            "prices": ltp_data,
        }
    except Exception as e:
        return {"symbols": settings.watchlist_symbols, "prices": {}, "error": str(e)}
