"""Walk-Forward Validation and Intelligent Strategy Ranking.

Implements chronological Out-Of-Sample (OOS) testing, parameter stability evaluation,
and institutional ranking that heavily penalizes:
1. Low trade count (< 15 trades)
2. Excessive maximum drawdown (> 15%)
3. Severe In-Sample to Out-Of-Sample performance decay (overfitting)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Dict, List, Optional
import pandas as pd

from indian_quant_platform.backtesting.engine import BacktestEngine, BacktestResult
from indian_quant_platform.strategies.base import BaseStrategy

logger = logging.getLogger(__name__)


@dataclass
class StrategyScorecard:
    """Institutional evaluation card for a strategy."""
    strategy_name: str
    symbol: str
    in_sample_sharpe: float
    out_of_sample_sharpe: float
    out_of_sample_return_pct: float
    out_of_sample_drawdown_pct: float
    out_of_sample_win_rate_pct: float
    out_of_sample_profit_factor: float
    out_of_sample_trades: int
    overfit_penalty_score: float  # 0 to 100 penalty
    final_composite_rank_score: float  # Higher is better
    verdict: str  # APPROVED, CAUTION, REJECTED (OVERFIT), INSUFFICIENT_TRADES


class WalkForwardValidator:
    """Executes chronological rolling or anchored walk-forward splits."""

    def __init__(
        self,
        in_sample_ratio: float = 0.70,
        min_trades_required: int = 15,
    ) -> None:
        self.in_sample_ratio = in_sample_ratio
        self.min_trades = min_trades_required
        self.engine = BacktestEngine()

    def validate_strategy(
        self,
        strategy: BaseStrategy,
        df_ohlcv: pd.DataFrame,
        symbol: str,
    ) -> StrategyScorecard:
        """Splits data chronologically into 70% In-Sample (IS) and 30% Out-Of-Sample (OOS)."""
        n = len(df_ohlcv)
        if n < 80:
            return StrategyScorecard(
                strategy_name=strategy.name,
                symbol=symbol,
                in_sample_sharpe=0.0,
                out_of_sample_sharpe=0.0,
                out_of_sample_return_pct=0.0,
                out_of_sample_drawdown_pct=0.0,
                out_of_sample_win_rate_pct=0.0,
                out_of_sample_profit_factor=0.0,
                out_of_sample_trades=0,
                overfit_penalty_score=100.0,
                final_composite_rank_score=0.0,
                verdict="REJECTED (INSUFFICIENT DATA)",
            )

        split_idx = int(n * self.in_sample_ratio)
        df_is = df_ohlcv.iloc[:split_idx]
        df_oos = df_ohlcv.iloc[split_idx:]

        # Run In-Sample
        res_is = self.engine.run_backtest(strategy, df_is, symbol)
        # Run Out-Of-Sample
        res_oos = self.engine.run_backtest(strategy, df_oos, symbol)

        is_sharpe = res_is.metrics.sharpe_ratio
        oos_sharpe = res_oos.metrics.sharpe_ratio
        oos_trades = res_oos.metrics.total_trades
        oos_dd = res_oos.metrics.max_drawdown_pct
        oos_ret = res_oos.metrics.total_return_pct
        oos_pf = res_oos.metrics.profit_factor
        oos_wr = res_oos.metrics.win_rate_pct

        # Overfit and Instability Penalties
        penalty = 0.0

        # 1. Low trade count penalty
        if oos_trades < self.min_trades:
            penalty += (self.min_trades - oos_trades) * 4.0

        # 2. Performance degradation penalty (IS vs OOS)
        if is_sharpe > 0.5:
            if oos_sharpe < 0:
                penalty += 40.0
            elif oos_sharpe < (is_sharpe * 0.5):
                penalty += 25.0

        # 3. Drawdown penalty
        if oos_dd > 15.0:
            penalty += min(35.0, (oos_dd - 15.0) * 2.0)

        penalty = min(100.0, max(0.0, penalty))

        # Composite Ranking Score:
        # Base from OOS Sharpe + Profit Factor boost - Drawdown penalty - Overfit penalty
        base_score = max(0.0, oos_sharpe) * 30.0 + min(oos_pf, 3.0) * 15.0 + (oos_wr * 0.2)
        composite_score = max(0.0, base_score - (oos_dd * 0.8) - (penalty * 0.4))

        # Verdict assignment
        if oos_trades < 5:
            verdict = "INSUFFICIENT_TRADES"
        elif penalty > 60.0 or oos_sharpe < 0:
            verdict = "REJECTED (OVERFIT / NEGATIVE ALPHA)"
        elif penalty > 30.0:
            verdict = "CAUTION (HIGH DEGRADATION)"
        else:
            verdict = "APPROVED (ROBUST OOS PERFORMANCE)"

        return StrategyScorecard(
            strategy_name=strategy.name,
            symbol=symbol,
            in_sample_sharpe=round(is_sharpe, 2),
            out_of_sample_sharpe=round(oos_sharpe, 2),
            out_of_sample_return_pct=round(oos_ret, 2),
            out_of_sample_drawdown_pct=round(oos_dd, 2),
            out_of_sample_win_rate_pct=round(oos_wr, 1),
            out_of_sample_profit_factor=round(oos_pf, 2),
            out_of_sample_trades=oos_trades,
            overfit_penalty_score=round(penalty, 1),
            final_composite_rank_score=round(composite_score, 1),
            verdict=verdict,
        )

    def rank_strategies(
        self,
        strategies: List[BaseStrategy],
        df_ohlcv: pd.DataFrame,
        symbol: str,
    ) -> List[StrategyScorecard]:
        """Compares and ranks multiple strategies using Walk-Forward scorecards."""
        cards: List[StrategyScorecard] = []
        for strat in strategies:
            try:
                card = self.validate_strategy(strat, df_ohlcv, symbol)
                cards.append(card)
            except Exception as e:
                logger.error(f"Failed to walk-forward validate {strat.name}: {e}")

        # Rank descending by composite score
        cards.sort(key=lambda x: x.final_composite_rank_score, reverse=True)
        return cards

    def run_parameter_sensitivity(
        self,
        strategy: BaseStrategy,
        df_ohlcv: pd.DataFrame,
        symbol: str,
    ) -> Dict[str, object]:
        """Runs a 2D ATR Stop-Loss x Target-Profit sensitivity sweep returning a Sharpe matrix."""
        sl_vals = [1.5, 2.0, 2.5, 3.0]
        tp_vals = [2.5, 3.5, 4.5, 5.5]
        orig_params = dict(strategy.parameters)
        matrix = []
        try:
            for sl in sl_vals:
                row = []
                for tp in tp_vals:
                    strategy.parameters["atr_mult_sl"] = sl
                    strategy.parameters["atr_mult_tp"] = tp
                    res = self.engine.run_backtest(strategy, df_ohlcv, symbol)
                    row.append(round(float(res.metrics.sharpe_ratio), 2))
                matrix.append(row)
        finally:
            strategy.parameters = orig_params
        return {"sl_values": sl_vals, "tp_values": tp_vals, "sharpe_matrix": matrix}
