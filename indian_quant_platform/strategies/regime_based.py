"""Market-Regime-Based Strategy Selection (Meta-Strategy).

Dynamically detects the current market regime and routes execution to the historically
optimal strategy family:
- BULLISH_TREND -> Trend Following / Momentum
- BEARISH_TREND -> Trend Following (Short/Defensive)
- SIDEWAYS -> Mean Reversion (Bollinger %B)
- LOW_VOLATILITY -> Breakout / Volatility Squeeze
- HIGH_VOLATILITY -> Capital Preservation (NO_TRADE or Tight Volatility Adjusted)
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict
import pandas as pd

from indian_quant_platform.data.models import MarketRegime, SignalType, TradeSignal
from indian_quant_platform.scanner.regime import MarketRegimeDetector
from indian_quant_platform.strategies.base import BaseStrategy
from indian_quant_platform.strategies.breakout import BreakoutStrategy
from indian_quant_platform.strategies.mean_reversion import MeanReversionStrategy
from indian_quant_platform.strategies.momentum import MomentumStrategy
from indian_quant_platform.strategies.trend_following import TrendFollowingStrategy
from indian_quant_platform.strategies.volatility_adjusted import VolatilityAdjustedStrategy


class RegimeBasedStrategy(BaseStrategy):
    """Adaptive meta-strategy selecting sub-strategies conditioned on real-time market regime."""

    def __init__(self, parameters: Dict[str, Any] | None = None) -> None:
        super().__init__(
            name="regime_based",
            display_name="Market Regime-Based Strategy Selector",
            description="Dynamically routes orders to Trend, Momentum, Breakout, or Mean Reversion based on detected regime.",
            parameters=parameters,
        )
        self.trend_strat = TrendFollowingStrategy()
        self.momentum_strat = MomentumStrategy()
        self.mean_rev_strat = MeanReversionStrategy()
        self.breakout_strat = BreakoutStrategy()
        self.vol_strat = VolatilityAdjustedStrategy()
        self.regime_detector = MarketRegimeDetector()

    def get_default_parameters(self) -> Dict[str, Any]:
        return {
            "high_vol_no_trade": True,
            "atr_mult_sl": 2.0,
            "atr_mult_tp": 3.5,
        }

    def evaluate_bar(
        self,
        df_ind: pd.DataFrame,
        bar_idx: int,
        symbol: str,
    ) -> TradeSignal:
        curr = df_ind.iloc[bar_idx]
        price = float(curr["close"])
        ts = curr.name if isinstance(curr.name, datetime) else datetime.now()

        # Slice historical sub-frame up to bar_idx to avoid look-ahead bias
        sub_df = df_ind.iloc[: bar_idx + 1]
        regime, reg_conf, reg_expl, _ = self.regime_detector.detect_regime(sub_df)

        high_vol_halt = bool(self.parameters.get("high_vol_no_trade", True))

        # 1. High Volatility Regime: Protect capital
        if regime == MarketRegime.HIGH_VOLATILITY:
            if high_vol_halt:
                return TradeSignal(
                    id=str(uuid.uuid4()),
                    symbol=symbol,
                    strategy_name=self.name,
                    timestamp=ts,
                    signal_type=SignalType.NO_TRADE,
                    confidence_score=reg_conf,
                    current_price=round(price, 2),
                    suggested_entry=round(price, 2),
                    suggested_stop_loss=round(price, 2),
                    suggested_target=round(price, 2),
                    reason=f"Risk Protection: High Volatility regime detected ({reg_expl}). Halting entries.",
                    market_regime=regime,
                )
            else:
                sig = self.vol_strat.evaluate_bar(df_ind, bar_idx, symbol)
                sig.strategy_name = self.name
                sig.reason = f"[Regime: High Volatility] {sig.reason}"
                return sig

        # 2. Bullish Trend: Delegate to Trend Following or Momentum
        elif regime == MarketRegime.BULLISH_TREND:
            sig = self.trend_strat.evaluate_bar(df_ind, bar_idx, symbol)
            if sig.signal_type == SignalType.NO_TRADE:
                sig = self.momentum_strat.evaluate_bar(df_ind, bar_idx, symbol)
            sig.strategy_name = self.name
            sig.reason = f"[Regime: Bullish Trend] {sig.reason}"
            return sig

        # 3. Bearish Trend: Delegate to Trend Following (Short/Exit)
        elif regime == MarketRegime.BEARISH_TREND:
            sig = self.trend_strat.evaluate_bar(df_ind, bar_idx, symbol)
            sig.strategy_name = self.name
            sig.reason = f"[Regime: Bearish Trend] {sig.reason}"
            return sig

        # 4. Low Volatility: Prime Breakout strategy
        elif regime == MarketRegime.LOW_VOLATILITY:
            sig = self.breakout_strat.evaluate_bar(df_ind, bar_idx, symbol)
            sig.strategy_name = self.name
            sig.reason = f"[Regime: Low Volatility / Squeeze] {sig.reason}"
            return sig

        # 5. Sideways / Consolidation: Delegate to Mean Reversion
        else:
            sig = self.mean_rev_strat.evaluate_bar(df_ind, bar_idx, symbol)
            sig.strategy_name = self.name
            sig.reason = f"[Regime: Sideways Range] {sig.reason}"
            return sig
