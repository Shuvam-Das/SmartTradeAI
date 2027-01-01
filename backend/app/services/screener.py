"""
NSE Market Screener Service
Scans Nifty500 universe with multiple filters:
- Volume spike, RSI extremes, MACD crossover, BB squeeze,
  52-week breakout, momentum, circuit filter, candlestick patterns
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional
import pandas as pd
import numpy as np

from backend.app.core.logger import get_logger
from backend.app.core.config import settings

logger = get_logger("screener")

# Nifty 500 universe — top liquid stocks (expandable)
NIFTY_500 = [
    # Nifty 50
    "RELIANCE",
    "TCS",
    "HDFCBANK",
    "ICICIBANK",
    "INFY",
    "SBIN",
    "HINDUNILVR",
    "ITC",
    "BAJFINANCE",
    "LT",
    "KOTAKBANK",
    "AXISBANK",
    "ASIANPAINT",
    "MARUTI",
    "SUNPHARMA",
    "TITAN",
    "NESTLEIND",
    "ULTRACEMCO",
    "WIPRO",
    "ONGC",
    "NTPC",
    "POWERGRID",
    "COALINDIA",
    "TATAMOTORS",
    "JSWSTEEL",
    "TATASTEEL",
    "HINDALCO",
    "BAJAJFINSV",
    "GRASIM",
    "ADANIENT",
    "ADANIPORTS",
    "DIVISLAB",
    "DRREDDY",
    "CIPLA",
    "EICHERMOT",
    "HCLTECH",
    "HEROMOTOCO",
    "INDUSINDBK",
    "SBILIFE",
    "BAJAJ-AUTO",
    "BPCL",
    "HDFCLIFE",
    "BRITANNIA",
    "TECHM",
    "UPL",
    "APOLLOHOSP",
    "TATACONSUM",
    "SHRIRAMFIN",
    "M&M",
    # Nifty Next 50
    "AMBUJACEM",
    "BERGEPAINT",
    "BIOCON",
    "BOSCHLTD",
    "CANBK",
    "COLPAL",
    "DLF",
    "GODREJCP",
    "HAVELLS",
    "INDHOTEL",
    "INDUSTOWER",
    "LTIM",
    "LUPIN",
    "MCDOWELL-N",
    "MOTHERSON",
    "NAUKRI",
    "NMDC",
    "PAGEIND",
    "PEL",
    "PERSISTENT",
    "PIIND",
    "POLYCAB",
    "RBLBANK",
    "SRF",
    "TATACOMM",
    "TRENT",
    "VEDL",
    "VOLTAS",
    "ZOMATO",
    "IRCTC",
    "PAYTM",
    "DELHIVERY",
    "NYKAA",
    "POLICYBZR",
    "CARTRADE",
    # Mid cap liquid
    "AARTIIND",
    "ABCAPITAL",
    "ABFRL",
    "ADANIGREEN",
    "ADANITRANS",
    "AIAENG",
    "ALKEM",
    "APLLTD",
    "ASTRAL",
    "ATUL",
    "AUBANK",
    "AUROPHARMA",
    "BAJAJHLDNG",
    "BALKRISIND",
    "BANDHANBNK",
    "BATAINDIA",
    "BHEL",
    "BHARATFORG",
    "BLUEDART",
    "CAMS",
    "CANFINHOME",
    "CDSL",
    "CHAMBLFERT",
    "CHOLAFIN",
    "CLEAN",
    "CUB",
    "CUMMINSIND",
    "DEEPAKNTR",
    "DELTACORP",
    "ESCORTS",
    "EXIDEIND",
    "FEDERALBNK",
    "FORTIS",
    "GLENMARK",
    "GMRAIRPORT",
    "GNFC",
    "GODREJIND",
    "GRAPHITE",
    "GUJGASLTD",
    "HINDCOPPER",
    "HUDCO",
    "ICICIGI",
    "ICICIPRULI",
    "IDBI",
    "IDFC",
    "IDFCFIRSTB",
    "IPCALAB",
    "ISEC",
    "JKCEMENT",
    "JUBLFOOD",
    "JUSTDIAL",
    "KAJARIACER",
    "KALPATPOWR",
    "KANSAINER",
    "LALPATHLAB",
    "LAURUSLABS",
    "LICHSGFIN",
    "LTTS",
    "MARICO",
    "MFSL",
    "MINDTREE",
    "MPHASIS",
    "MRF",
    "MUTHOOTFIN",
    "NATCOPHARM",
    "NAVINFLUOR",
    "NBCC",
    "NILKAMAL",
    "OFSS",
    "PETRONET",
    "PFC",
    "PFIZER",
    "PHOENIXLTD",
    "PVR",
    "RAJESHEXPO",
    "RAMCOCEM",
    "RECLTD",
    "REDINGTON",
    "RELAXO",
    "ROUTE",
    "SBICARD",
    "SIEMENS",
    "SKFINDIA",
    "SOBHA",
    "SONACOMS",
    "STAR",
    "STARHEALTH",
    "STLTECH",
    "SUNTECK",
    "SUNDRMFAST",
    "SUPRAJIT",
    "SUPREMEIND",
    "SUVENPHAR",
    "SYMPHONY",
    "TANLA",
    "TASTYBITE",
    "TATACHEM",
    "TATAELXSI",
    "TTML",
    "UJJIVANSFB",
    "UNIONBANK",
    "UNITEDSPRT",
    "VBL",
    "WHIRLPOOL",
    "ZEEL",
    "ZYDUSLIFE",
]


@dataclass
class ScreenerResult:
    symbol: str
    exchange: str = "NSE"
    ltp: float = 0.0
    change_pct: float = 0.0
    volume: int = 0
    volume_ratio: float = 0.0  # current vol / avg vol
    rsi: float = 50.0
    macd_signal: str = "NEUTRAL"
    bb_position: str = "MIDDLE"  # LOWER / MIDDLE / UPPER
    trend: str = "SIDEWAYS"  # UPTREND / DOWNTREND / SIDEWAYS
    pattern: Optional[str] = None
    momentum_score: float = 0.0
    action: str = "WATCH"  # BUY / SELL / WATCH
    reasons: List[str] = field(default_factory=list)
    week52_proximity: str = ""  # "NEAR_HIGH" / "NEAR_LOW"
    circuit: bool = False

    def to_dict(self) -> Dict:
        return asdict(self)


class NSEScreener:
    def __init__(self):
        self._cache: Dict[str, Any] = {}

    async def run_full_scan(
        self,
        filters: Optional[List[str]] = None,
        top_n: int = 30,
    ) -> List[ScreenerResult]:
        """
        Scan Nifty500 + watchlist universe.
        filters: list of active filter names, e.g. ['rsi_oversold','volume_spike']
        Returns top_n results sorted by momentum_score.
        """
        from backend.app.services.zerodha_service import zerodha_service

        symbols = list(dict.fromkeys(settings.watchlist_symbols + NIFTY_500))
        # Batch LTP fetch (Kite allows 500 at a time)
        chunks = [symbols[i : i + 200] for i in range(0, len(symbols), 200)]
        ltp_data: Dict[str, Any] = {}
        for chunk in chunks:
            instruments = [f"NSE:{s}" for s in chunk]
            try:
                data = zerodha_service.get_ltp(instruments)
                ltp_data.update(data or {})
                await asyncio.sleep(0.2)
            except Exception as e:
                logger.warning("LTP batch failed: %s", e)

        results: List[ScreenerResult] = []

        # Analyze top movers first
        screened = 0
        for sym in symbols:
            key = f"NSE:{sym}"
            info = ltp_data.get(key, {})
            if not info:
                continue

            ltp = float(info.get("last_price", 0))
            if ltp <= 0:
                continue

            result = ScreenerResult(symbol=sym, ltp=ltp)

            # Price change filter
            close = info.get("ohlc", {}).get("close", ltp)
            if close > 0:
                result.change_pct = round((ltp - close) / close * 100, 2)

            # Volume
            result.volume = int(info.get("volume", 0))

            # Apply filters (TA requires historical data — batched lazily)
            is_interesting = self._quick_filter(result, filters)
            if is_interesting:
                # Rich-enrich only interesting stocks (saves API calls)
                try:
                    await self._enrich_with_ta(result, zerodha_service)
                except Exception:
                    pass

            self._score_and_label(result, filters)
            results.append(result)
            screened += 1
            if screened >= len(symbols):
                break

        # Sort by abs(momentum_score) and action
        results.sort(key=lambda r: (r.action not in ("BUY", "SELL"), -abs(r.momentum_score)))
        return results[:top_n]

    def _quick_filter(self, r: ScreenerResult, filters: Optional[List[str]]) -> bool:
        """Quick pre-filter without TA — uses LTP data only."""
        if not filters:
            return True  # Always enrich if no filter specified
        for f in filters:
            if f == "big_movers" and abs(r.change_pct) >= 2.0:
                return True
            if f == "gainers" and r.change_pct >= 2.0:
                return True
            if f == "losers" and r.change_pct <= -2.0:
                return True
        return True  # Default: always enrich (up to rate limits)

    async def _enrich_with_ta(self, r: ScreenerResult, service) -> None:
        """Fetch historical data and compute TA indicators."""
        from datetime import date, timedelta
        import pandas_ta_classic as ta
        from backend.app.services.candlestick_patterns import detect_patterns

        token = service.get_instrument_token(r.symbol, r.exchange)
        if not token:
            return

        to_dt = date.today().strftime("%Y-%m-%d")
        from_dt = (date.today() - timedelta(days=90)).strftime("%Y-%m-%d")
        raw = service.get_historical_data(token, from_dt, to_dt, "day")
        if not raw or len(raw) < 20:
            return

        df = pd.DataFrame(raw)
        if "close" not in df.columns:
            return

        close = df["close"].astype(float)
        high = df["high"].astype(float)
        low = df["low"].astype(float)
        volume = df["volume"].astype(float) if "volume" in df else pd.Series([0.0] * len(df))

        # RSI
        rsi_series = ta.rsi(close, length=14)
        r.rsi = (
            round(float(rsi_series.iloc[-1]), 1)
            if rsi_series is not None and not pd.isna(rsi_series.iloc[-1])
            else 50.0
        )

        # MACD
        macd_df = ta.macd(close, fast=12, slow=26, signal=9)
        if macd_df is not None and len(macd_df.columns) >= 3:
            macd_val = float(macd_df.iloc[-1, 0])
            macd_sig = float(macd_df.iloc[-1, 2])
            if macd_val > macd_sig:
                r.macd_signal = "BULLISH" if macd_val > 0 else "WEAK_BULLISH"
            else:
                r.macd_signal = "BEARISH" if macd_val < 0 else "WEAK_BEARISH"

        # Bollinger Bands
        bb = ta.bbands(close, length=20)
        if bb is not None:
            bb_upper = float(bb.iloc[-1, 0])
            bb_lower = float(bb.iloc[-1, 2])
            ltp = r.ltp
            if ltp >= bb_upper * 0.99:
                r.bb_position = "UPPER"
            elif ltp <= bb_lower * 1.01:
                r.bb_position = "LOWER"
            else:
                r.bb_position = "MIDDLE"

        # Volume ratio (current / 20-day avg)
        if len(volume) >= 20 and volume.iloc[-1] > 0:
            avg_vol = volume.tail(20).mean()
            r.volume_ratio = round(float(volume.iloc[-1]) / avg_vol, 2) if avg_vol > 0 else 1.0

        # Trend via EMA
        ema20 = ta.ema(close, length=20)
        ema50 = ta.ema(close, length=50)
        if ema20 is not None and ema50 is not None:
            e20 = float(ema20.iloc[-1])
            e50 = float(ema50.iloc[-1])
            if r.ltp > e20 > e50:
                r.trend = "UPTREND"
            elif r.ltp < e20 < e50:
                r.trend = "DOWNTREND"
            else:
                r.trend = "SIDEWAYS"

        # 52-week high/low proximity
        high_52w = float(high.tail(252).max())
        low_52w = float(low.tail(252).min())
        if r.ltp >= high_52w * 0.98:
            r.week52_proximity = "NEAR_HIGH"
        elif r.ltp <= low_52w * 1.02:
            r.week52_proximity = "NEAR_LOW"

        # Candlestick patterns
        patterns = detect_patterns(df)
        if patterns:
            r.pattern = patterns[0]

    def _score_and_label(self, r: ScreenerResult, filters: Optional[List[str]]) -> None:
        """Compute momentum score and assign BUY/SELL/WATCH action."""
        score = 0.0
        reasons: List[str] = []

        # RSI signals
        if r.rsi < 30:
            score += 2.0
            reasons.append(f"RSI oversold ({r.rsi})")
        elif r.rsi < 40:
            score += 1.0
            reasons.append(f"RSI low ({r.rsi})")
        elif r.rsi > 70:
            score -= 2.0
            reasons.append(f"RSI overbought ({r.rsi})")
        elif r.rsi > 60:
            score -= 1.0
            reasons.append(f"RSI high ({r.rsi})")

        # MACD
        if r.macd_signal == "BULLISH":
            score += 1.5
            reasons.append("MACD bullish crossover")
        elif r.macd_signal == "BEARISH":
            score -= 1.5
            reasons.append("MACD bearish crossover")

        # Bollinger
        if r.bb_position == "LOWER":
            score += 1.0
            reasons.append("Price at Bollinger lower band (oversold)")
        elif r.bb_position == "UPPER":
            score -= 1.0
            reasons.append("Price at Bollinger upper band (overbought)")

        # Trend
        if r.trend == "UPTREND":
            score += 1.5
            reasons.append("Strong uptrend (EMA20 > EMA50)")
        elif r.trend == "DOWNTREND":
            score -= 1.5
            reasons.append("Downtrend (EMA20 < EMA50)")

        # Volume spike
        if r.volume_ratio >= 2.5:
            score += abs(score) * 0.3  # amplify existing signal
            reasons.append(f"Volume spike {r.volume_ratio:.1f}x average")

        # 52W proximity
        if r.week52_proximity == "NEAR_HIGH":
            score += 0.5
            reasons.append("Near 52-week high (momentum)")
        elif r.week52_proximity == "NEAR_LOW":
            score -= 0.5
            reasons.append("Near 52-week low (caution)")

        # Pattern
        if r.pattern in ("HAMMER", "MORNING_STAR", "BULLISH_ENGULFING", "DOJI_BULLISH"):
            score += 1.5
            reasons.append(f"Bullish pattern: {r.pattern}")
        elif r.pattern in (
            "SHOOTING_STAR",
            "EVENING_STAR",
            "BEARISH_ENGULFING",
            "DOJI_BEARISH",
        ):
            score -= 1.5
            reasons.append(f"Bearish pattern: {r.pattern}")

        # Circuit (no trade)
        if r.circuit:
            score = 0
            reasons.append("In circuit — no trading")

        r.momentum_score = round(score, 2)
        r.reasons = reasons

        if score >= 2.5 and not r.circuit:
            r.action = "BUY"
        elif score <= -2.5 and not r.circuit:
            r.action = "SELL"
        else:
            r.action = "WATCH"


screener = NSEScreener()
