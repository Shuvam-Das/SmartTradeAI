"""Dynamic User-Configurable Quantitative Strategy Builder.

Allows traders to compose custom entry/exit rules in the UI (EMA trend filter,
RSI band, minimum RVOL, minimum ADX, ATR Stop-Loss & Target multipliers)
while preserving zero look-ahead bias and RiskManager guardrails.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict
import pandas as pd

from indian_quant_platform.data.models import MarketRegime, SignalType, TradeSignal
from indian_quant_platform.strategies.base import BaseStrategy


class CustomRuleStrategy(BaseStrategy):
    """Dynamic rule-based strategy configurable at runtime from the Strategy Lab UI."""

    def __init__(self, parameters: Dict[str, Any] | None = None) -> None:
        super().__init__(
            name="custom_builder",
            display_name="Custom Strategy Builder (Dynamic Screener Rules)",
            description="User-configured multi-factor rule engine combining trend EMA, RSI band, RVOL, ADX, and ATR stops.",
            parameters=parameters,
        )

    def get_default_parameters(self) -> Dict[str, Any]:
        return {
            "trend_ema": 50,       # 20, 50, 200, or 0 (none)
            "min_rsi": 45.0,
            "max_rsi": 70.0,
            "min_rvol": 1.2,
            "min_adx": 18.0,
            "require_macd_positive": True,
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
        rsi = float(curr.get("rsi14", 50.0))
        rvol = float(curr.get("rvol", 1.0))
        adx = float(curr.get("adx14", 20.0))
        macd_hist = float(curr.get("macd_hist", 0.0))
        atr = float(curr.get("atr14", price * 0.015))

        trend_ema = int(self.parameters.get("trend_ema", 50))
        min_rsi = float(self.parameters.get("min_rsi", 45.0))
        max_rsi = float(self.parameters.get("max_rsi", 70.0))
        min_rvol = float(self.parameters.get("min_rvol", 1.2))
        min_adx = float(self.parameters.get("min_adx", 18.0))
        req_macd = bool(self.parameters.get("require_macd_positive", True))

        ema_col = f"ema{trend_ema}" if trend_ema in (9, 20, 50, 200) else None
        ema_val = float(curr.get(ema_col, price)) if ema_col else price
        trend_ok = (price > ema_val) if ema_col else True

        ts = curr.name if isinstance(curr.name, datetime) else datetime.now()

        rsi_ok = min_rsi <= rsi <= max_rsi
        rvol_ok = rvol >= min_rvol
        adx_ok = adx >= min_adx
        macd_ok = (macd_hist > 0) if req_macd else True

        if trend_ok and rsi_ok and rvol_ok and adx_ok and macd_ok:
            sl, tp = self.calculate_stops_and_targets(price, SignalType.BUY, atr)
            conf = min(95.0, 60.0 + (rvol - 1.0) * 15.0 + max(0.0, adx - 18.0))
            reason = (
                f"Custom Rule Match: Price ₹{price:.2f} > EMA{trend_ema} (₹{ema_val:.2f}), "
                f"RSI {rsi:.1f} in [{min_rsi}-{max_rsi}], RVOL {rvol:.2f} >= {min_rvol}, ADX {adx:.1f} >= {min_adx}."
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
                metadata={"ema": ema_val, "rsi": rsi, "rvol": rvol, "adx": adx},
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
            reason=f"Custom criteria not met (RSI={rsi:.1f}, RVOL={rvol:.2f}, ADX={adx:.1f}).",
            market_regime=MarketRegime.SIDEWAYS,
        )
