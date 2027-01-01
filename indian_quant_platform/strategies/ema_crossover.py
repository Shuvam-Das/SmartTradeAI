"""EMA Crossover Strategy.

Fast dynamic crossover strategy (9 EMA crossing 20 EMA) with 50 EMA trend filter
and volume expansion confirmation.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict
import pandas as pd

from indian_quant_platform.data.models import MarketRegime, SignalType, TradeSignal
from indian_quant_platform.strategies.base import BaseStrategy


class EMACrossoverStrategy(BaseStrategy):
    """Fast EMA crossover (9/20) filtered by 50 EMA and relative volume."""

    def __init__(self, parameters: Dict[str, Any] | None = None) -> None:
        super().__init__(
            name="ema_crossover",
            display_name="EMA Crossover (9/20 EMA with Volume Filter)",
            description="Trades 9 EMA crosses over 20 EMA aligned with the 50 EMA trend direction.",
            parameters=parameters,
        )

    def get_default_parameters(self) -> Dict[str, Any]:
        return {
            "fast_ema": 9,
            "slow_ema": 20,
            "filter_ema": 50,
            "min_rvol": 1.0,
            "atr_mult_sl": 1.8,
            "atr_mult_tp": 3.2,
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
        ema9 = float(curr.get("ema9", price))
        ema20 = float(curr.get("ema20", price))
        ema50 = float(curr.get("ema50", price))
        prev_ema9 = float(prev.get("ema9", price))
        prev_ema20 = float(prev.get("ema20", price))
        rvol = float(curr.get("rvol", 1.0))
        atr = float(curr.get("atr14", price * 0.015))

        min_rvol = float(self.parameters["min_rvol"])
        ts = curr.name if isinstance(curr.name, datetime) else datetime.now()

        # Bullish Crossover: EMA 9 crosses above EMA 20, price > EMA 50
        bullish_cross = (prev_ema9 <= prev_ema20) and (ema9 > ema20)
        if bullish_cross and price > ema50 and rvol >= min_rvol:
            sl, tp = self.calculate_stops_and_targets(price, SignalType.BUY, atr)
            conf = min(90.0, 65.0 + (rvol - 1.0) * 15.0)
            reason = (
                f"Bullish EMA Cross: 9 EMA (₹{ema9:.2f}) crossed above 20 EMA (₹{ema20:.2f}) "
                f"with price above 50 EMA (₹{ema50:.2f}) and RVOL={rvol:.2f}."
            )
            return TradeSignal(
                id=str(uuid.uuid4()),
                symbol=symbol,
                strategy_name=self.name,
                timestamp=ts,
                signal_type=SignalType.BUY,
                confidence_score=round(conf, 1),
                current_price=round(price, 2),
                suggested_entry=round(price, 2),
                suggested_stop_loss=sl,
                suggested_target=tp,
                reason=reason,
                market_regime=MarketRegime.BULLISH_TREND,
            )

        # Bearish Crossover: EMA 9 crosses below EMA 20, price < EMA 50
        bearish_cross = (prev_ema9 >= prev_ema20) and (ema9 < ema20)
        if bearish_cross and price < ema50 and rvol >= min_rvol:
            sl, tp = self.calculate_stops_and_targets(price, SignalType.SELL, atr)
            conf = min(90.0, 65.0 + (rvol - 1.0) * 15.0)
            reason = (
                f"Bearish EMA Cross: 9 EMA crossed below 20 EMA with price below 50 EMA and RVOL={rvol:.2f}."
            )
            return TradeSignal(
                id=str(uuid.uuid4()),
                symbol=symbol,
                strategy_name=self.name,
                timestamp=ts,
                signal_type=SignalType.SELL,
                confidence_score=round(conf, 1),
                current_price=round(price, 2),
                suggested_entry=round(price, 2),
                suggested_stop_loss=sl,
                suggested_target=tp,
                reason=reason,
                market_regime=MarketRegime.BEARISH_TREND,
            )

        return TradeSignal(
            id=str(uuid.uuid4()),
            symbol=symbol,
            strategy_name=self.name,
            timestamp=ts,
            signal_type=SignalType.NO_TRADE,
            confidence_score=25.0,
            current_price=round(price, 2),
            suggested_entry=round(price, 2),
            suggested_stop_loss=round(price, 2),
            suggested_target=round(price, 2),
            reason="No crossover detected on current bar.",
            market_regime=MarketRegime.SIDEWAYS,
        )
