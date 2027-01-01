"""
Portfolio Analytics Service
- Sharpe Ratio, Sortino Ratio, Calmar Ratio
- Max Drawdown, Drawdown curve
- CAGR, Win Rate, Profit Factor
- Portfolio vs Nifty benchmark comparison
- Market regime detection (Trending/Ranging/Volatile)
- Correlation matrix between positions
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass
import math

import numpy as np
import pandas as pd

from backend.app.core.logger import get_logger

logger = get_logger("analytics")


@dataclass
class PortfolioMetrics:
    total_trades: int
    win_rate: float
    profit_factor: float
    total_pnl: float
    avg_win: float
    avg_loss: float
    max_win: float
    max_loss: float
    sharpe_ratio: float
    sortino_ratio: float
    calmar_ratio: float
    max_drawdown_pct: float
    cagr: float
    expectancy: float  # avg P&L per trade


def compute_portfolio_metrics(trades: List[Dict]) -> PortfolioMetrics:
    """Compute comprehensive performance metrics from trade history."""
    if not trades:
        return PortfolioMetrics(0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)

    pnls = [float(t.get("pnl", t.get("net_pnl", 0))) for t in trades]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p <= 0]

    total_pnl = sum(pnls)
    win_rate = len(wins) / len(pnls) if pnls else 0
    avg_win = sum(wins) / len(wins) if wins else 0
    avg_loss = sum(losses) / len(losses) if losses else 0
    profit_factor = abs(avg_win * len(wins)) / abs(avg_loss * len(losses)) if losses and avg_loss != 0 else float("inf")
    expectancy = total_pnl / len(pnls) if pnls else 0

    # Daily P&L series for Sharpe/Sortino
    daily_pnl = pd.Series(pnls)
    returns_std = daily_pnl.std()
    returns_mean = daily_pnl.mean()

    # Sharpe (assuming 252 trading days/year, daily risk-free ≈ 0.065/252)
    risk_free_daily = 0.065 / 252
    sharpe = (returns_mean - risk_free_daily) / returns_std * math.sqrt(252) if returns_std > 0 else 0

    # Sortino (only downside std)
    downside = daily_pnl[daily_pnl < 0]
    sortino_std = downside.std() if len(downside) > 1 else 1
    sortino = (returns_mean - risk_free_daily) / sortino_std * math.sqrt(252) if sortino_std > 0 else 0

    # Max Drawdown from cumulative P&L
    cumulative = daily_pnl.cumsum()
    roll_max = cumulative.cummax()
    drawdowns = cumulative - roll_max
    max_drawdown = float(drawdowns.min())
    max_drawdown_pct = (max_drawdown / (roll_max.max() if roll_max.max() > 0 else 1)) * 100

    # CAGR — estimate from date range
    cagr = 0.0
    dates = [t.get("closed_at") or t.get("opened_at") for t in trades if t.get("closed_at") or t.get("opened_at")]
    if len(dates) >= 2:
        try:
            start = pd.to_datetime(min(dates))
            end = pd.to_datetime(max(dates))
            years = max((end - start).days / 365, 0.0001)
            initial = 100000  # assume 1L base
            final = initial + total_pnl
            if final > 0 and initial > 0:
                cagr = ((final / initial) ** (1 / years) - 1) * 100
        except Exception:
            pass

    # Calmar = CAGR / Max Drawdown %
    calmar = abs(cagr / max_drawdown_pct) if max_drawdown_pct != 0 else 0

    return PortfolioMetrics(
        total_trades=len(pnls),
        win_rate=round(win_rate * 100, 2),
        profit_factor=round(profit_factor, 2),
        total_pnl=round(total_pnl, 2),
        avg_win=round(avg_win, 2),
        avg_loss=round(avg_loss, 2),
        max_win=round(max(pnls), 2) if pnls else 0,
        max_loss=round(min(pnls), 2) if pnls else 0,
        sharpe_ratio=round(sharpe, 3),
        sortino_ratio=round(sortino, 3),
        calmar_ratio=round(calmar, 3),
        max_drawdown_pct=round(max_drawdown_pct, 2),
        cagr=round(cagr, 2),
        expectancy=round(expectancy, 2),
    )


def compute_drawdown_curve(trades: List[Dict]) -> List[Dict]:
    """Return daily cumulative P&L and drawdown for charting."""
    if not trades:
        return []
    pnls = [float(t.get("pnl", t.get("net_pnl", 0))) for t in trades]
    cumulative = np.cumsum(pnls).tolist()
    roll_max = np.maximum.accumulate(cumulative)
    drawdowns = (np.array(cumulative) - roll_max).tolist()

    dates = [t.get("closed_at", t.get("opened_at", ""))[:10] for t in trades]
    return [
        {"date": d, "cumulative_pnl": round(c, 2), "drawdown": round(dd, 2)}
        for d, c, dd in zip(dates, cumulative, drawdowns)
    ]


# ── Market Regime Detection ────────────────────────────────────────────────────


def detect_market_regime(df: pd.DataFrame) -> Dict:
    """
    Detect current market regime from OHLCV data.
    Returns: trending_up / trending_down / ranging / volatile / unknown
    """
    if df is None or len(df) < 50:
        return {"regime": "unknown", "confidence": 0, "reason": "Insufficient data"}

    df = df.copy()
    close = df["close"].astype(float)

    try:
        import pandas_ta_classic as ta

        # ADX — trend strength
        adx_df = ta.adx(df["high"].astype(float), df["low"].astype(float), close, length=14)
        adx = float(adx_df.iloc[-1, 0]) if adx_df is not None and len(adx_df.columns) > 0 else 20.0

        # EMA alignment
        ema20 = ta.ema(close, length=20)
        ema50 = ta.ema(close, length=50)
        ema200 = ta.ema(close, length=200) if len(close) >= 200 else None

        e20 = float(ema20.iloc[-1]) if ema20 is not None else close.iloc[-1]
        e50 = float(ema50.iloc[-1]) if ema50 is not None else close.iloc[-1]
        e200 = float(ema200.iloc[-1]) if ema200 is not None else close.iloc[-1]
        ltp = float(close.iloc[-1])

        # ATR-based volatility
        atr_series = ta.atr(df["high"].astype(float), df["low"].astype(float), close, length=14)
        atr = float(atr_series.iloc[-1]) if atr_series is not None else 0
        atr_pct = (atr / ltp * 100) if ltp > 0 else 0

        # Regime logic
        if atr_pct > 3.0:
            regime = "volatile"
            confidence = min(atr_pct / 5.0, 1.0)
            reason = f"High volatility — ATR {atr_pct:.1f}% of price"

        elif adx > 25:
            if ltp > e20 > e50:
                regime = "trending_up"
                confidence = min(adx / 60, 1.0)
                reason = f"Strong uptrend — ADX {adx:.0f}, price > EMA20 > EMA50"
            elif ltp < e20 < e50:
                regime = "trending_down"
                confidence = min(adx / 60, 1.0)
                reason = f"Strong downtrend — ADX {adx:.0f}, price < EMA20 < EMA50"
            else:
                regime = "ranging"
                confidence = 0.5
                reason = f"ADX {adx:.0f} but mixed EMAs — choppy trend"
        else:
            regime = "ranging"
            confidence = min((25 - adx) / 25, 1.0)
            reason = f"Ranging market — ADX {adx:.0f} < 25"

        # Best strategies for each regime
        strategy_map = {
            "trending_up": [
                "Momentum",
                "Breakout",
                "Bull Call Spread",
                "Moving Average Crossover",
            ],
            "trending_down": [
                "Short Momentum",
                "Bear Put Spread",
                "Sell CE",
                "Moving Average Crossover",
            ],
            "ranging": [
                "Iron Condor",
                "Short Straddle",
                "Short Strangle",
                "RSI Mean Reversion",
            ],
            "volatile": ["Long Straddle", "Long Strangle", "Breakout with wide stops"],
        }

        return {
            "regime": regime,
            "confidence": round(confidence, 2),
            "reason": reason,
            "adx": round(adx, 1),
            "atr_pct": round(atr_pct, 2),
            "ema20": round(e20, 2),
            "ema50": round(e50, 2),
            "ema200": round(e200, 2),
            "ltp": round(ltp, 2),
            "recommended_strategies": strategy_map.get(regime, []),
        }
    except Exception as e:
        logger.warning("Regime detection error: %s", e)
        return {"regime": "unknown", "confidence": 0, "reason": str(e)}


async def get_nifty_regime() -> Dict:
    """Get current Nifty50 market regime."""
    try:
        from backend.app.services.zerodha_service import zerodha_service
        from datetime import date, timedelta
        import pandas as pd

        token = zerodha_service.get_instrument_token("NIFTY 50", "NSE")
        if not token:
            # Fallback to yfinance
            import yfinance as yf

            df = yf.download("^NSEI", period="6mo", interval="1d", progress=False)
            if df is not None and not df.empty:
                df.columns = [c.lower() for c in df.columns]
                return detect_market_regime(df)
            return {"regime": "unknown", "confidence": 0, "reason": "Data unavailable"}

        to = date.today().strftime("%Y-%m-%d")
        from_ = (date.today() - timedelta(days=365)).strftime("%Y-%m-%d")
        raw = zerodha_service.get_historical_data(token, from_, to, "day")
        df = pd.DataFrame(raw) if raw else pd.DataFrame()
        return detect_market_regime(df)
    except Exception as e:
        return {"regime": "unknown", "confidence": 0, "reason": str(e)}


async def compare_vs_nifty(portfolio_returns: List[float], nifty_returns: List[float]) -> Dict:
    """Compare portfolio performance vs Nifty benchmark."""
    if not portfolio_returns or not nifty_returns:
        return {}
    p = np.array(portfolio_returns)
    n = np.array(nifty_returns[: len(p)])

    alpha = float(np.mean(p) - np.mean(n))  # excess return per period
    beta = float(np.cov(p, n)[0, 1] / np.var(n)) if np.var(n) > 0 else 1.0
    correlation = float(np.corrcoef(p, n)[0, 1]) if len(p) > 1 else 0.0

    return {
        "alpha": round(alpha * 252, 4),  # annualized
        "beta": round(beta, 3),
        "correlation": round(correlation, 3),
        "portfolio_cagr": round(float(np.mean(p)) * 252 * 100, 2),
        "nifty_cagr": round(float(np.mean(n)) * 252 * 100, 2),
        "outperformance": round((float(np.mean(p)) - float(np.mean(n))) * 252 * 100, 2),
    }
