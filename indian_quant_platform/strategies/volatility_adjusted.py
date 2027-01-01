"""Volatility-Adjusted Strategy.

Trades volatility expansion out of a Bollinger BandWidth squeeze with dynamic
volatility position sizing and adaptive ATR-scaled stop loss.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict
import pandas as pd

from indian_quant_platform.data.models import MarketRegime, SignalType, TradeSignal
from indian_quant_platform.strategies.base import BaseStrategy


class VolatilityAdjustedStrategy(BaseStrategy):
    """Volatility breakout following compression squeeze with adaptive ATR bounds."""

    def __init__(self, parameters: Dict[str, Any] | None = None) -> None:
        super().__init__(
            name="volatility_adjusted",
            display_name="Volatility-Adjusted Squeeze (BandWidth Expansion)",
            description="Detects low-volatility energy compression (squeeze) and enters on volatility expansion.",
            parameters=parameters,
        )

    def get_default_parameters(self) -> Dict[str, Any]:
        return {
            "squeeze_percentile": 25.0,
            "atr_mult_sl": 2.2,
            "atr_mult_tp": 4.5,
        }

    def evaluate_bar(
        self,
        df_ind: pd.DataFrame,
        bar_idx: int,
        symbol: str,
    ) -> TradeSignal:
        if bar_idx < 30:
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
                reason="Insufficient bars for volatility percentile lookback",
                market_regime=MarketRegime.UNKNOWN,
            )

        curr = df_ind.iloc[bar_idx]
        prev = df_ind.iloc[bar_idx - 1]

        price = float(curr["close"])
        bb_upper = float(curr.get("bb_upper", price * 1.02))
        bb_lower = float(curr.get("bb_lower", price * 0.98))
        bb_width = float(curr.get("bb_width", 0.04))
        prev_bb_width = float(prev.get("bb_width", 0.04))
        atr = float(curr.get("atr14", price * 0.015))

        # Lookback percentiles
        prior_bbw = df_ind["bb_width"].iloc[max(0, bar_idx - 60) : bar_idx].dropna()
        bbw_pct = (prior_bbw < bb_width).mean() * 100.0 if len(prior_bbw) > 0 else 50.0

        sqz_pct = float(self.parameters["squeeze_percentile"])
        ts = curr.name if isinstance(curr.name, datetime) else datetime.now()

        # Expansion out of squeeze to the upside
        if prev_bb_width <= (prior_bbw.quantile(sqz_pct / 100.0) if len(prior_bbw) > 0 else 0.03):
            if price > bb_upper and bb_width > prev_bb_width:
                sl, tp = self.calculate_stops_and_targets(price, SignalType.BUY, atr)
                conf = 85.0
                reason = (
                    f"Volatility Breakout: BandWidth expanding from {sqz_pct}th percentile squeeze "
                    f"({prev_bb_width:.3f} -> {bb_width:.3f}) with close above upper band (₹{bb_upper:.2f})."
                )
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
                    market_regime=MarketRegime.HIGH_VOLATILITY,
                    metadata={"bb_width": bb_width, "bb_upper": bb_upper},
                )
            elif price < bb_lower and bb_width > prev_bb_width:
                sl, tp = self.calculate_stops_and_targets(price, SignalType.SELL, atr)
                conf = 85.0
                reason = (
                    f"Volatility Breakdown: BandWidth expanding from squeeze with close below lower band (₹{bb_lower:.2f})."
                )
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
                    market_regime=MarketRegime.HIGH_VOLATILITY,
                    metadata={"bb_width": bb_width, "bb_lower": bb_lower},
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
            reason=f"Volatility in normal range (BandWidth {bbw_pct:.1f}th percentile).",
            market_regime=MarketRegime.SIDEWAYS,
        )
