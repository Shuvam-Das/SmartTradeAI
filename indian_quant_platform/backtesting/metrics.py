"""Quantitative risk-adjusted metrics calculator.

Calculates institutional performance statistics:
- Sharpe Ratio (annualized, default 6.0% Indian risk-free rate)
- Sortino Ratio (downside deviation only)
- Calmar Ratio (CAGR / Max Drawdown)
- Max Drawdown (%) and Drawdown Duration
- Win Rate, Profit Factor, Expectancy, and Total Fees Paid
"""

from __future__ import annotations

from typing import Dict, List, Optional
import numpy as np
import pandas as pd

from indian_quant_platform.data.models import BacktestMetrics

# Benchmark Indian Risk-Free Rate (RBI Repo / 91-day T-bill proxy ~6.0%)
ANNUAL_RISK_FREE_RATE = 0.06
TRADING_DAYS_PER_YEAR = 252


def calculate_performance_metrics(
    equity_series: pd.Series,
    trade_pnls: List[float],
    benchmark_series: Optional[pd.Series],
    initial_capital: float,
    strategy_name: str,
    symbol: str,
    total_fees: float = 0.0,
    regime_breakdown: Optional[Dict[str, object]] = None,
) -> BacktestMetrics:
    """Computes comprehensive risk-adjusted metrics for strategy evaluation."""
    if equity_series.empty or len(equity_series) < 2:
        return BacktestMetrics(
            strategy_name=strategy_name,
            symbol=symbol,
            start_date="N/A",
            end_date="N/A",
            initial_capital=initial_capital,
            final_equity=initial_capital,
            total_return_pct=0.0,
            cagr_pct=0.0,
            benchmark_return_pct=0.0,
            alpha_pct=0.0,
            total_trades=0,
            winning_trades=0,
            losing_trades=0,
            win_rate_pct=0.0,
            profit_factor=0.0,
            sharpe_ratio=0.0,
            sortino_ratio=0.0,
            calmar_ratio=0.0,
            max_drawdown_pct=0.0,
            max_drawdown_duration_bars=0,
            avg_trade_pnl=0.0,
            avg_win=0.0,
            avg_loss=0.0,
            win_loss_ratio=0.0,
            total_fees_paid=total_fees,
            expectancy_per_trade=0.0,
            regime_performance=regime_breakdown or {},
        )

    final_equity = float(equity_series.iloc[-1])
    total_return_pct = ((final_equity - initial_capital) / initial_capital) * 100.0

    # Number of years
    start_dt = equity_series.index[0]
    end_dt = equity_series.index[-1]
    days = (end_dt - start_dt).days if hasattr(end_dt - start_dt, "days") else len(equity_series)
    years = max(days / 365.25, 0.1)

    cagr_pct = ((final_equity / initial_capital) ** (1.0 / years) - 1.0) * 100.0 if final_equity > 0 else -100.0

    # Daily returns
    daily_returns = equity_series.pct_change().dropna()
    mean_daily_return = daily_returns.mean()
    std_daily_return = daily_returns.std()

    daily_rf = (1.0 + ANNUAL_RISK_FREE_RATE) ** (1.0 / TRADING_DAYS_PER_YEAR) - 1.0

    # Sharpe Ratio
    if std_daily_return > 1e-8:
        excess_returns = daily_returns - daily_rf
        sharpe_ratio = float(excess_returns.mean() / std_daily_return * np.sqrt(TRADING_DAYS_PER_YEAR))
    else:
        sharpe_ratio = 0.0

    # Sortino Ratio (downside risk only)
    downside_returns = daily_returns[daily_returns < 0]
    downside_std = downside_returns.std()
    if downside_std > 1e-8:
        sortino_ratio = float((daily_returns.mean() - daily_rf) / downside_std * np.sqrt(TRADING_DAYS_PER_YEAR))
    else:
        sortino_ratio = sharpe_ratio if sharpe_ratio > 0 else 0.0

    # Max Drawdown & Duration
    cum_max = equity_series.cummax()
    drawdown_series = (equity_series - cum_max) / cum_max
    max_drawdown_pct = float(abs(drawdown_series.min()) * 100.0)

    # Max Drawdown Duration
    is_in_dd = drawdown_series < 0
    dd_durations = (~is_in_dd).cumsum()[is_in_dd].value_counts()
    max_dd_duration = int(dd_durations.max()) if len(dd_durations) > 0 else 0

    # Calmar Ratio
    calmar_ratio = float(cagr_pct / max_drawdown_pct) if max_drawdown_pct > 0.01 else 0.0

    # Benchmark comparison
    benchmark_return_pct = 0.0
    if benchmark_series is not None and len(benchmark_series) >= 2:
        b_start = float(benchmark_series.iloc[0])
        b_end = float(benchmark_series.iloc[-1])
        if b_start > 0:
            benchmark_return_pct = ((b_end - b_start) / b_start) * 100.0
    alpha_pct = total_return_pct - benchmark_return_pct

    # Trade statistics
    total_trades = len(trade_pnls)
    wins = [p for p in trade_pnls if p > 0]
    losses = [p for p in trade_pnls if p < 0]
    win_rate = (len(wins) / total_trades * 100.0) if total_trades > 0 else 0.0

    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    profit_factor = float(gross_profit / gross_loss) if gross_loss > 0 else (99.0 if gross_profit > 0 else 0.0)

    avg_trade_pnl = float(np.mean(trade_pnls)) if total_trades > 0 else 0.0
    avg_win = float(np.mean(wins)) if wins else 0.0
    avg_loss = float(np.mean(losses)) if losses else 0.0
    win_loss_ratio = abs(avg_win / avg_loss) if avg_loss != 0 else 0.0

    # Mathematical Expectancy = (Win% * AvgWin) - (Loss% * |AvgLoss|)
    win_prob = len(wins) / total_trades if total_trades > 0 else 0.0
    loss_prob = len(losses) / total_trades if total_trades > 0 else 0.0
    expectancy = (win_prob * avg_win) - (loss_prob * abs(avg_loss))

    return BacktestMetrics(
        strategy_name=strategy_name,
        symbol=symbol,
        start_date=str(start_dt)[:10],
        end_date=str(end_dt)[:10],
        initial_capital=round(initial_capital, 2),
        final_equity=round(final_equity, 2),
        total_return_pct=round(total_return_pct, 2),
        cagr_pct=round(cagr_pct, 2),
        benchmark_return_pct=round(benchmark_return_pct, 2),
        alpha_pct=round(alpha_pct, 2),
        total_trades=total_trades,
        winning_trades=len(wins),
        losing_trades=len(losses),
        win_rate_pct=round(win_rate, 1),
        profit_factor=round(min(profit_factor, 99.9), 2),
        sharpe_ratio=round(sharpe_ratio, 2),
        sortino_ratio=round(sortino_ratio, 2),
        calmar_ratio=round(calmar_ratio, 2),
        max_drawdown_pct=round(max_drawdown_pct, 2),
        max_drawdown_duration_bars=max_dd_duration,
        avg_trade_pnl=round(avg_trade_pnl, 2),
        avg_win=round(avg_win, 2),
        avg_loss=round(avg_loss, 2),
        win_loss_ratio=round(win_loss_ratio, 2),
        total_fees_paid=round(total_fees, 2),
        expectancy_per_trade=round(expectancy, 2),
        regime_performance=regime_breakdown or {},
    )


