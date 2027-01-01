"""
Monte Carlo Simulation for backtest results.
Simulates thousands of random trade orderings to project
confidence intervals for future P&L.
"""

from __future__ import annotations

import math
import random
from typing import Dict, List, Tuple
import numpy as np


def run_monte_carlo(
    trade_pnls: List[float],
    initial_capital: float = 100_000,
    simulations: int = 1000,
    periods: int = 252,  # trading days to simulate
    seed: int = 42,
) -> Dict:
    """
    Run Monte Carlo simulation by resampling from historical trade P&Ls.

    Returns:
        percentiles, expected_value, max_drawdown_distribution,
        probability_of_profit, ruin_probability
    """
    if not trade_pnls or len(trade_pnls) < 3:
        return {"error": "Need at least 3 trades for simulation"}

    rng = np.random.default_rng(seed)
    pnls = np.array(trade_pnls, dtype=float)

    # Run simulations
    final_capitals: List[float] = []
    max_drawdowns: List[float] = []
    all_paths: List[List[float]] = []

    for _ in range(simulations):
        sampled = rng.choice(pnls, size=periods, replace=True)
        cumulative = np.cumsum(sampled) + initial_capital

        # Max drawdown for this path
        running_max = np.maximum.accumulate(cumulative)
        drawdowns = (cumulative - running_max) / running_max * 100
        max_dd = float(np.min(drawdowns))

        final = float(cumulative[-1])
        final_capitals.append(final)
        max_drawdowns.append(max_dd)

        # Store only 50 paths for charting
        if len(all_paths) < 50:
            all_paths.append(cumulative.tolist())

    final_arr = np.array(final_capitals)
    dd_arr = np.array(max_drawdowns)

    # Percentile paths for charting (p5, p25, p50, p75, p95)
    p5_path = []
    p50_path = []
    p95_path = []
    for i in range(periods):
        vals = [path[i] for path in all_paths]
        p5_path.append(round(np.percentile(vals, 5), 2))
        p50_path.append(round(np.percentile(vals, 50), 2))
        p95_path.append(round(np.percentile(vals, 95), 2))

    # Chart data (sampled every 5 days for performance)
    chart_data = [
        {"day": i, "p5": p5_path[i], "p50": p50_path[i], "p95": p95_path[i]}
        for i in range(0, periods, max(1, periods // 50))
    ]

    return {
        "simulations": simulations,
        "periods": periods,
        "initial_capital": initial_capital,
        "expected_final": round(float(np.mean(final_arr)), 2),
        "expected_return_pct": round((float(np.mean(final_arr)) - initial_capital) / initial_capital * 100, 2),
        "percentiles": {
            "p5": round(float(np.percentile(final_arr, 5)), 2),
            "p25": round(float(np.percentile(final_arr, 25)), 2),
            "p50": round(float(np.percentile(final_arr, 50)), 2),
            "p75": round(float(np.percentile(final_arr, 75)), 2),
            "p95": round(float(np.percentile(final_arr, 95)), 2),
        },
        "probability_of_profit": round(float(np.mean(final_arr > initial_capital)) * 100, 1),
        "ruin_probability": round(float(np.mean(final_arr < initial_capital * 0.5)) * 100, 1),
        "max_drawdown": {
            "median": round(float(np.median(dd_arr)), 2),
            "worst_5pct": round(float(np.percentile(dd_arr, 5)), 2),
        },
        "chart_data": chart_data,
    }


def walk_forward_optimize(
    strategy_fn,
    df,
    param_grid: Dict,
    n_splits: int = 5,
    train_pct: float = 0.7,
) -> List[Dict]:
    """
    Walk-forward optimization: train on rolling windows, test on OOS.
    strategy_fn(df, params) -> List[float] of trade P&Ls
    """
    from itertools import product as iterproduct

    total_len = len(df)
    split_size = total_len // n_splits
    results = []

    # Generate parameter combinations
    keys = list(param_grid.keys())
    values = list(param_grid.values())
    param_combos = [dict(zip(keys, combo)) for combo in iterproduct(*values)]

    for split in range(n_splits - 1):
        train_start = split * split_size
        train_end = train_start + int(split_size * (n_splits / (n_splits - 1)) * train_pct)
        test_start = train_end
        test_end = min(test_start + split_size, total_len)

        train_df = df.iloc[train_start:train_end]
        test_df = df.iloc[test_start:test_end]

        if len(train_df) < 30 or len(test_df) < 10:
            continue

        # Find best params on training data
        best_params = None
        best_train_pnl = float("-inf")
        for params in param_combos:
            try:
                pnls = strategy_fn(train_df, params)
                total = sum(pnls)
                if total > best_train_pnl:
                    best_train_pnl = total
                    best_params = params
            except Exception:
                continue

        if not best_params:
            continue

        # Apply best params to test data
        try:
            test_pnls = strategy_fn(test_df, best_params)
            results.append(
                {
                    "split": split + 1,
                    "best_params": best_params,
                    "train_return": round(best_train_pnl, 2),
                    "test_return": round(sum(test_pnls), 2),
                    "test_trades": len(test_pnls),
                    "test_win_rate": (
                        round(sum(1 for p in test_pnls if p > 0) / len(test_pnls) * 100, 1) if test_pnls else 0
                    ),
                }
            )
        except Exception:
            continue

    return results
