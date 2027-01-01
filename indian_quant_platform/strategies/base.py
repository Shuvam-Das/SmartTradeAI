"""Base abstract strategy class for quantitative research.

All research strategies must inherit from BaseStrategy and provide:
- Explicit entry and exit rules
- Configurable parameters
- BUY, SELL, and NO-TRADE signals
- ATR-based stop-loss and take-profit calculations
- Plain-language explanation for every generated signal
- Zero look-ahead bias
"""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
import pandas as pd

from indian_quant_platform.config.settings import settings
from indian_quant_platform.data.models import MarketRegime, SignalType, TradeSignal
from indian_quant_platform.indicators.technical import calculate_all_indicators


class BaseStrategy(ABC):
    """Abstract base class for all quantitative trading strategies."""

    def __init__(
        self,
        name: str,
        display_name: str,
        description: str,
        parameters: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.name = name
        self.display_name = display_name
        self.description = description
        self.parameters: Dict[str, Any] = parameters or self.get_default_parameters()

    @abstractmethod
    def get_default_parameters(self) -> Dict[str, Any]:
        """Returns default strategy hyperparameter dictionary."""
        pass

    def calculate_stops_and_targets(
        self,
        entry_price: float,
        side: SignalType,
        atr: float,
    ) -> Tuple[float, float]:
        """Calculates volatility-adjusted Stop-Loss and Take-Profit prices."""
        sl_mult = float(self.parameters.get("atr_mult_sl", settings.risk.atr_stop_multiplier))
        tp_mult = float(self.parameters.get("atr_mult_tp", settings.risk.atr_profit_multiplier))

        stop_dist = max(atr * sl_mult, entry_price * 0.005)  # Minimum 0.5% buffer
        target_dist = max(atr * tp_mult, entry_price * 0.010)

        if side == SignalType.BUY:
            sl = round(entry_price - stop_dist, 2)
            tp = round(entry_price + target_dist, 2)
        elif side == SignalType.SELL:
            sl = round(entry_price + stop_dist, 2)
            tp = round(entry_price - target_dist, 2)
        else:
            sl = entry_price
            tp = entry_price

        return sl, tp

    @abstractmethod
    def evaluate_bar(
        self,
        df_indicators: pd.DataFrame,
        bar_idx: int,
        symbol: str,
    ) -> TradeSignal:
        """Evaluates a single chronological bar up to bar_idx (zero look-ahead)."""
        pass

    def generate_all_signals(
        self,
        df_ohlcv: pd.DataFrame,
        symbol: str,
    ) -> List[TradeSignal]:
        """Computes indicators and evaluates signals chronologically across all historical bars."""
        if len(df_ohlcv) < 30:
            return []

        df_ind = calculate_all_indicators(df_ohlcv)
        signals: List[TradeSignal] = []

        # Start evaluation once enough bars exist for indicators (e.g. 35 bars)
        start_idx = min(35, len(df_ind) - 1)
        for i in range(start_idx, len(df_ind)):
            sig = self.evaluate_bar(df_ind, i, symbol)
            signals.append(sig)

        return signals

    def generate_latest_signal(
        self,
        df_ohlcv: pd.DataFrame,
        symbol: str,
    ) -> TradeSignal:
        """Generates real-time signal for the most recent completed bar."""
        if len(df_ohlcv) < 30:
            latest_price = float(df_ohlcv["close"].iloc[-1]) if len(df_ohlcv) > 0 else 0.0
            return TradeSignal(
                id=str(uuid.uuid4()),
                symbol=symbol,
                strategy_name=self.name,
                timestamp=datetime.now(),
                signal_type=SignalType.NO_TRADE,
                confidence_score=0.0,
                current_price=latest_price,
                suggested_entry=latest_price,
                suggested_stop_loss=latest_price,
                suggested_target=latest_price,
                reason="Insufficient historical bars for indicator calculation (< 30 bars)",
                market_regime=MarketRegime.UNKNOWN,
            )

        df_ind = calculate_all_indicators(df_ohlcv)
        return self.evaluate_bar(df_ind, len(df_ind) - 1, symbol)
