"""Mean Reversion Strategy.

Capitalizes on statistical overextension away from the mean using Bollinger Bands (%B < 0.05
or > 0.95) combined with extreme RSI oversold/overbought readings.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict
import pandas as pd

from indian_quant_platform.data.models import MarketRegime, SignalType, TradeSignal
from indian_quant_platform.strategies.base import BaseStrategy


class MeanReversionStrategy(BaseStrategy):
    """Mean Reversion trading extreme band touches and oversold/overbought conditions."""

    def __init__(self, parameters: Dict[str, Any] | None = None) -> None:
        super().__init__(
            name="mean_reversion",
            display_name="Mean Reversion (Bollinger %B + RSI Oversold)",
            description="Enters counter-trend when price pierces the outer Bollinger Band with extreme RSI divergence.",
            parameters=parameters,
        )

    def get_default_parameters(self) -> Dict[str, Any]:
        return {
            "rsi_oversold": 32.0,
            "rsi_overbought": 68.0,
            "pct_b_lower": 0.08,
            "pct_b_upper": 0.92,
            "atr_mult_sl": 1.8,
            "atr_mult_tp": 2.5,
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
        bb_pct_b = float(curr.get("bb_pct_b", 0.5))
        bb_middle = float(curr.get("bb_middle", price))
        atr = float(curr.get("atr14", price * 0.015))

        rsi_os = float(self.parameters["rsi_oversold"])
        rsi_ob = float(self.parameters["rsi_overbought"])
        pct_b_l = float(self.parameters["pct_b_lower"])
        pct_b_u = float(self.parameters["pct_b_upper"])
        ts = curr.name if isinstance(curr.name, datetime) else datetime.now()

        # Oversold Reversal (BUY)
        if (bb_pct_b <= pct_b_l or rsi <= rsi_os) and rsi > prev_rsi:
            sl, _ = self.calculate_stops_and_targets(price, SignalType.BUY, atr)
            # Take profit set near the 20-period moving average (reversion to mean)
            tp = round(max(bb_middle, price + atr * 1.5), 2)
            conf = min(92.0, 70.0 + (rsi_os - rsi) * 2.0)
            reason = (
                f"Oversold Mean Reversion: Bollinger %B ({bb_pct_b:.2f}) at lower band and "
                f"RSI ({rsi:.1f}) curled up from oversold. Targeting mean (20 MA ₹{bb_middle:.2f})."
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
                market_regime=MarketRegime.SIDEWAYS,
                metadata={"bb_middle": bb_middle, "bb_pct_b": bb_pct_b},
            )

        # Overbought Reversal (SELL / Short)
        elif (bb_pct_b >= pct_b_u or rsi >= rsi_ob) and rsi < prev_rsi:
            sl, _ = self.calculate_stops_and_targets(price, SignalType.SELL, atr)
            tp = round(min(bb_middle, price - atr * 1.5), 2)
            conf = min(92.0, 70.0 + (rsi - rsi_ob) * 2.0)
            reason = (
                f"Overbought Mean Reversion: Bollinger %B ({bb_pct_b:.2f}) at upper band and "
                f"RSI ({rsi:.1f}) curled down from overbought. Targeting mean (20 MA ₹{bb_middle:.2f})."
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
                market_regime=MarketRegime.SIDEWAYS,
                metadata={"bb_middle": bb_middle, "bb_pct_b": bb_pct_b},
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
            reason=f"Price near equilibrium: %B={bb_pct_b:.2f}, RSI={rsi:.1f}.",
            market_regime=MarketRegime.SIDEWAYS,
        )
