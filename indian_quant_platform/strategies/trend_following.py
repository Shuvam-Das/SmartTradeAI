"""Trend Following Strategy.

Identifies major macro trends using dual moving average alignment (50 EMA & 200 EMA)
combined with the Average Directional Index (ADX) filter to avoid chop.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict
import pandas as pd

from indian_quant_platform.data.models import MarketRegime, SignalType, TradeSignal
from indian_quant_platform.strategies.base import BaseStrategy


class TrendFollowingStrategy(BaseStrategy):
    """Trend Following using 50/200 EMA structure and ADX > 22 trend confirmation."""

    def __init__(self, parameters: Dict[str, Any] | None = None) -> None:
        super().__init__(
            name="trend_following",
            display_name="Trend Following (50/200 EMA + ADX)",
            description="Captures sustained macro trends when price and 50 EMA align above 200 EMA with ADX confirmation.",
            parameters=parameters,
        )

    def get_default_parameters(self) -> Dict[str, Any]:
        return {
            "fast_ema": 50,
            "slow_ema": 200,
            "adx_threshold": 22.0,
            "atr_mult_sl": 2.5,
            "atr_mult_tp": 4.5,
        }

    def evaluate_bar(
        self,
        df_ind: pd.DataFrame,
        bar_idx: int,
        symbol: str,
    ) -> TradeSignal:
        curr = df_ind.iloc[bar_idx]
        prev = df_ind.iloc[bar_idx - 1]

        price = float(curr["close"])
        ema50 = float(curr.get("ema50", price))
        ema200 = float(curr.get("ema200", price))
        adx = float(curr.get("adx14", 20.0))
        di_plus = float(curr.get("di_plus", 20.0))
        di_minus = float(curr.get("di_minus", 20.0))
        atr = float(curr.get("atr14", price * 0.015))

        adx_thresh = float(self.parameters["adx_threshold"])
        ts = curr.name if isinstance(curr.name, datetime) else datetime.now()

        # Bullish Trend Entry
        if price > ema50 and ema50 > ema200 and adx >= adx_thresh and di_plus > di_minus:
            confidence = min(95.0, 50.0 + (adx - 20.0) * 2.0 + (di_plus - di_minus))
            sl, tp = self.calculate_stops_and_targets(price, SignalType.BUY, atr)
            reason = (
                f"Bullish Trend: Price (₹{price:.2f}) and 50 EMA (₹{ema50:.2f}) stacked above 200 EMA (₹{ema200:.2f}). "
                f"ADX={adx:.1f} (> {adx_thresh}) confirms trend momentum."
            )
            return TradeSignal(
                id=str(uuid.uuid4()),
                symbol=symbol,
                strategy_name=self.name,
                timestamp=ts,
                signal_type=SignalType.BUY,
                confidence_score=round(confidence, 1),
                current_price=round(price, 2),
                suggested_entry=round(price, 2),
                suggested_stop_loss=sl,
                suggested_target=tp,
                reason=reason,
                market_regime=MarketRegime.BULLISH_TREND,
                metadata={"adx": adx, "ema50": ema50, "ema200": ema200},
            )

        # Bearish Trend Entry (Simulated Short / Exit)
        elif price < ema50 and ema50 < ema200 and adx >= adx_thresh and di_minus > di_plus:
            confidence = min(95.0, 50.0 + (adx - 20.0) * 2.0 + (di_minus - di_plus))
            sl, tp = self.calculate_stops_and_targets(price, SignalType.SELL, atr)
            reason = (
                f"Bearish Trend: Price (₹{price:.2f}) and 50 EMA below 200 EMA. "
                f"ADX={adx:.1f} with DI- dominant confirms active downward trend."
            )
            return TradeSignal(
                id=str(uuid.uuid4()),
                symbol=symbol,
                strategy_name=self.name,
                timestamp=ts,
                signal_type=SignalType.SELL,
                confidence_score=round(confidence, 1),
                current_price=round(price, 2),
                suggested_entry=round(price, 2),
                suggested_stop_loss=sl,
                suggested_target=tp,
                reason=reason,
                market_regime=MarketRegime.BEARISH_TREND,
                metadata={"adx": adx, "ema50": ema50, "ema200": ema200},
            )

        return TradeSignal(
            id=str(uuid.uuid4()),
            symbol=symbol,
            strategy_name=self.name,
            timestamp=ts,
            signal_type=SignalType.NO_TRADE,
            confidence_score=30.0,
            current_price=round(price, 2),
            suggested_entry=round(price, 2),
            suggested_stop_loss=round(price, 2),
            suggested_target=round(price, 2),
            reason=f"No trend: ADX={adx:.1f} or EMAs not aligned in strong trend structure.",
            market_regime=MarketRegime.SIDEWAYS,
        )