def run_monte_carlo_stress_test(
    trade_pnls: List[float],
    initial_capital: float,
    n_sims: int = 500,
    seed: int = 42,
) -> Dict[str, float]:
    """Runs bootstrap trade-order permutations to estimate worst-case drawdown & return percentiles."""
    if not trade_pnls or initial_capital <= 0:
        return {
            "simulations": 0,
            "median_return_pct": 0.0,
            "p5_return_pct": 0.0,
            "p95_max_drawdown_pct": 0.0,
            "prob_profit_pct": 0.0,
        }

    rng = np.random.default_rng(seed)
    pnls = np.array(trade_pnls, dtype=np.float64)
    n_trades = len(pnls)

    final_returns = []
    max_dds = []

    for _ in range(n_sims):
        sampled = rng.choice(pnls, size=n_trades, replace=True)
        equity_curve = initial_capital + np.cumsum(sampled)
        equity_curve = np.insert(equity_curve, 0, initial_capital)
        peaks = np.maximum.accumulate(equity_curve)
        dds = (peaks - equity_curve) / np.maximum(peaks, 1e-10)
        max_dds.append(float(np.max(dds) * 100.0))
        final_returns.append(float(((equity_curve[-1] - initial_capital) / initial_capital) * 100.0))

    return {
        "simulations": n_sims,
        "median_return_pct": round(float(np.median(final_returns)), 2),
        "p5_return_pct": round(float(np.percentile(final_returns, 5)), 2),
        "p95_max_drawdown_pct": round(float(np.percentile(max_dds, 95)), 2),
        "prob_profit_pct": round(float(np.mean(np.array(final_returns) > 0) * 100.0), 1),
    }
