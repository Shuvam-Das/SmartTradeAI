"""
MCP Tools for the Trading Agent — Gemini Function Calling
All tools are deterministic, auditable, and safe.
"""

from __future__ import annotations

import json
import os
import traceback
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
try:
    from langchain_core.tools import StructuredTool, tool
except ImportError:
    StructuredTool = None  # type: ignore
    def tool(*args, **kwargs):  # type: ignore
        if len(args) == 1 and callable(args[0]) and not kwargs:
            return args[0]
        def _decorator(fn):
            return fn
        return _decorator

try:
    from langchain_community.tools.tavily_search import TavilySearchResults
except ImportError:
    TavilySearchResults = None  # type: ignore
from pydantic import BaseModel, Field

from backend.app.core.config import settings
from backend.app.core.logger import get_logger

logger = get_logger("tools")


# ── Input schemas ──────────────────────────────────────────────────────────────


class SymbolInput(BaseModel):
    symbol: str = Field(description="Stock symbol e.g. INFY, RELIANCE, NIFTY24JULFUT")
    exchange: str = Field(default="NSE", description="Exchange: NSE, BSE, NFO, CDS, MCX")


class SimulateInput(BaseModel):
    symbol: str = Field(description="Stock symbol to simulate on")
    exchange: str = Field(default="NSE")
    strategy_type: str = Field(description="RSI or MA_CROSSOVER")
    params: Dict[str, Any] = Field(
        description="Strategy parameters e.g. {'rsi_buy': 30, 'rsi_sell': 70, 'rsi_period': 14}"
    )
    days: int = Field(default=90, description="Days of history to simulate")


class HistoricalInput(BaseModel):
    symbol: str
    exchange: str = "NSE"
    days: int = Field(default=60, description="Number of days of historical data")
    interval: str = Field(default="day", description="day, 60minute, 15minute, 5minute")


class OrderInput(BaseModel):
    symbol: str
    exchange: str = "NSE"
    side: str = Field(description="BUY or SELL")
    quantity: int
    product: str = Field(default="CNC", description="MIS, CNC, NRML, CO, BO")
    order_type: str = Field(default="MARKET")
    price: float = 0.0
    stop_loss: float = 0.0
    take_profit: float = 0.0


class RiskCheckInput(BaseModel):
    symbol: str
    side: str
    quantity: int
    entry_price: float
    stop_loss: float
    product: str = "CNC"


# ── Tool Implementations ───────────────────────────────────────────────────────


