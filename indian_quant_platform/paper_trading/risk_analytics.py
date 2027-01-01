"""Portfolio Correlation & Value-at-Risk (VaR) Analytics.

Computes 60-day return correlation matrix and 1-day 95% Value-at-Risk (VaR)
using NumPy/Pandas without external network dependencies.
"""

from __future__ import annotations

from typing import Any, Dict, List
import numpy as np
import pandas as pd

from indian_quant_platform.data.market_engine import MarketDataEngine


def compute_correlation_and_var(
    symbols: List[str],
    market_engine: MarketDataEngine,
    portfolio_value: float = 1_000_000.0,
    lookback_days: int = 90,
) -> Dict[str, Any]:
    """Computes return correlation matrix and equal-weighted 1-day 95% VaR."""
    target_syms = symbols[:10]
    price_series: Dict[str, pd.Series] = {}

    for sym in target_syms:
        df = market_engine.get_historical_dataframe(sym, lookback_days=lookback_days)
        if not df.empty and len(df) >= 20:
            price_series[sym] = df["close"]

    if len(price_series) < 2:
        return {
            "symbols": list(price_series.keys()),
            "matrix": [],
            "var_95_pct": 0.0,
            "var_95_inr": 0.0,
            "avg_correlation": 0.0,
        }

    prices_df = pd.DataFrame(price_series).dropna()
    returns_df = prices_df.pct_change().dropna()

    if returns_df.empty or len(returns_df) < 10:
        return {
            "symbols": list(price_series.keys()),
            "matrix": [],
            "var_95_pct": 0.0,
            "var_95_inr": 0.0,
            "avg_correlation": 0.0,
        }

    corr = returns_df.corr().round(2)
    syms_ordered = list(corr.columns)
    matrix = corr.values.tolist()

    # Average off-diagonal correlation
    n = len(syms_ordered)
    off_diag = [corr.values[i, j] for i in range(n) for j in range(n) if i != j]
    avg_corr = round(float(np.mean(off_diag)), 2) if off_diag else 0.0

    # Equal-weighted portfolio 1-day 95% Historical VaR
    port_returns = returns_df.mean(axis=1)
    var_95_pct = float(abs(np.percentile(port_returns, 5)) * 100.0)
    var_95_inr = float(portfolio_value * (var_95_pct / 100.0))

    return {
        "symbols": syms_ordered,
        "matrix": matrix,
        "var_95_pct": round(var_95_pct, 2),
        "var_95_inr": round(var_95_inr, 2),
        "avg_correlation": avg_corr,
    }
