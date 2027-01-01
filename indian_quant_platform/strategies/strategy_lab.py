"""Strategy Lab and Strategy Registry.

Manages all 9 research strategies, provides parameter tuning, runs comparative
signal analysis, and persists strategy definitions to database.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional
import pandas as pd

from indian_quant_platform.data.database import DatabaseManager, get_db
from indian_quant_platform.data.models import TradeSignal
from indian_quant_platform.strategies.base import BaseStrategy
from indian_quant_platform.strategies.breakout import BreakoutStrategy
from indian_quant_platform.strategies.ema_crossover import EMACrossoverStrategy
from indian_quant_platform.strategies.mean_reversion import MeanReversionStrategy
from indian_quant_platform.strategies.momentum import MomentumStrategy
from indian_quant_platform.strategies.regime_based import RegimeBasedStrategy
from indian_quant_platform.strategies.rsi_research import RSIResearchStrategy
from indian_quant_platform.strategies.trend_following import TrendFollowingStrategy
from indian_quant_platform.strategies.volatility_adjusted import VolatilityAdjustedStrategy
from indian_quant_platform.strategies.volume_confirmed import VolumeConfirmedStrategy
from indian_quant_platform.strategies.custom_builder import CustomRuleStrategy

logger = logging.getLogger(__name__)


class StrategyLab:
    """Central registry and workbench for all trading strategies."""

    def __init__(self, db: Optional[DatabaseManager] = None) -> None:
        self.db = db or get_db()
        self._strategies: Dict[str, BaseStrategy] = {}
        self._register_default_strategies()
        self._sync_strategies_to_db()

    def _register_default_strategies(self) -> None:
        defaults = [
            TrendFollowingStrategy(),
            EMACrossoverStrategy(),
            MomentumStrategy(),
            BreakoutStrategy(),
            MeanReversionStrategy(),
            RSIResearchStrategy(),
            VolumeConfirmedStrategy(),
            VolatilityAdjustedStrategy(),
            RegimeBasedStrategy(),
            CustomRuleStrategy(),
        ]
        for s in defaults:
            self._strategies[s.name] = s

    def _sync_strategies_to_db(self) -> None:
        """Saves or updates strategies in the database strategies registry."""
        query = """
        INSERT INTO strategies (name, display_name, description, author, default_params_json, is_active)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(name) DO UPDATE SET
            display_name=excluded.display_name,
            description=excluded.description,
            default_params_json=excluded.default_params_json;
        """
        rows = [
            (
                s.name,
                s.display_name,
                s.description,
                "QuantResearch",
                json.dumps(s.get_default_parameters()),
                1,
            )
            for s in self._strategies.values()
        ]
        with self.db.transaction() as cur:
            cur.executemany(query, rows)

    def get_strategy(self, name: str) -> Optional[BaseStrategy]:
        return self._strategies.get(name)

    def get_all_strategies(self) -> List[BaseStrategy]:
        return list(self._strategies.values())

    def list_strategy_names(self) -> List[str]:
        return list(self._strategies.keys())

    def update_strategy_parameters(self, name: str, params: Dict[str, Any]) -> bool:
        """Updates parameters for an active strategy."""
        strat = self.get_strategy(name)
        if not strat:
            return False
        strat.parameters.update(params)
        return True

    def evaluate_all_strategies_latest(
        self,
        df_ohlcv: pd.DataFrame,
        symbol: str,
    ) -> List[TradeSignal]:
        """Evaluates latest bar across all 9 strategies."""
        signals: List[TradeSignal] = []
        for strat in self._strategies.values():
            try:
                sig = strat.generate_latest_signal(df_ohlcv, symbol)
                signals.append(sig)
            except Exception as e:
                logger.error(f"Strategy {strat.name} failed on {symbol}: {e}")
        return signals

    def save_signal_to_db(self, signal: TradeSignal) -> None:
        """Persists a trade signal to the signals table."""
        query = """
        INSERT INTO signals (id, symbol, timeframe, timestamp, strategy_name, signal_type, confidence_score,
                             current_price, suggested_entry, suggested_stop_loss, suggested_target,
                             reason, market_regime, metadata_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO NOTHING;
        """
        with self.db.transaction() as cur:
            cur.execute(
                query,
                (
                    signal.id,
                    signal.symbol,
                    "1d",
                    signal.timestamp.isoformat(),
                    signal.strategy_name,
                    signal.signal_type.value,
                    signal.confidence_score,
                    signal.current_price,
                    signal.suggested_entry,
                    signal.suggested_stop_loss,
                    signal.suggested_target,
                    signal.reason,
                    signal.market_regime.value,
                    json.dumps(signal.metadata),
                ),
            )
