"""Donchian Breakout Strategy.

Identifies breakouts above 20-day highs or below 20-day lows confirmed by heavy institutional
volume (Relative Volume > 1.5).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict
import pandas as pd

from indian_quant_platform.data.models import MarketRegime, SignalType, TradeSignal
from indian_quant_platform.strategies.base import BaseStrategy


class BreakoutStrategy(BaseStrategy):
    """20-day high/low breakout with volume surge confirmation."""

    def __init__(self, parameters: Dict[str, Any] | None = None) -> None:
        super().__init__(
            name="breakout",
            display_name="Donchian Channel Breakout (20-day High + RVOL)",
            description="Enters on 20-day high breakouts with institutional volume surge (RVOL > 1.5).",
            parameters=parameters,
        )

    def get_default_parameters(self) -> Dict[str, Any]:
        return {
            "channel_period": 20,
            "min_rvol": 1.5,
            "atr_mult_sl": 1.5,
            "atr_mult_tp": 3.5,
        }

    def evaluate_bar(
        self,
        df_ind: pd.DataFrame,
        bar_idx: int,
        symbol: str,
    ) -> TradeSignal:
        period = int(self.parameters["channel_period"])
        if bar_idx < period + 1:
            price = float(df_ind.iloc[bar_idx]["close"])
            return TradeSignal(
                id=str(uuid.uuid4()),
                symbol=symbol,
                strategy_name=self.name,
                timestamp=datetime.now(),
                signal_type=SignalType.NO_TRADE,
                confidence_score=0.0,
                current_price=price,
                suggested_entry=price,
                suggested_stop_loss=price,
                suggested_target=price,
                reason="Insufficient bars for Donchian channel lookback",
                market_regime=MarketRegime.UNKNOWN,
            )

        curr = df_ind.iloc[bar_idx]
        price = float(curr["close"])
        high = float(curr["high"])
        low = float(curr["low"])
        rvol = float(curr.get("rvol", 1.0))
        atr = float(curr.get("atr14", price * 0.015))

        # Lookback window excluding current bar to avoid look-ahead bias
        prior_window = df_ind.iloc[bar_idx - period : bar_idx]
        highest_high = float(prior_window["high"].max())
        lowest_low = float(prior_window["low"].min())

        min_rvol = float(self.parameters["min_rvol"])
        ts = curr.name if isinstance(curr.name, datetime) else datetime.now()

        # Bullish Breakout
        if high > highest_high and price >= highest_high and rvol >= min_rvol:
            sl, tp = self.calculate_stops_and_targets(price, SignalType.BUY, atr)
            conf = min(95.0, 70.0 + (rvol - min_rvol) * 12.0)
            reason = (
                f"Bullish Breakout: Price (₹{price:.2f}) pierced {period}-day high (₹{highest_high:.2f}) "
                f"with RVOL={rvol:.2f} (> {min_rvol}) confirming institutional accumulation."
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
                metadata={"highest_high": highest_high, "rvol": rvol},
            )

        # Bearish Breakdown
        elif low < lowest_low and price <= lowest_low and rvol >= min_rvol:
            sl, tp = self.calculate_stops_and_targets(price, SignalType.SELL, atr)
            conf = min(95.0, 70.0 + (rvol - min_rvol) * 12.0)
            reason = (
                f"Bearish Breakdown: Price broke {period}-day low (₹{lowest_low:.2f}) with RVOL={rvol:.2f}."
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
                metadata={"lowest_low": lowest_low, "rvol": rvol},
            )

        return TradeSignal(
            id=str(uuid.uuid4()),
            symbol=symbol,
            strategy_name=self.name,
            timestamp=ts,
            signal_type=SignalType.NO_TRADE,
            confidence_score=15.0,
            current_price=round(price, 2),
            suggested_entry=round(price, 2),
            suggested_stop_loss=round(price, 2),
            suggested_target=round(price, 2),
            reason=f"Inside range [₹{lowest_low:.2f} - ₹{highest_high:.2f}] or RVOL={rvol:.2f} insufficient.",
            market_regime=MarketRegime.SIDEWAYS,
        )
