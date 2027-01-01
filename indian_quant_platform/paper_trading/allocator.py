"""Smart Budget Capital Allocator for Indian Equities.

Given a user-specified investment budget (e.g., ₹2,000, ₹3,000, ₹25,000),
filters affordable NSE/BSE stocks, ranks by risk-adjusted composite score,
enforces sector diversification, and computes whole-share allocations with
Stop-Loss, Target, and Indian regulatory fee estimates.

Note: Optimizes risk-adjusted score & diversification; never guarantees returns.
"""

from __future__ import annotations

from typing import Any, Dict, List
from indian_quant_platform.config.settings import SECTOR_MAP
from indian_quant_platform.data.models import MarketRegime, OrderSide, SignalType
from indian_quant_platform.paper_trading.brokerage import IndianBrokerageCalculator
from indian_quant_platform.scanner.stock_scanner import ScanResult



REGIME_STRATEGY_MAP: Dict[MarketRegime, str] = {
    MarketRegime.BULLISH_TREND: "Trend Following / Momentum",
    MarketRegime.BEARISH_TREND: "Defensive / Exit-Only",
    MarketRegime.SIDEWAYS: "Mean Reversion (BB %B + RSI)",
    MarketRegime.LOW_VOLATILITY: "Donchian Breakout (20-Day)",
    MarketRegime.HIGH_VOLATILITY: "Volatility-Adjusted (Tight ATR)",
    MarketRegime.UNKNOWN: "Regime-Based Selector",
}

def allocate_capital_plan(
    budget_inr: float,
    scan_results: List[ScanResult],
    horizon_filter: str = "ALL",
    max_stocks: int = 4,
) -> Dict[str, Any]:
    """Builds a concrete whole-share allocation plan fitting inside budget_inr."""
    if budget_inr <= 0:
        return {
            "budget_inr": budget_inr,
            "allocated_inr": 0.0,
            "remaining_cash_inr": 0.0,
            "allocations": [],
            "note": "Budget must be greater than ₹0.",
        }

    fee_calc = IndianBrokerageCalculator(is_intraday=False)

    # Filter by horizon if requested, and exclude SELL signals from buy allocation
    candidates = [
        r for r in scan_results
        if r.candidate_signal != SignalType.SELL
        and r.current_price > 0
        and r.current_price <= budget_inr
        and (horizon_filter == "ALL" or r.horizon == horizon_filter)
    ]

    # Sort: active BUY signals first, then highest composite_score
    candidates.sort(
        key=lambda r: (1 if r.candidate_signal == SignalType.BUY else 0, r.composite_score),
        reverse=True,
    )

    if not candidates:
        return {
            "budget_inr": round(budget_inr, 2),
            "allocated_inr": 0.0,
            "remaining_cash_inr": round(budget_inr, 2),
            "allocations": [],
            "note": f"No scanned stocks fit within ₹{budget_inr:,.2f} (1 share price exceeds budget or no data available).",
        }

    # Select diversified top picks (max 1 per sector for small budgets, else 2)
    max_per_sector = 1 if budget_inr < 20000 else 2
    selected: List[ScanResult] = []
    sector_counts: Dict[str, int] = {}

    for c in candidates:
        sec = SECTOR_MAP.get(c.symbol, "OTHER")
        if sec != "OTHER" and sector_counts.get(sec, 0) >= max_per_sector:
            continue
        selected.append(c)
        if sec != "OTHER":
            sector_counts[sec] = sector_counts.get(sec, 0) + 1
        if len(selected) >= max_stocks:
            break

    # Allocate proportionally by composite_score in whole shares
    total_score = sum(max(1.0, s.composite_score) for s in selected)
    remaining = float(budget_inr)
    allocations: List[Dict[str, Any]] = []

    for idx, s in enumerate(selected):
        target_slice = budget_inr * (max(1.0, s.composite_score) / total_score)
        # Ensure at least 1 share if affordable, up to remaining budget
        usable = min(remaining, max(s.current_price, target_slice))
        qty = int(usable // s.current_price)
        if qty < 1 and remaining >= s.current_price:
            qty = 1
        if qty < 1:
            continue

        cost = round(qty * s.current_price, 2)
        fees = fee_calc.calculate_fees(s.current_price, qty, OrderSide.BUY)
        # Ensure cost + fees fits in remaining budget; trim 1 share if needed
        if cost + fees.total_cost > remaining and qty > 1:
            qty -= 1
            cost = round(qty * s.current_price, 2)
            fees = fee_calc.calculate_fees(s.current_price, qty, OrderSide.BUY)

        if cost + fees.total_cost > remaining:
            continue

        remaining -= (cost + fees.total_cost)
        stop_dist = max(abs(s.current_price - s.suggested_stop_loss), s.current_price * 0.005)
        est_risk = round(qty * stop_dist, 2)
        est_reward = round(qty * abs(s.suggested_target - s.current_price), 2)

        allocations.append({
            "symbol": s.symbol,
            "sector": SECTOR_MAP.get(s.symbol, "OTHER"),
            "signal": s.candidate_signal.value,
            "recommended_strategy": REGIME_STRATEGY_MAP.get(s.regime, "Regime-Based Selector"),
            "horizon": s.horizon,
            "score": s.composite_score,
            "price": s.current_price,
            "quantity": qty,
            "allocated_inr": cost,
            "est_charges_inr": fees.total_cost,
            "stop_loss": s.suggested_stop_loss,
            "target": s.suggested_target,
            "risk_reward": s.risk_reward_ratio,
            "max_risk_inr": est_risk,
            "est_target_gain_inr": est_reward,
        })

    allocated_total = round(sum(a["allocated_inr"] for a in allocations), 2)
    return {
        "budget_inr": round(budget_inr, 2),
        "allocated_inr": allocated_total,
        "remaining_cash_inr": round(max(0.0, remaining), 2),
        "allocations": allocations,
        "note": "Risk-adjusted allocation based on composite score, affordability, and sector diversification (returns are not guaranteed).",
    }
