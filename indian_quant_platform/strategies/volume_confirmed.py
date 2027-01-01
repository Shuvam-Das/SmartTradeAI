"""Volume-Confirmed Movement Strategy.

Combines aggressive price range expansion (> 1.2 ATR candle) with massive institutional
volume (Relative Volume > 2.0) to follow institutional footprint.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict
import pandas as pd

from indian_quant_platform.data.models import MarketRegime, SignalType, TradeSignal
from indian_quant_platform.strategies.base import BaseStrategy


class VolumeConfirmedStrategy(BaseStrategy):
    """Institutional volume thrust: large directional candle backed by RVOL > 2.0."""

    def __init__(self, parameters: Dict[str, Any] | None = None) -> None:
        super().__init__(
            name="volume_confirmed",
            display_name="Volume-Confirmed Movement (Institutional Thrust)",
            description="Enters directional expansion candles (> 1.0 ATR body) confirmed by heavy volume (RVOL >= 2.0).",
            parameters=parameters,
        )

    def get_default_parameters(self) -> Dict[str, Any]:
        return {
            "min_rvol": 2.0,
            "min_body_atr_ratio": 1.0,
            "atr_mult_sl": 1.5,
            "atr_mult_tp": 3.0,
        }

    def evaluate_bar(
        self,
        df_ind: pd.DataFrame,
        bar_idx: int,
        symbol: str,
    ) -> TradeSignal:
        curr = df_ind.iloc[bar_idx]

        price = float(curr["close"])
        c_open = float(curr["open"])
        rvol = float(curr.get("rvol", 1.0))
        atr = float(curr.get("atr14", price * 0.015))

        body = abs(price - c_open)
        body_atr_ratio = body / (atr + 1e-10)

        min_rvol = float(self.parameters["min_rvol"])
        min_body_ratio = float(self.parameters["min_body_atr_ratio"])
        ts = curr.name if isinstance(curr.name, datetime) else datetime.now()

        # Bullish Institutional Thrust
        if price > c_open and rvol >= min_rvol and body_atr_ratio >= min_body_ratio:
            sl, tp = self.calculate_stops_and_targets(price, SignalType.BUY, atr)
            conf = min(96.0, 75.0 + (rvol - min_rvol) * 10.0)
            reason = (
                f"Bullish Volume Thrust: Candle body is {body_atr_ratio:.1f}x ATR with "
                f"RVOL={rvol:.2f} (> {min_rvol}), confirming institutional buying pressure."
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
                metadata={"rvol": rvol, "body_atr_ratio": body_atr_ratio},
            )

        # Bearish Institutional Liquidation
        elif price < c_open and rvol >= min_rvol and body_atr_ratio >= min_body_ratio:
            sl, tp = self.calculate_stops_and_targets(price, SignalType.SELL, atr)
            conf = min(96.0, 75.0 + (rvol - min_rvol) * 10.0)
            reason = (
                f"Bearish Volume Liquidation: Candle body is {body_atr_ratio:.1f}x ATR down with RVOL={rvol:.2f}."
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
                metadata={"rvol": rvol, "body_atr_ratio": body_atr_ratio},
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
            reason=f"Standard volume: RVOL={rvol:.2f} (< {min_rvol}) or small body.",
            market_regime=MarketRegime.SIDEWAYS,
        )
