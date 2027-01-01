"""RSI Research Strategy.

Advanced RSI structural strategy: Centerline crossover (50 level) with dynamic
divergence confirmation and oversold zone exit.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict
import pandas as pd

from indian_quant_platform.data.models import MarketRegime, SignalType, TradeSignal
from indian_quant_platform.strategies.base import BaseStrategy


class RSIResearchStrategy(BaseStrategy):
    """RSI Strategy testing centerline (50) breakout and oversold rebound."""

    def __init__(self, parameters: Dict[str, Any] | None = None) -> None:
        super().__init__(
            name="rsi_research",
            display_name="RSI Research Lab (Centerline 50 Break + Zones)",
            description="Analyzes structural shifts in buyer/seller dominance via RSI 50 centerline transition.",
            parameters=parameters,
        )

    def get_default_parameters(self) -> Dict[str, Any]:
        return {
            "centerline": 50.0,
            "oversold_exit": 35.0,
            "overbought_exit": 65.0,
            "atr_mult_sl": 2.0,
            "atr_mult_tp": 3.0,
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
        rsi = float(curr.get("rsi14", 50.0))
        prev_rsi = float(prev.get("rsi14", 50.0))
        atr = float(curr.get("atr14", price * 0.015))

        center = float(self.parameters["centerline"])
        os_exit = float(self.parameters["oversold_exit"])
        ob_exit = float(self.parameters["overbought_exit"])
        ts = curr.name if isinstance(curr.name, datetime) else datetime.now()

        # Bullish Centerline Cross or Oversold Re-entry
        crossed_center_up = (prev_rsi <= center) and (rsi > center)
        bounced_oversold = (prev_rsi <= os_exit) and (rsi > os_exit)

        if crossed_center_up or bounced_oversold:
            sl, tp = self.calculate_stops_and_targets(price, SignalType.BUY, atr)
            conf = 75.0 if crossed_center_up else 82.0
            cond = "Crossed 50 Centerline" if crossed_center_up else f"Exited Oversold Zone (> {os_exit})"
            reason = f"Bullish RSI Shift: RSI ({rsi:.1f}) {cond}, confirming bullish momentum expansion."
            return TradeSignal(
                id=str(uuid.uuid4()),
                symbol=symbol,
                strategy_name=self.name,
                timestamp=ts,
                signal_type=SignalType.BUY,
                confidence_score=conf,
                current_price=round(price, 2),
                suggested_entry=round(price, 2),
                suggested_stop_loss=sl,
                suggested_target=tp,
                reason=reason,
                market_regime=MarketRegime.BULLISH_TREND,
                metadata={"rsi": rsi, "condition": cond},
            )

        # Bearish Centerline Cross or Overbought Re-entry
        crossed_center_down = (prev_rsi >= center) and (rsi < center)
        bounced_overbought = (prev_rsi >= ob_exit) and (rsi < ob_exit)

        if crossed_center_down or bounced_overbought:
            sl, tp = self.calculate_stops_and_targets(price, SignalType.SELL, atr)
            conf = 75.0 if crossed_center_down else 82.0
            cond = "Crossed below 50 Centerline" if crossed_center_down else f"Exited Overbought Zone (< {ob_exit})"
            reason = f"Bearish RSI Shift: RSI ({rsi:.1f}) {cond}, signaling breakdown in buying pressure."
            return TradeSignal(
                id=str(uuid.uuid4()),
                symbol=symbol,
                strategy_name=self.name,
                timestamp=ts,
                signal_type=SignalType.SELL,
                confidence_score=conf,
                current_price=round(price, 2),
                suggested_entry=round(price, 2),
                suggested_stop_loss=sl,
                suggested_target=tp,
                reason=reason,
                market_regime=MarketRegime.BEARISH_TREND,
                metadata={"rsi": rsi, "condition": cond},
            )

        return TradeSignal(
            id=str(uuid.uuid4()),
            symbol=symbol,
            strategy_name=self.name,
            timestamp=ts,
            signal_type=SignalType.NO_TRADE,
            confidence_score=20.0,
            current_price=round(price, 2),
            suggested_entry=round(price, 2),
            suggested_stop_loss=round(price, 2),
            suggested_target=round(price, 2),
            reason=f"RSI steady at {rsi:.1f} without threshold transition.",
            market_regime=MarketRegime.SIDEWAYS,
        )
