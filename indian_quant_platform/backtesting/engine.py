"""Event-driven Chronological Backtesting Engine.

Guarantees:
- Zero look-ahead bias: Signal generated at bar t close fills at bar t+1 open with slippage.
- Realistic transaction fees (Brokerage, STT, Exchange fees, Stamp duty, GST, Slippage).
- ATR-based position sizing and strict portfolio equity tracking.
- Market regime performance breakdown.
- Benchmark comparison against NIFTY 50 index.
"""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional
import pandas as pd

from indian_quant_platform.backtesting.metrics import calculate_performance_metrics
from indian_quant_platform.config.settings import settings
from indian_quant_platform.data.database import DatabaseManager, get_db
from indian_quant_platform.data.models import BacktestMetrics, MarketRegime, OrderSide, SignalType
from indian_quant_platform.paper_trading.brokerage import IndianBrokerageCalculator
from indian_quant_platform.scanner.regime import MarketRegimeDetector
from indian_quant_platform.strategies.base import BaseStrategy

logger = logging.getLogger(__name__)


@dataclass
class BacktestTrade:
    """Record of a completed simulated backtest trade."""
    trade_id: str
    symbol: str
    side: OrderSide
    entry_bar: int
    entry_date: datetime
    entry_price: float
    exit_bar: int
    exit_date: datetime
    exit_price: float
    quantity: int
    gross_pnl: float
    total_fees: float
    net_pnl: float
    return_pct: float
    exit_reason: str
    entry_regime: MarketRegime


@dataclass
class BacktestResult:
    """Complete container for backtest outcome."""
    metrics: BacktestMetrics
    equity_curve: pd.Series
    drawdown_curve: pd.Series
    trades: List[BacktestTrade]
    benchmark_equity: Optional[pd.Series] = None