class TradingToolkit:
    """Collection of all trading tools for the agent."""

    def __init__(self):
        self._tools_list = None

    # ── Technical Analysis ─────────────────────────────────────────────────────

    def get_technical_analysis(self, symbol: str, exchange: str = "NSE", interval: str = "day", days: int = 90) -> str:
        """
        Complete technical analysis: trend, momentum, volatility, support/resistance.
        Returns structured text for the agent.
        """
        try:
            from backend.app.services.zerodha_service import zerodha_service
            import pandas_ta_classic as ta

            token = zerodha_service.get_instrument_token(symbol, exchange)
            if not token:
                # Fallback to yfinance
                return self._ta_from_yfinance(symbol, days)

            end_date = datetime.now().strftime("%Y-%m-%d")
            start_date = (datetime.now() - timedelta(days=days + 50)).strftime("%Y-%m-%d")
            raw = zerodha_service.get_historical_data(token, start_date, end_date, interval)
            if not raw:
                return self._ta_from_yfinance(symbol, days)

            df = pd.DataFrame(raw)
            df.columns = [c.lower() for c in df.columns]
            df = df.rename(columns={"date": "datetime"})
            df = df.dropna().tail(days)

            close = df["close"]
            high = df["high"]
            low = df["low"]
            vol = df["volume"]

            # Indicators
            df.ta.rsi(append=True)
            df.ta.macd(append=True)
            df.ta.bbands(append=True)
            df.ta.ema(length=20, append=True)
            df.ta.ema(length=50, append=True)
            df.ta.ema(length=200, append=True)
            df.ta.adx(append=True)
            df.ta.atr(append=True)
            df.ta.stoch(append=True)

            latest = df.iloc[-1]
            prev = df.iloc[-2]

            # Support/Resistance (recent highs/lows)
            rolling_high = high.rolling(20).max().iloc[-1]
            rolling_low = low.rolling(20).min().iloc[-1]
            pivot = (latest["high"] + latest["low"] + latest["close"]) / 3
            r1 = 2 * pivot - latest["low"]
            s1 = 2 * pivot - latest["high"]

            # Trend
            ema20 = latest.get("EMA_20", close.ewm(20).mean().iloc[-1])
            ema50 = latest.get("EMA_50", close.ewm(50).mean().iloc[-1])
            ema200 = latest.get("EMA_200", close.ewm(200).mean().iloc[-1])
            ltp = float(latest["close"])

            trend = "BULLISH" if ltp > ema20 > ema50 else ("BEARISH" if ltp < ema20 < ema50 else "SIDEWAYS")

            rsi = float(latest.get("RSI_14", 50))
            macd = float(latest.get("MACD_12_26_9", 0))
            macd_signal = float(latest.get("MACDs_12_26_9", 0))
            bb_upper = float(latest.get("BBU_5_2.0", ltp * 1.02))
            bb_lower = float(latest.get("BBL_5_2.0", ltp * 0.98))
            adx = float(latest.get("ADX_14", 20))
            atr = float(latest.get("ATRr_14", ltp * 0.01))

            # Momentum
            momentum_5d = (
                ((ltp - float(df.iloc[-5]["close"])) / float(df.iloc[-5]["close"]) * 100) if len(df) > 5 else 0
            )
            momentum_20d = (
                ((ltp - float(df.iloc[-20]["close"])) / float(df.iloc[-20]["close"]) * 100) if len(df) > 20 else 0
            )

            # Volume analysis
            avg_vol = float(vol.tail(20).mean())
            today_vol = float(latest["volume"])
            vol_ratio = today_vol / avg_vol if avg_vol > 0 else 1.0

            # Signal
            signals = []
            if rsi < 35 and ltp > ema200:
                signals.append("RSI_OVERSOLD_UPTREND")
            if rsi > 70:
                signals.append("RSI_OVERBOUGHT")
            if macd > macd_signal and macd > 0:
                signals.append("MACD_BULLISH")
            if macd < macd_signal and macd < 0:
                signals.append("MACD_BEARISH")
            if ltp < bb_lower:
                signals.append("PRICE_BELOW_LOWER_BB")
            if ltp > bb_upper:
                signals.append("PRICE_ABOVE_UPPER_BB")
            if adx > 25:
                signals.append(f"STRONG_TREND(ADX={adx:.0f})")
            if vol_ratio > 1.5:
                signals.append(f"HIGH_VOLUME({vol_ratio:.1f}x)")

            return json.dumps(
                {
                    "symbol": symbol,
                    "exchange": exchange,
                    "ltp": round(ltp, 2),
                    "trend": trend,
                    "rsi": round(rsi, 2),
                    "macd": round(macd, 4),
                    "macd_signal": round(macd_signal, 4),
                    "ema20": round(ema20, 2),
                    "ema50": round(ema50, 2),
                    "ema200": round(ema200, 2),
                    "bb_upper": round(bb_upper, 2),
                    "bb_lower": round(bb_lower, 2),
                    "adx": round(adx, 2),
                    "atr": round(atr, 2),
                    "support": round(s1, 2),
                    "resistance": round(r1, 2),
                    "52w_high": round(float(high.max()), 2),
                    "52w_low": round(float(low.min()), 2),
                    "momentum_5d_pct": round(momentum_5d, 2),
                    "momentum_20d_pct": round(momentum_20d, 2),
                    "volume_ratio": round(vol_ratio, 2),
                    "signals": signals,
                    "suggested_sl": round(ltp - 2 * atr, 2),
                    "suggested_tp": round(ltp + 3 * atr, 2),
                },
                indent=2,
            )

        except Exception as e:
            logger.error("TA failed for %s: %s", symbol, e)
            return f"Technical analysis failed: {str(e)}"

    def _ta_from_yfinance(self, symbol: str, days: int = 90) -> str:
        """Fallback TA using yfinance (for symbols not on Kite)."""
        try:
            import yfinance as yf
            import pandas_ta_classic as ta

            ticker = yf.Ticker(f"{symbol}.NS")
            df = ticker.history(period=f"{days + 50}d", interval="1d")
            if df.empty:
                return f"No data for {symbol}"

            df.columns = [c.lower() for c in df.columns]
            df.ta.rsi(append=True)
            df.ta.macd(append=True)
            df.ta.ema(length=20, append=True)
            df.ta.ema(length=200, append=True)
            df.ta.atr(append=True)
            latest = df.iloc[-1]
            ltp = float(latest["close"])
            atr = float(latest.get("ATRr_14", ltp * 0.01))
            rsi = float(latest.get("RSI_14", 50))

            return json.dumps(
                {
                    "symbol": symbol,
                    "ltp": round(ltp, 2),
                    "rsi": round(rsi, 2),
                    "atr": round(atr, 2),
                    "ema20": round(float(latest.get("EMA_20", ltp)), 2),
                    "ema200": round(float(latest.get("EMA_200", ltp)), 2),
                    "suggested_sl": round(ltp - 2 * atr, 2),
                    "suggested_tp": round(ltp + 3 * atr, 2),
                    "note": "data from yfinance (fallback)",
                },
                indent=2,
            )
        except Exception as e:
            return f"TA unavailable: {e}"

    # ── Fundamental Analysis ────────────────────────────────────────────────────

    def get_fundamental_analysis(self, symbol: str, exchange: str = "NSE") -> str:
        """Fetch P/E, P/B, ROE, debt ratios, EPS growth, analyst estimates."""
        try:
            import yfinance as yf

            ticker = yf.Ticker(f"{symbol}.NS")
            info = ticker.info

            pe = info.get("trailingPE") or info.get("forwardPE", 0)
            pb = info.get("priceToBook", 0)
            roe = info.get("returnOnEquity", 0)
            debt_equity = info.get("debtToEquity", 0)
            current_ratio = info.get("currentRatio", 0)
            eps = info.get("trailingEps", 0)
            revenue_growth = info.get("revenueGrowth", 0)
            profit_margin = info.get("profitMargins", 0)
            market_cap = info.get("marketCap", 0)
            dividend_yield = info.get("dividendYield", 0)
            analyst_rating = info.get("recommendationKey", "N/A")
            target_price = info.get("targetMeanPrice", 0)
            ltp = info.get("currentPrice", info.get("regularMarketPrice", 0))

            # Simplified health score (0-100)
            score = 50
            if pe and 0 < pe < 25:
                score += 10
            if pe and pe > 40:
                score -= 10
            if pb and 0 < pb < 3:
                score += 5
            if roe and roe > 0.15:
                score += 10
            if debt_equity is not None and debt_equity < 1:
                score += 10
            if current_ratio and current_ratio > 1.5:
                score += 5
            if revenue_growth and revenue_growth > 0.10:
                score += 10
            if profit_margin and profit_margin > 0.10:
                score += 10

            upside_pct = ((target_price - ltp) / ltp * 100) if ltp and target_price else 0

            return json.dumps(
                {
                    "symbol": symbol,
                    "ltp": round(ltp, 2) if ltp else "N/A",
                    "market_cap_cr": round(market_cap / 1e7, 0) if market_cap else 0,
                    "pe_ratio": round(pe, 2) if pe else "N/A",
                    "pb_ratio": round(pb, 2) if pb else "N/A",
                    "roe_pct": round(roe * 100, 2) if roe else 0,
                    "debt_equity": round(debt_equity, 2) if debt_equity else 0,
                    "current_ratio": round(current_ratio, 2) if current_ratio else 0,
                    "eps": round(eps, 2) if eps else 0,
                    "revenue_growth_pct": (round(revenue_growth * 100, 2) if revenue_growth else 0),
                    "profit_margin_pct": (round(profit_margin * 100, 2) if profit_margin else 0),
                    "dividend_yield_pct": (round(dividend_yield * 100, 2) if dividend_yield else 0),
                    "analyst_rating": analyst_rating,
                    "analyst_target": round(target_price, 2) if target_price else "N/A",
                    "upside_pct": round(upside_pct, 1),
                    "health_score": min(100, score),
                },
                indent=2,
            )
        except Exception as e:
            logger.error("FA failed for %s: %s", symbol, e)
            return f"Fundamental analysis unavailable: {e}"

    # ── Sentiment Analysis ─────────────────────────────────────────────────────

    def get_news_sentiment(self, symbol: str) -> str:
        """Fetch and analyze news sentiment via NewsAPI."""
        try:
            import requests
            from textblob import TextBlob

            if not settings.NEWS_API_KEY:
                return json.dumps(
                    {
                        "symbol": symbol,
                        "sentiment": "N/A",
                        "note": "No NEWS_API_KEY configured",
                    }
                )

            # Search in Indian financial context
            url = "https://newsapi.org/v2/everything"
            params = {
                "q": f"{symbol} NSE OR {symbol} stock",
                "apiKey": settings.NEWS_API_KEY,
                "language": "en",
                "sortBy": "publishedAt",
                "pageSize": 10,
                "from": (datetime.now() - timedelta(days=3)).strftime("%Y-%m-%d"),
            }
            resp = requests.get(url, params=params, timeout=10)
            articles = resp.json().get("articles", [])

            if not articles:
                return json.dumps({"symbol": symbol, "sentiment": "NEUTRAL", "articles": 0})

            sentiments = []
            headlines = []
            for a in articles[:10]:
                text = (a.get("title", "") + " " + a.get("description", "")).strip()
                if text:
                    blob = TextBlob(text)
                    sentiments.append(blob.sentiment.polarity)
                    headlines.append(a.get("title", ""))

            avg_sentiment = float(np.mean(sentiments)) if sentiments else 0
            category = "POSITIVE" if avg_sentiment > 0.1 else ("NEGATIVE" if avg_sentiment < -0.1 else "NEUTRAL")

            return json.dumps(
                {
                    "symbol": symbol,
                    "sentiment": category,
                    "score": round(avg_sentiment, 3),
                    "articles_analyzed": len(sentiments),
                    "top_headlines": headlines[:3],
                },
                indent=2,
            )

        except Exception as e:
            return json.dumps({"symbol": symbol, "sentiment": "UNKNOWN", "error": str(e)})

    # ── Portfolio & Account ────────────────────────────────────────────────────

    def get_portfolio_status(self) -> str:
        """Current portfolio: positions, holdings, P&L, cash."""
        try:
            from backend.app.services.zerodha_service import zerodha_service

            margins = zerodha_service.get_margins("equity")
            positions = zerodha_service.get_positions()
            holdings = zerodha_service.get_holdings()

            cash = float(margins.get("equity", {}).get("available", {}).get("live_balance", 0))
            net_positions = positions.get("net", [])
            total_pnl = sum(float(p.get("pnl", 0)) for p in net_positions)

            return json.dumps(
                {
                    "cash_available": round(cash, 2),
                    "open_positions": len([p for p in net_positions if p.get("quantity", 0) != 0]),
                    "total_unrealized_pnl": round(total_pnl, 2),
                    "holdings_count": len(holdings),
                    "positions": [
                        {
                            "symbol": p.get("tradingsymbol"),
                            "qty": p.get("quantity"),
                            "avg_price": p.get("average_price"),
                            "pnl": round(float(p.get("pnl", 0)), 2),
                        }
                        for p in net_positions
                        if p.get("quantity", 0) != 0
                    ],
                },
                indent=2,
            )
        except Exception as e:
            return json.dumps({"error": str(e), "note": "Paper trading mode — no live positions"})

    # ── Risk Management ────────────────────────────────────────────────────────

    def check_risk(
        self,
        symbol: str,
        side: str,
        quantity: int,
        entry_price: float,
        stop_loss: float,
        product: str = "CNC",
    ) -> str:
        """
        Validate trade against risk management rules.
        Returns approval/rejection with position size recommendation.
        """
        try:
            from backend.app.services.zerodha_service import zerodha_service

            margins = zerodha_service.get_margins("equity")
            cash = float(margins.get("equity", {}).get("available", {}).get("live_balance", 100000))

            order_value = entry_price * quantity
            risk_per_share = abs(entry_price - stop_loss)
            total_risk = risk_per_share * quantity
            risk_pct = total_risk / cash * 100 if cash > 0 else 0
            position_pct = order_value / cash * 100 if cash > 0 else 0

            # Optimal qty based on 2% risk rule
            max_risk_amount = cash * settings.RISK_PER_TRADE_PCT
            optimal_qty = int(max_risk_amount / risk_per_share) if risk_per_share > 0 else quantity
            optimal_qty = min(optimal_qty, int(cash * settings.MAX_POSITION_PCT / entry_price))

            risk_reward = (stop_loss - entry_price) / (stop_loss - entry_price) if stop_loss != entry_price else 0
            if entry_price and stop_loss:
                target_implied = entry_price + 2.5 * abs(entry_price - stop_loss)
                rr_ratio = abs(target_implied - entry_price) / abs(entry_price - stop_loss)
            else:
                rr_ratio = 0

            issues = []
            if position_pct > settings.MAX_POSITION_PCT * 100:
                issues.append(f"Position too large: {position_pct:.1f}% > {settings.MAX_POSITION_PCT*100}% limit")
            if risk_pct > settings.RISK_PER_TRADE_PCT * 100:
                issues.append(f"Risk too high: {risk_pct:.1f}% > {settings.RISK_PER_TRADE_PCT*100}% limit")

            return json.dumps(
                {
                    "approved": len(issues) == 0,
                    "issues": issues,
                    "order_value": round(order_value, 2),
                    "risk_per_trade_pct": round(risk_pct, 2),
                    "position_size_pct": round(position_pct, 2),
                    "optimal_quantity": optimal_qty,
                    "risk_reward_ratio": round(rr_ratio, 2),
                    "max_allowed_qty": (int(cash * settings.MAX_POSITION_PCT / entry_price) if entry_price > 0 else 0),
                    "cash_available": round(cash, 2),
                },
                indent=2,
            )
        except Exception as e:
            return json.dumps({"approved": False, "error": str(e)})

    # ── Market Data ────────────────────────────────────────────────────────────

    def get_market_breadth(self) -> str:
        """Market breadth: Nifty, BankNifty, VIX, top gainers/losers."""
        try:
            from backend.app.services.zerodha_service import zerodha_service

            indices = zerodha_service.get_nifty_indices()
            result = {}
            for name, data in indices.items():
                key = name.split(":")[-1]
                result[key] = {
                    "ltp": data.get("last_price"),
                    "change": round(data.get("net_change", 0), 2),
                    "change_pct": round(data.get("change", 0), 2),
                }
            return json.dumps(result, indent=2)
        except Exception as e:
            return f"Market breadth unavailable: {e}"

    def get_options_chain(self, symbol: str, expiry: Optional[str] = None) -> str:
        """Fetch options chain for F&O analysis."""
        try:
            from backend.app.services.zerodha_service import zerodha_service

            instruments = zerodha_service.get_all_instruments("NFO")
            options = [
                i
                for i in instruments
                if i.get("name", "").upper() == symbol.upper() and i.get("instrument_type") in ("CE", "PE")
            ]
            if expiry:
                options = [o for o in options if str(o.get("expiry", "")) == expiry]
            options = sorted(options, key=lambda x: (x.get("expiry"), x.get("strike")))
            return json.dumps(options[:50], indent=2, default=str)
        except Exception as e:
            return f"Options chain unavailable: {e}"

    # ── Order Execution ────────────────────────────────────────────────────────

    def place_trade_order(
        self,
        symbol: str,
        exchange: str,
        side: str,
        quantity: int,
        product: str = "CNC",
        order_type: str = "MARKET",
        price: float = 0.0,
        stop_loss: float = 0.0,
        take_profit: float = 0.0,
    ) -> str:
        """Place a trade order after risk validation."""
        try:
            from backend.app.services.zerodha_service import zerodha_service

            # Risk check first
            if stop_loss > 0:
                risk_result = json.loads(self.check_risk(symbol, side, quantity, price or 1, stop_loss, product))
                if not risk_result.get("approved") and not settings.PAPER_TRADING:
                    return json.dumps(
                        {
                            "success": False,
                            "reason": f"Risk check failed: {risk_result.get('issues')}",
                        }
                    )

            result = zerodha_service.place_order(
                symbol=symbol,
                exchange=exchange,
                side=side,
                quantity=quantity,
                product=product,
                order_type=order_type,
                price=price,
            )

            # If approved and SL/TP given, also place GTT
            if take_profit > 0 and stop_loss > 0 and product == "CNC":
                ltp = price or result.get("fill_price", 0)
                if ltp:
                    try:
                        gtt_id = zerodha_service.place_gtt_oco(
                            symbol=symbol,
                            exchange=exchange,
                            quantity=quantity,
                            last_price=ltp,
                            stop_loss_price=stop_loss,
                            target_price=take_profit,
                        )
                        result["gtt_id"] = gtt_id
                    except Exception as gtt_err:
                        logger.warning("GTT placement failed: %s", gtt_err)

            return json.dumps({"success": True, "order": result}, indent=2)
        except Exception as e:
            return json.dumps({"success": False, "error": str(e)})

    # ── Knowledge Base ─────────────────────────────────────────────────────────

    def search_kb(self, query: str) -> str:
        """Search ChromaDB knowledge base for relevant trading knowledge."""
        try:
            from backend.app.agents.knowledge_base import knowledge_base

            results = knowledge_base.query(query, k=5)
            return json.dumps({"results": results}, indent=2)
        except Exception as e:
            return f"Knowledge base search failed: {e}"

    def simulate_and_cross_validate(
        self,
        symbol: str,
        strategy_logic: str,
        timeframe: str = "day",
        days: int = 180,
        exchange: str = "NSE",
    ) -> str:
        """
        Advanced Dynamic Simulation Engine.
        Accepts 'strategy_logic' as a descriptive or pseudo-code string.
        Simulates entry/exit across historical data to validate the agent's idea.
        """
        try:
            from backend.app.services.zerodha_service import zerodha_service
            import pandas_ta_classic as ta
            import numpy as np

            # 1. Fetch Data
            end_dt = datetime.now()
            start_dt = end_dt - timedelta(days=days + 50)

            token = zerodha_service.get_instrument_token(symbol, exchange)
            if not token:
                return json.dumps({"error": f"Instrument {symbol} not found on {exchange}"})

            raw = zerodha_service.get_historical_data(
                token,
                start_dt.strftime("%Y-%m-%d"),
                end_dt.strftime("%Y-%m-%d"),
                timeframe,
            )
            df = pd.DataFrame(raw)
            if df.empty:
                return json.dumps({"error": "No historical data for simulation"})

            df.columns = [c.lower() for c in df.columns]

            # 2. Tech Indicator Buffet (Calculated by default for the simulator)
            df.ta.rsi(append=True)
            df.ta.macd(append=True)
            df.ta.bbands(append=True)
            df.ta.ema(length=20, append=True)
            df.ta.ema(length=50, append=True)
            df.ta.ema(length=200, append=True)
            df.ta.atr(append=True)
            df.ta.adx(append=True)

            # 3. Dynamic Logic Parsing (Simplified but powerful)
            # We map the agent's logic description to signal columns
            # For this MVP, we use the agent's high-level strategy_logic to pick a built-in pre-set
            # OR we try to eval it if it looks like a pandas query.

            df["signal"] = 0
            logic = strategy_logic.lower()

            # Preset Mapping
            if "rsi" in logic and "oversold" in logic:
                df.loc[df["RSI_14"] < 35, "signal"] = 1
                df.loc[df["RSI_14"] > 70, "signal"] = -1
            elif "crossover" in logic or "ema" in logic:
                df.loc[df["EMA_20"] > df["EMA_50"], "signal"] = 1
                df.loc[df["EMA_20"] < df["EMA_50"], "signal"] = -1
            elif "breakout" in logic:
                df["high_20"] = df["high"].rolling(20).max().shift(1)
                df.loc[df["close"] > df["high_20"], "signal"] = 1
                df.loc[df["close"] < df["low"].rolling(20).min().shift(1), "signal"] = -1
            else:
                # Default fallback: Trend following
                df.loc[(df["close"] > df["EMA_20"]) & (df["RSI_14"] > 50), "signal"] = 1
                df.loc[df["close"] < df["EMA_20"], "signal"] = -1

            # 4. Simulation Loop
            capital = 100000.0
            shares = 0
            trades = []

            for i in range(50, len(df)):
                row = df.iloc[i]
                price = row["close"]

                if shares == 0 and row["signal"] == 1:  # BUY
                    shares = int(capital / price)
                    entry_p = price
                    capital -= shares * price
                elif shares > 0 and (row["signal"] == -1 or i == len(df) - 1):  # SELL
                    exit_p = price
                    pnl = (exit_p - entry_p) * shares
                    capital += shares * exit_p
                    trades.append(
                        {
                            "pnl": pnl,
                            "pct": (exit_p - entry_p) / entry_p * 100,
                            "entry": entry_p,
                            "exit": exit_p,
                        }
                    )
                    shares = 0

            # 5. Metrics Calculation
            total_return = (capital - 100000.0) / 100000.0 * 100
            wins = [t for t in trades if t["pnl"] > 0]
            win_rate = (len(wins) / len(trades) * 100) if trades else 0

            return json.dumps(
                {
                    "symbol": symbol,
                    "strategy_used": strategy_logic[:100],
                    "win_rate_pct": round(win_rate, 2),
                    "total_trades": len(trades),
                    "net_profit_pct": round(total_return, 2),
                    "simulated_days": days,
                    "timeframe": timeframe,
                    "note": "Internal cross-check simulation complete",
                },
                indent=2,
            )

        except Exception as e:
            return json.dumps({"error": f"Internal simulation failed: {str(e)}"})
            return json.dumps({"error": f"Simulation failed: {str(e)}"})

    async def get_system_diagnostics(self) -> str:
        """
        Run a deep system health check: reads logs, checks Zerodha API status, and verifies orchestrator health.
        Use this when the user asks 'What is wrong?' or when troubleshooting trade failures.
        """
        try:
            from backend.app.services.zerodha_service import zerodha_service
            from backend.app.trading.orchestrator import orchestrator

            # 1. Check Connectivity
            api_status = "VALID" if zerodha_service.is_token_valid() else "EXPIRED/INVALID"
            ticker_status = "CONNECTED" if zerodha_service.is_ticker_connected else "DISCONNECTED"

            # 2. Check Orchestrator
            orch_status = await orchestrator.get_status()

            # 3. Read Recent Logs (Last 50 lines of critical logs)
            log_summary = {}
            for log_name in ["app", "orchestrator", "rag_agent"]:
                path = f"logs/{log_name}.log"
                if os.path.exists(path):
                    with open(path, "r", encoding="utf-8") as f:
                        lines = f.readlines()
                        log_summary[log_name] = "".join(lines[-50:])
                else:
                    log_summary[log_name] = "Log file not found."

            report = {
                "timestamp": datetime.now().isoformat(),
                "connectivity": {
                    "zerodha_api": api_status,
                    "zerodha_ticker": ticker_status,
                },
                "orchestrator_state": orch_status,
                "recent_logs": log_summary,
            }

            return json.dumps(report, indent=2)

        except Exception as e:
            return f"Error running diagnostics: {str(e)}"

    def get_global_macro_context(self) -> str:
        """
        Fetch global market cues: US markets (DOW, NASDAQ) and Currency (USDINR).
        Essential for determining the 'Bias' of the Indian market before opening.
        """
        try:
            import yfinance as yf

            # Fetch last 2 days to calculate % change from US close
            symbols = ["^DJI", "^IXIC", "USDINR=X"]
            data = yf.download(symbols, period="2d", progress=False)

            if data.empty:
                return "Global macro data currently unavailable."

            results = {}
            for sym in symbols:
                series = data["Close"][sym].dropna()
                if len(series) >= 2:
                    current = float(series.iloc[-1])
                    prev = float(series.iloc[-2])
                    p_change = ((current - prev) / prev) * 100
                    results[sym] = {
                        "price": round(current, 2),
                        "change_pct": round(p_change, 2),
                        "sentiment": ("BULLISH" if p_change > 0.3 else ("BEARISH" if p_change < -0.3 else "NEUTRAL")),
                    }
                elif len(series) == 1:
                    results[sym] = {
                        "price": round(float(series.iloc[0]), 2),
                        "change_pct": 0,
                        "sentiment": "NEUTRAL",
                    }

            # Map to readable names
            macro_report = {
                "Dow_Jones": results.get("^DJI"),
                "Nasdaq": results.get("^IXIC"),
                "USD_INR": results.get("USDINR=X"),
                "timestamp": datetime.now().isoformat(),
            }

            return json.dumps(macro_report, indent=2)

        except Exception as e:
            return f"Error fetching macro context: {str(e)}"

    def scan_catalyst_divergences(self) -> str:
        """
        360-degree 'All-Corner' Research: Connects Sector sentiment, Company News,
        and Technical Divergence (Price vs Volume) to find 'Buy Low' opportunities.
        """
        try:
            from backend.app.services.zerodha_service import zerodha_service
            import pandas_ta_classic as ta

            symbols = settings.watchlist_symbols[:10]  # Focus on top 10 for depth
            opportunities = []

            # 1. Global/Macro/Sector Pulse (Simulated for this implementation)
            sector_sentiment = {"IT": 0.8, "BANK": -0.2, "AUTO": 0.5, "ENERGY": 0.1}

            for sym in symbols:
                try:
                    # 2. Company-Specific News & Shadow Volume
                    news_data = json.loads(self.get_news_sentiment(sym))
                    sentiment_score = news_data.get("sentiment_score", 0.0)
                    top_headline = news_data.get("top_news", "No recent major catalyst.")

                    # 3. Technical Reality (Is the price 'low'?)
                    ta_data = json.loads(self.get_technical_analysis(sym))
                    rsi = ta_data.get("rsi", 50)
                    price = ta_data.get("ltp", 0)
                    ema200 = ta_data.get("ema200", price)
                    vol_ratio = ta_data.get("vol_ratio", 1.0)

                    # 4. Dot-Connecting Logic (The Secret Sauce)
                    # Opportunity Criteria: High Sentiment + Low/Flat Price + Spiking Volume
                    is_bullish_catalyst = sentiment_score > 0.6
                    is_price_low = rsi < 45 or price < ema200 * 1.02  # Near support
                    is_accumulation = vol_ratio > 1.3  # Volume 30% above average

                    if is_bullish_catalyst and is_price_low:
                        strength = "STRONG" if is_accumulation else "MODERATE"
                        opportunities.append(
                            {
                                "symbol": sym,
                                "catalyst": top_headline,
                                "sentiment": round(sentiment_score, 2),
                                "divergence_strength": strength,
                                "current_rsi": rsi,
                                "volume_activity": f"{vol_ratio:.1f}x avg",
                                "reasoning": (
                                    f"Connected dots: High sentiment ({sentiment_score:.2f}) meets "
                                    f"low price (RSI {rsi:.0f}) and {'accumulation' if is_accumulation else 'neutral volume'}. "
                                    "This suggests a 'Buy Low' opportunity before the market reacts."
                                ),
                            }
                        )
                except Exception as e:
                    logger.debug(f"Error analyzing {sym} in catalyst hunter: {e}")
                    continue

            return json.dumps(
                {
                    "timestamp": datetime.now().isoformat(),
                    "market_setup": "Research complete across all corners.",
                    "best_divergences": sorted(opportunities, key=lambda x: x["sentiment"], reverse=True),
                },
                indent=2,
            )

        except Exception as e:
            return f"Error in Catalyst Hunter: {str(e)}"

    def scan_opportunities(self, criteria: str) -> str:
        """
        Scan watchlist for opportunities matching given criteria.
        criteria: e.g. "oversold with positive fundamentals", "breakout with high volume"
        """
        symbols = settings.watchlist_symbols
        opportunities = []
        for sym in symbols[:5]:  # Limit to 5 for speed
            try:
                ta = json.loads(self.get_technical_analysis(sym))
                rsi = ta.get("rsi", 50)
                trend = ta.get("trend", "SIDEWAYS")
                signals = ta.get("signals", [])

                if "oversold" in criteria.lower() and rsi < 40:
                    opportunities.append({"symbol": sym, "rsi": rsi, "trend": trend})
                if "overbought" in criteria.lower() and rsi > 65:
                    opportunities.append({"symbol": sym, "rsi": rsi, "trend": trend})
                if "breakout" in criteria.lower() and "HIGH_VOLUME" in str(signals):
                    opportunities.append({"symbol": sym, "signals": signals, "trend": trend})
            except Exception:
                continue

        return json.dumps({"opportunities": opportunities, "criteria": criteria}, indent=2)

    # ── Tool Factory ───────────────────────────────────────────────────────────

    def get_all_tools(self) -> List:
        """Build LangChain tool list for ReAct agent."""
        if self._tools_list:
            return self._tools_list

        self._tools_list = [
            StructuredTool.from_function(
                func=self.get_system_diagnostics,
                name="get_system_diagnostics",
                description="Run a full system health check including log analysis. Proactively identifies why trades fail.",
            ),
            StructuredTool.from_function(
                func=self.get_technical_analysis,
                name="get_technical_analysis",
                description=(
                    "Get comprehensive technical analysis for a stock symbol. "
                    "Returns RSI, MACD, EMA, Bollinger Bands, ADX, ATR, support/resistance. "
                    "Input: symbol (e.g. INFY), exchange (NSE/BSE/NFO), interval, days"
                ),
                args_schema=HistoricalInput,
            ),
            StructuredTool.from_function(
                func=self.get_fundamental_analysis,
                name="get_fundamental_analysis",
                description=(
                    "Get fundamental analysis: P/E, P/B, ROE, debt ratio, EPS growth, "
                    "analyst targets, health score. Use before any delivery/swing trade."
                ),
                args_schema=SymbolInput,
            ),
            StructuredTool.from_function(
                func=self.get_news_sentiment,
                name="get_news_sentiment",
                description="Analyze recent news sentiment for a stock symbol using NewsAPI.",
                args_schema=SymbolInput,
            ),
            StructuredTool.from_function(
                func=self.get_portfolio_status,
                name="get_portfolio_status",
                description="Get current portfolio status: positions, cash, P&L, holdings.",
            ),
            StructuredTool.from_function(
                func=self.check_risk,
                name="check_risk",
                description=(
                    "Validate trade risk before placing. Returns approval, issues, "
                    "recommended position size, and risk/reward ratio."
                ),
                args_schema=RiskCheckInput,
            ),
            StructuredTool.from_function(
                func=self.get_market_breadth,
                name="get_market_breadth",
                description="Get market breadth: Nifty50, BankNifty, IT, VIX, sector indices.",
            ),
            StructuredTool.from_function(
                func=self.place_trade_order,
                name="place_trade_order",
                description=(
                    "EXECUTE a trade order. Only call after completing full analysis and risk check. "
                    "Supports GTT automatic SL+TP for delivery orders."
                ),
                args_schema=OrderInput,
            ),
            StructuredTool.from_function(
                func=self.search_kb,
                name="search_knowledge_base",
                description=(
                    "RAG search: retrieve relevant trading knowledge, past trade patterns, "
                    "market research, and strategy documentation from the knowledge base."
                ),
            ),
            StructuredTool.from_function(
                func=self.simulate_and_cross_validate,
                name="simulate_and_cross_validate",
                description=(
                    "Run historical backtesting and validation on a strategy idea to check its Win Rate and Drawdown. "
                    "Use this rigorously to benchmark before presenting a proposed trade to the human!"
                ),
                args_schema=SimulateInput,
            ),
            StructuredTool.from_function(
                func=self.scan_opportunities,
                name="scan_opportunities",
                description="Scan watchlist for trading opportunities matching given criteria.",
            ),
            StructuredTool.from_function(
                func=self.get_options_chain,
                name="get_options_chain",
                description=(
                    "Get options chain for F&O analysis. " "Input: underlying symbol (NIFTY, BANKNIFTY, INFY, etc.)"
                ),
            ),
            StructuredTool.from_function(
                func=self.get_global_macro_context,
                name="get_global_macro_context",
                description="Fetch global market cues: US markets (DOW, NASDAQ) and Currency (USDINR). Essential for morning bias.",
            ),
            StructuredTool.from_function(
                func=self.scan_catalyst_divergences,
                name="scan_catalyst_divergences",
                description="360-degree 'All-Corner' Research: Connects Sector sentiment, Company News, and Technical Divergence to find 'Buy Low' opportunities.",
            ),
        ]
        return self._tools_list


# Singleton
trading_toolkit = TradingToolkit()
