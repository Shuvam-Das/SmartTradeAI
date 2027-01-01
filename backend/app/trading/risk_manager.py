"""Risk Manager — position sizing, daily limits, stop loss management."""

from __future__ import annotations

import json
import logging
import asyncio
from concurrent.futures import ThreadPoolExecutor

from backend.app.core.config import settings

logger = logging.getLogger(__name__)

# ── Static Sector Map (Zero-latency on critical trade path) ──────────────────
# Covers the most commonly traded NSE symbols. If a symbol isn't here,
# we fall back to a background yfinance lookup to populate the runtime cache.
_STATIC_SECTOR_MAP: dict[str, str] = {
    # Information Technology
    "INFY": "Information Technology",
    "TCS": "Information Technology",
    "WIPRO": "Information Technology",
    "HCLTECH": "Information Technology",
    "TECHM": "Information Technology",
    "MPHASIS": "Information Technology",
    "LTIM": "Information Technology",
    "PERSISTENT": "Information Technology",
    "COFORGE": "Information Technology",
    "OFSS": "Information Technology",
    # Financial Services
    "HDFCBANK": "Financial Services",
    "ICICIBANK": "Financial Services",
    "SBIN": "Financial Services",
    "AXISBANK": "Financial Services",
    "KOTAK": "Financial Services",
    "BAJFINANCE": "Financial Services",
    "BAJAJFINSV": "Financial Services",
    "INDUSINDBK": "Financial Services",
    "FEDERALBNK": "Financial Services",
    "BANDHANBNK": "Financial Services",
    # Energy & Oil
    "RELIANCE": "Energy",
    "ONGC": "Energy",
    "IOC": "Energy",
    "BPCL": "Energy",
    "POWERGRID": "Energy",
    "NTPC": "Energy",
    "ADANIGREEN": "Energy",
    "TATAPOWER": "Energy",
    # Automotive
    "TATAMOTORS": "Automobile",
    "M&M": "Automobile",
    "MARUTI": "Automobile",
    "BAJAJ-AUTO": "Automobile",
    "HEROMOTOCO": "Automobile",
    "EICHERMOT": "Automobile",
    "TVSMOTORS": "Automobile",
    "ASHOKLEY": "Automobile",
    # FMCG
    "HINDUNILVR": "FMCG",
    "ITC": "FMCG",
    "NESTLEIND": "FMCG",
    "BRITANNIA": "FMCG",
    "DABUR": "FMCG",
    "GODREJCP": "FMCG",
    # Pharmaceuticals
    "SUNPHARMA": "Pharmaceuticals",
    "DRREDDY": "Pharmaceuticals",
    "CIPLA": "Pharmaceuticals",
    "DIVISLAB": "Pharmaceuticals",
    "APOLLOHOSP": "Pharmaceuticals",
    "AUROPHARMA": "Pharmaceuticals",
    # Industrials / Infrastructure
    "LT": "Industrials",
    "SIEMENS": "Industrials",
    "ABB": "Industrials",
    "ADANIPORTS": "Industrials",
    "DLF": "Real Estate",
    # Metals
    "TATASTEEL": "Metals",
    "HINDALCO": "Metals",
    "JSWSTEEL": "Metals",
    "SAIL": "Metals",
    "COALINDIA": "Metals",
    # Telecom
    "BHARTIARTL": "Telecom",
    "IDEA": "Telecom",
    # Indices (treated as separate)
    "NIFTY": "Index",
    "BANKNIFTY": "Index",
    "FINNIFTY": "Index",
    # Commodities
    "GOLD": "Commodity",
    "SILVER": "Commodity",
    "CRUDEOIL": "Commodity",
    "NATURALGAS": "Commodity",
    "CRUDEOILM": "Commodity",
    # Currencies
    "USDINR": "Currency",
    "GBPINR": "Currency",
    "EURINR": "Currency",
}

# Shared ThreadPoolExecutor for background yfinance calls (non-blocking)
_yfinance_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="yf_sector")


def _fetch_sector_from_yfinance(symbol: str) -> str:
    """Background worker: fetch sector from yfinance (blocking OK — runs in thread)."""
    try:
        import yfinance as yf

        ticker = yf.Ticker(f"{symbol}.NS")
        return ticker.info.get("sector", "Unknown")
    except Exception:
        return "Unknown"


