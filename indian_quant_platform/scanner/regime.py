"""Market Regime Detection Engine.

Classifies market state into:
- BULLISH_TREND
- BEARISH_TREND
- SIDEWAYS
- HIGH_VOLATILITY
- LOW_VOLATILITY

Uses transparent, explainable quantitative indicators (ADX, Directional Movement,
EMA structural hierarchy, Bollinger BandWidth percentile, and ATR/price ratio).
"""

from __future__ import annotations

from typing import Dict, Tuple
import numpy as np
import pandas as pd

from indian_quant_platform.data.models import MarketRegime


class MarketRegimeDetector:
    """Classifies market regime from indicator series with transparent explanations."""

    @staticmethod
    def detect_regime(df_with_indicators: pd.DataFrame) -> Tuple[MarketRegime, float, str, Dict[str, float]]:
        """Analyzes recent bars to classify market condition.
        
        Returns:
            regime (MarketRegime): Detected state
            confidence (float): 0.0 to 100.0 score
            explanation (str): Human-readable breakdown of factors
            metrics (dict): Key metric values used in decision
        """
        if len(df_with_indicators) < 30:
            return MarketRegime.UNKNOWN, 0.0, "Insufficient historical data (< 30 bars)", {}

        latest = df_with_indicators.iloc[-1]
        close = latest["close"]
        ema20 = latest.get("ema20", close)
        ema50 = latest.get("ema50", close)
        ema200 = latest.get("ema200", close)
        adx = latest.get("adx14", 20.0)
        di_plus = latest.get("di_plus", 20.0)
        di_minus = latest.get("di_minus", 20.0)
        bb_width = latest.get("bb_width", 0.05)
        atr = latest.get("atr14", close * 0.015)
        hist_vol = latest.get("hist_vol20", 0.20)

        # Lookback percentiles for volatility context
        bb_widths = df_with_indicators["bb_width"].dropna()
        bbw_pct = (bb_widths < bb_width).mean() * 100.0 if len(bb_widths) > 0 else 50.0

        atr_pct = (atr / close) * 100.0

        metrics = {
            "adx": round(float(adx), 2),
            "di_plus": round(float(di_plus), 2),
            "di_minus": round(float(di_minus), 2),
            "bb_width_percentile": round(float(bbw_pct), 1),
            "atr_pct_of_price": round(float(atr_pct), 2),
            "hist_vol_pct": round(float(hist_vol * 100.0), 2),
            "ema50_vs_ema200_spread_pct": round(float((ema50 - ema200) / (ema200 + 1e-10) * 100.0), 2),
        }

        # 1. High Volatility Check
        if bbw_pct > 85.0 or hist_vol > 0.35 or atr_pct > 3.5:
            conf = min(95.0, max(60.0, bbw_pct))
            expl = (
                f"High Volatility Regime: Bollinger BandWidth in {bbw_pct:.1f}th percentile, "
                f"ATR is {atr_pct:.2f}% of price, and 20-day realized volatility is {hist_vol*100:.1f}%."
            )
            return MarketRegime.HIGH_VOLATILITY, round(conf, 1), expl, metrics

        # 2. Strong Bullish Trend
        is_bullish_ma = (close > ema20 > ema50) or (close > ema50 and ema50 > ema200)
        if is_bullish_ma and adx >= 22.0 and di_plus > di_minus:
            strength = min(100.0, 50.0 + (adx - 20.0) * 2.0 + (di_plus - di_minus))
            expl = (
                f"Bullish Trend: Price (₹{close:.2f}) above EMA20 (₹{ema20:.2f}) and EMA50 (₹{ema50:.2f}). "
                f"ADX at {adx:.1f} confirms strong directional momentum with DI+ ({di_plus:.1f}) dominant over DI- ({di_minus:.1f})."
            )
            return MarketRegime.BULLISH_TREND, round(strength, 1), expl, metrics

        # 3. Strong Bearish Trend
        is_bearish_ma = (close < ema20 < ema50) or (close < ema50 and ema50 < ema200)
        if is_bearish_ma and adx >= 22.0 and di_minus > di_plus:
            strength = min(100.0, 50.0 + (adx - 20.0) * 2.0 + (di_minus - di_plus))
            expl = (
                f"Bearish Trend: Price (₹{close:.2f}) below EMA20 (₹{ema20:.2f}) and EMA50 (₹{ema50:.2f}). "
                f"ADX at {adx:.1f} confirms downward trend with DI- ({di_minus:.1f}) leading DI+ ({di_plus:.1f})."
            )
            return MarketRegime.BEARISH_TREND, round(strength, 1), expl, metrics

        # 4. Low Volatility / Squeeze
        if bbw_pct < 20.0 and adx < 20.0:
            conf = 75.0 + (20.0 - bbw_pct)
            expl = (
                f"Low Volatility (Volatility Squeeze): Bollinger BandWidth compressed in {bbw_pct:.1f}th percentile "
                f"with ADX ({adx:.1f}) below 20, indicating potential energy coil prior to breakout."
            )
            return MarketRegime.LOW_VOLATILITY, round(conf, 1), expl, metrics

        # 5. Sideways / Consolidation
        conf = max(55.0, 100.0 - adx * 2.5)
        expl = (
            f"Sideways / Range-Bound: ADX ({adx:.1f}) < 22 indicates lack of directional momentum. "
            f"Price oscillating around moving averages without sustained trend."
        )
        return MarketRegime.SIDEWAYS, round(conf, 1), expl, metrics