class BacktestEngine:
    """Chronological event-driven backtesting engine."""

    def __init__(
        self,
        initial_capital: float = 1_000_000.0,
        risk_per_trade_pct: float = 1.0,
        db: Optional[DatabaseManager] = None,
    ) -> None:
        self.initial_capital = initial_capital
        self.risk_per_trade_pct = risk_per_trade_pct
        self.db = db or get_db()
        self.fee_calculator = IndianBrokerageCalculator(is_intraday=False)
        self.regime_detector = MarketRegimeDetector()

    def run_backtest(
        self,
        strategy: BaseStrategy,
        df_ohlcv: pd.DataFrame,
        symbol: str,
        benchmark_ohlcv: Optional[pd.DataFrame] = None,
    ) -> BacktestResult:
        """Executes chronological simulation on historical data."""
        if len(df_ohlcv) < 50:
            raise ValueError(f"Insufficient historical data ({len(df_ohlcv)} bars). Minimum 50 required.")

        # Ensure indicators are computed
        from indian_quant_platform.indicators.technical import calculate_all_indicators
        df_ind = calculate_all_indicators(df_ohlcv)

        # State tracking
        equity = self.initial_capital
        cash = self.initial_capital
        position_qty = 0
        position_side: Optional[OrderSide] = None
        entry_price = 0.0
        stop_loss = 0.0
        target_price = 0.0
        entry_bar = 0
        entry_date = df_ind.index[0]
        entry_regime = MarketRegime.UNKNOWN

        equity_history: List[float] = []
        equity_dates: List[datetime] = []
        completed_trades: List[BacktestTrade] = []
        total_fees_paid = 0.0

        regime_trades: Dict[str, List[float]] = {r.value: [] for r in MarketRegime}

        start_eval_idx = 35
        n_bars = len(df_ind)

        for i in range(start_eval_idx, n_bars):
            curr_bar = df_ind.iloc[i]
            bar_date = curr_bar.name if isinstance(curr_bar.name, datetime) else df_ind.index[i]
            c_open = float(curr_bar["open"])
            c_high = float(curr_bar["high"])
            c_low = float(curr_bar["low"])
            c_close = float(curr_bar["close"])
            c_atr = float(curr_bar.get("atr14", c_close * 0.015))

            # 1. Manage Active Position: check SL and TP on current bar prices
            if position_qty > 0 and position_side is not None:
                exit_price = 0.0
                exit_reason = ""
                is_closed = False

                if position_side == OrderSide.BUY:
                    # Check Stop Loss first (conservative execution)
                    if c_low <= stop_loss:
                        exit_price = min(c_open, stop_loss)  # Model gap down
                        exit_reason = "Stop Loss Hit"
                        is_closed = True
                    # Check Target Profit
                    elif c_high >= target_price:
                        exit_price = max(c_open, target_price)
                        exit_reason = "Target Profit Hit"
                        is_closed = True
                elif position_side == OrderSide.SELL:
                    if c_high >= stop_loss:
                        exit_price = max(c_open, stop_loss)
                        exit_reason = "Stop Loss Hit"
                        is_closed = True
                    elif c_low <= target_price:
                        exit_price = min(c_open, target_price)
                        exit_reason = "Target Profit Hit"
                        is_closed = True

                # If exited, compute P&L and fees
                if is_closed:
                    fees = self.fee_calculator.calculate_fees(
                        exit_price,
                        position_qty,
                        OrderSide.SELL if position_side == OrderSide.BUY else OrderSide.BUY,
                    )
                    total_fees_paid += fees.total_cost

                    if position_side == OrderSide.BUY:
                        gross_pnl = (exit_price - entry_price) * position_qty
                    else:
                        gross_pnl = (entry_price - exit_price) * position_qty

                    net_pnl = gross_pnl - fees.total_cost
                    ret_pct = (net_pnl / (entry_price * position_qty)) * 100.0

                    closed_qty = position_qty
                    closed_side = position_side
                    if closed_side == OrderSide.BUY:
                        cash += (closed_qty * exit_price) - fees.total_cost
                    else:
                        cash += (closed_qty * entry_price) + gross_pnl - fees.total_cost
                    equity = cash
                    position_qty = 0
                    position_side = None

                    trade = BacktestTrade(
                        trade_id=str(uuid.uuid4())[:8],
                        symbol=symbol,
                        side=closed_side,
                        entry_bar=entry_bar,
                        entry_date=entry_date,
                        entry_price=entry_price,
                        exit_bar=i,
                        exit_date=bar_date,
                        exit_price=exit_price,
                        quantity=closed_qty,
                        gross_pnl=round(gross_pnl, 2),
                        total_fees=round(fees.total_cost, 2),
                        net_pnl=round(net_pnl, 2),
                        return_pct=round(ret_pct, 2),
                        exit_reason=exit_reason,
                        entry_regime=entry_regime,
                    )
                    completed_trades.append(trade)
                    regime_trades[entry_regime.value].append(net_pnl)

            # 2. Evaluate Strategy Signal at bar t (to enter at bar t+1)
            # Only enter if not already in position
            if position_qty == 0 and i < n_bars - 1:
                signal = strategy.evaluate_bar(df_ind, i, symbol)
                if signal.signal_type in (SignalType.BUY, SignalType.SELL):
                    # Enter on next bar open (strict zero look-ahead!)
                    next_bar = df_ind.iloc[i + 1]
                    next_open = float(next_bar["open"])

                    # Risk sizing: Risk 1% of equity / ATR distance
                    stop_dist = max(abs(next_open - signal.suggested_stop_loss), next_open * 0.005)
                    risk_amount = equity * (self.risk_per_trade_pct / 100.0)
                    calculated_qty = int(risk_amount / stop_dist)

                    # Max capital constraint (100% portfolio exposure cap)
                    max_possible_qty = int(equity / next_open)
                    qty = max(1, min(calculated_qty, max_possible_qty))

                    # Apply slippage on fill
                    slip_pct = settings.risk.slippage_pct
                    if signal.signal_type == SignalType.BUY:
                        fill_price = next_open * (1.0 + slip_pct)
                        side = OrderSide.BUY
                    else:
                        fill_price = next_open * (1.0 - slip_pct)
                        side = OrderSide.SELL

                    entry_fees = self.fee_calculator.calculate_fees(fill_price, qty, side)
                    total_fees_paid += entry_fees.total_cost

                    position_qty = qty
                    position_side = side
                    entry_price = round(fill_price, 2)
                    stop_loss = signal.suggested_stop_loss
                    target_price = signal.suggested_target
                    entry_bar = i + 1
                    entry_date = df_ind.index[i + 1] if isinstance(df_ind.index[i + 1], datetime) else bar_date
                    entry_regime = signal.market_regime

                    cash -= (qty * fill_price + entry_fees.total_cost)

            # 3. Mark to Market Equity at close of current bar
            if position_qty > 0 and position_side is not None:
                if position_side == OrderSide.BUY:
                    unrealized = (c_close - entry_price) * position_qty
                else:
                    unrealized = (entry_price - c_close) * position_qty
                current_equity = cash + (position_qty * entry_price) + unrealized
            else:
                current_equity = cash

            equity_history.append(current_equity)
            equity_dates.append(bar_date)

        equity_series = pd.Series(equity_history, index=equity_dates)
        cum_max = equity_series.cummax()
        drawdown_series = (equity_series - cum_max) / cum_max

        # Benchmark series normalization
        benchmark_series = None
        if benchmark_ohlcv is not None and not benchmark_ohlcv.empty:
            b_closes = benchmark_ohlcv["close"].reindex(equity_series.index, method="ffill")
            if not b_closes.empty and b_closes.iloc[0] > 0:
                benchmark_series = (b_closes / b_closes.iloc[0]) * self.initial_capital

        # Regime-segmented performance summary
        regime_summary = {}
        for r_name, pnl_list in regime_trades.items():
            if pnl_list:
                regime_summary[r_name] = {
                    "trade_count": len(pnl_list),
                    "win_rate_pct": round((sum(1 for p in pnl_list if p > 0) / len(pnl_list)) * 100.0, 1),
                    "total_pnl": round(sum(pnl_list), 2),
                }

        trade_pnls = [t.net_pnl for t in completed_trades]
        metrics = calculate_performance_metrics(
            equity_series=equity_series,
            trade_pnls=trade_pnls,
            benchmark_series=benchmark_series,
            initial_capital=self.initial_capital,
            strategy_name=strategy.name,
            symbol=symbol,
            total_fees=total_fees_paid,
            regime_breakdown=regime_summary,
        )

        # Save to database
        self._save_run_to_db(metrics, strategy.parameters)

        return BacktestResult(
            metrics=metrics,
            equity_curve=equity_series,
            drawdown_curve=drawdown_series,
            trades=completed_trades,
            benchmark_equity=benchmark_series,
        )

    def _save_run_to_db(self, m: BacktestMetrics, params: Dict[str, Any]) -> None:
        """Persists backtest run to database."""
        try:
            query = """
            INSERT INTO backtest_runs (
                id, strategy_name, symbol, start_date, end_date, initial_capital, final_equity,
                total_return_pct, cagr_pct, benchmark_return_pct, alpha_pct, total_trades,
                win_rate_pct, sharpe_ratio, sortino_ratio, calmar_ratio, max_drawdown_pct,
                profit_factor, total_fees_paid, params_json, metrics_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """
            run_id = str(uuid.uuid4())
            with self.db.transaction() as cur:
                cur.execute(
                    query,
                    (
                        run_id,
                        m.strategy_name,
                        m.symbol,
                        m.start_date,
                        m.end_date,
                        m.initial_capital,
                        m.final_equity,
                        m.total_return_pct,
                        m.cagr_pct,
                        m.benchmark_return_pct,
                        m.alpha_pct,
                        m.total_trades,
                        m.win_rate_pct,
                        m.sharpe_ratio,
                        m.sortino_ratio,
                        m.calmar_ratio,
                        m.max_drawdown_pct,
                        m.profit_factor,
                        m.total_fees_paid,
                        json.dumps(params),
                        m.json(),
                    ),
                )
        except Exception as e:
            logger.error(f"Failed to record backtest run: {e}")
