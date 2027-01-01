"""Momentum Strategy.

Multi-timeframe momentum convergence using RSI expansion, MACD histogram acceleration,
and Rate of Change (ROC).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict
import pandas as pd

from indian_quant_platform.data.models import MarketRegime, SignalType, TradeSignal
from indian_quant_platform.strategies.base import BaseStrategy


class MomentumStrategy(BaseStrategy):
    """Momentum strategy based on RSI bull zone, MACD histogram growth, and ROC."""

    def __init__(self, parameters: Dict[str, Any] | None = None) -> None:
        super().__init__(
            name="momentum",
            display_name="Momentum Convergence (RSI + MACD + ROC)",
            description="Exploits explosive momentum when RSI enters the bull zone (52-68) while MACD histogram accelerates.",
            parameters=parameters,
        )

    def get_default_parameters(self) -> Dict[str, Any]:
        return {
            "rsi_min": 52.0,
            "rsi_max": 68.0,
            "min_roc": 1.5,
            "atr_mult_sl": 2.0,
            "atr_mult_tp": 3.8,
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
        macd_hist = float(curr.get("macd_hist", 0.0))
        prev_macd_hist = float(prev.get("macd_hist", 0.0))
        roc = float(curr.get("roc10", 0.0))
        atr = float(curr.get("atr14", price * 0.015))

        rsi_min = float(self.parameters["rsi_min"])
        rsi_max = float(self.parameters["rsi_max"])
        min_roc = float(self.parameters["min_roc"])
        ts = curr.name if isinstance(curr.name, datetime) else datetime.now()

        # Bullish Momentum Acceleration
        if rsi_min <= rsi <= rsi_max and macd_hist > 0 and macd_hist > prev_macd_hist and roc >= min_roc:
            sl, tp = self.calculate_stops_and_targets(price, SignalType.BUY, atr)
            conf = min(92.0, 60.0 + roc * 3.0)
            reason = (
                f"Bullish Momentum: RSI ({rsi:.1f}) in optimal bull band [{rsi_min}-{rsi_max}], "
                f"MACD histogram accelerating ({macd_hist:.2f} > {prev_macd_hist:.2f}), 10-bar ROC={roc:.1f}%."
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

        # Bearish Momentum Breakdown
        elif rsi <= 45.0 and macd_hist < 0 and macd_hist < prev_macd_hist and roc <= -min_roc:
            sl, tp = self.calculate_stops_and_targets(price, SignalType.SELL, atr)
            conf = min(92.0, 60.0 + abs(roc) * 3.0)
            reason = (
                f"Bearish Momentum: RSI ({rsi:.1f}) broke down, MACD histogram expanding negative, ROC={roc:.1f}%."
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
            confidence_score=20.0,
            current_price=round(price, 2),
            suggested_entry=round(price, 2),
            suggested_stop_loss=round(price, 2),
            suggested_target=round(price, 2),
            reason=f"Momentum criteria not met: RSI={rsi:.1f}, ROC={roc:.1f}%.",
            market_regime=MarketRegime.SIDEWAYS,
        )