class RiskManager:
    def __init__(self):
        # Runtime cache: persists across calls within the same process
        self._sector_cache: dict[str, str] = dict(_STATIC_SECTOR_MAP)

    def _get_sector(self, symbol: str) -> str:
        """
        Get sector for a symbol — zero latency on the critical trade path.
        1. Check static map (instant).
        2. Check runtime cache (instant after first lookup).
        3. If unknown, schedule background yfinance fetch for future calls.
           Returns 'Unknown' immediately — does NOT block trade execution.
        """
        sym = symbol.upper().replace("-EQ", "")

        # Cache hit (static map or prior yfinance result)
        if sym in self._sector_cache:
            return self._sector_cache[sym]

        # Schedule background fetch to populate cache for future calls
        logger.debug("Sector unknown for %s — scheduling background lookup", sym)

        def _bg_fetch_and_cache():
            sector = _fetch_sector_from_yfinance(sym)
            self._sector_cache[sym] = sector
            logger.debug("Background sector resolved: %s -> %s", sym, sector)

        _yfinance_executor.submit(_bg_fetch_and_cache)

        # Return Unknown immediately — do NOT block the risk check
        self._sector_cache[sym] = "Unknown"
        return "Unknown"

    def _calculate_portfolio_heat(self, positions: list[dict], cash: float) -> float:
        """Calculate total risk (Heat) of open positions as % of cash."""
        if cash <= 0:
            return 0.0

        total_risk_amount = 0.0
        for pos in positions:
            qty = abs(int(pos.get("quantity", 0)))
            if qty == 0:
                continue

            avg_price = float(pos.get("average_price", 0))
            est_sl = avg_price * (1 - settings.DEFAULT_STOP_LOSS_PCT)
            risk_per_share = max(0, avg_price - est_sl)
            total_risk_amount += risk_per_share * qty

        return total_risk_amount / cash

    def validate_order(
        self,
        symbol: str,
        side: str,
        quantity: int,
        entry_price: float,
        stop_loss: float,
        product: str = "CNC",
        current_positions: list[dict] | None = None,
    ) -> str:
        issues = []
        current_positions = current_positions or []
        order_value = entry_price * quantity
        risk_per_share = abs(entry_price - stop_loss) if stop_loss else entry_price * settings.DEFAULT_STOP_LOSS_PCT

        try:
            from backend.app.services.zerodha_service import zerodha_service

            margins = zerodha_service.get_margins("equity")
            cash = float(margins.get("equity", {}).get("available", {}).get("live_balance", 100000))
        except Exception:
            cash = 100000  # Fallback for paper trading

        position_pct = order_value / cash if cash > 0 else 0
        risk_pct = (risk_per_share * quantity) / cash if cash > 0 else 0

        # 1. Individual Trade Limits
        if position_pct > settings.MAX_POSITION_PCT:
            issues.append(f"Position {position_pct:.1%} exceeds max {settings.MAX_POSITION_PCT:.1%}")
        if risk_pct > settings.RISK_PER_TRADE_PCT:
            issues.append(f"Risk {risk_pct:.1%} exceeds max {settings.RISK_PER_TRADE_PCT:.1%}")

        # 2. Portfolio Heat (Total Risk)
        current_heat = self._calculate_portfolio_heat(current_positions, cash)
        total_heat = current_heat + risk_pct
        if total_heat > settings.MAX_PORTFOLIO_HEAT_PCT:
            issues.append(f"Total portfolio heat {total_heat:.1%} exceeds max {settings.MAX_PORTFOLIO_HEAT_PCT:.1%}")

        # 3. Sector Exposure — uses instant static map, never blocks
        target_sector = self._get_sector(symbol)
        if target_sector not in ("Unknown", "Index", "Commodity", "Currency"):
            sector_value = 0.0
            for pos in current_positions:
                pos_symbol = pos.get("tradingsymbol", "")
                if self._get_sector(pos_symbol) == target_sector:
                    sector_value += abs(int(pos.get("quantity", 0))) * float(
                        pos.get("last_price", pos.get("average_price", 0))
                    )

            sector_exposure = (sector_value + order_value) / cash if cash > 0 else 0
            if sector_exposure > settings.MAX_SECTOR_EXPOSURE_PCT:
                issues.append(
                    f"Sector exposure ({target_sector}) {sector_exposure:.1%} "
                    f"exceeds max {settings.MAX_SECTOR_EXPOSURE_PCT:.1%}"
                )

        if quantity <= 0:
            issues.append("Quantity must be > 0")
        if entry_price <= 0:
            issues.append("Invalid entry price")

        optimal_qty = int((cash * settings.RISK_PER_TRADE_PCT) / risk_per_share) if risk_per_share > 0 else quantity
        optimal_qty = (
            min(optimal_qty, int(cash * settings.MAX_POSITION_PCT / entry_price)) if entry_price > 0 else optimal_qty
        )

        return json.dumps(
            {
                "approved": len(issues) == 0,
                "issues": issues,
                "optimal_quantity": max(1, optimal_qty),
                "order_value": round(order_value, 2),
                "position_pct": round(position_pct * 100, 2),
                "risk_pct": round(risk_pct * 100, 2),
                "portfolio_heat_pct": round(total_heat * 100, 2),
                "sector": target_sector,
                "cash_available": round(cash, 2),
            }
        )
