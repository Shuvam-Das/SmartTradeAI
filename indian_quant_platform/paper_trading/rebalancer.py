"""Portfolio Weight Breakdown & Rebalance Advisor.

Analyzes synced Zerodha Demat holdings by stock weight % and sector weight %,
flagging concentration risk and computing advisory trim quantities.
Strictly advisory—never places orders.
"""

from __future__ import annotations

from typing import Any, Dict, List
from indian_quant_platform.config.settings import SECTOR_MAP


def analyze_and_rebalance_holdings(
    holdings: List[Dict[str, Any]],
    max_stock_pct: float = 25.0,
    max_sector_pct: float = 35.0,
) -> Dict[str, Any]:
    """Computes holding weights, sector weights, and advisory rebalance actions."""
    if not holdings:
        return {
            "total_value_inr": 0.0,
            "sector_weights": {},
            "holdings_analysis": [],
            "rebalance_suggestions": [],
        }

    items: List[Dict[str, Any]] = []
    total_val = 0.0

    for h in holdings:
        qty = int(h.get("quantity", 0) or 0)
        ltp = float(h.get("last_price", 0.0) or h.get("average_price", 0.0) or 0.0)
        if qty <= 0 or ltp <= 0:
            continue
        tsym = str(h.get("tradingsymbol", "")).strip().upper()
        sym_ns = f"{tsym}.NS"
        sector = SECTOR_MAP.get(sym_ns, "OTHER")
        val = qty * ltp
        total_val += val
        items.append({
            "symbol": tsym,
            "sector": sector,
            "quantity": qty,
            "last_price": round(ltp, 2),
            "market_value_inr": round(val, 2),
        })

    if total_val <= 0:
        return {
            "total_value_inr": 0.0,
            "sector_weights": {},
            "holdings_analysis": [],
            "rebalance_suggestions": [],
        }

    sector_totals: Dict[str, float] = {}
    suggestions: List[Dict[str, Any]] = []

    for it in items:
        wt = (it["market_value_inr"] / total_val) * 100.0
        it["weight_pct"] = round(wt, 1)
        sec = it["sector"]
        sector_totals[sec] = sector_totals.get(sec, 0.0) + it["market_value_inr"]

        if wt > max_stock_pct:
            excess_val = it["market_value_inr"] - (total_val * (max_stock_pct / 100.0))
            trim_qty = max(1, int(excess_val // it["last_price"]))
            it["status"] = f"OVERWEIGHT (>{max_stock_pct:.0f}%)"
            suggestions.append({
                "symbol": it["symbol"],
                "reason": f"Single-stock weight {wt:.1f}% exceeds {max_stock_pct:.0f}% cap",
                "suggested_action": f"TRIM {trim_qty} shares (~₹{trim_qty * it['last_price']:,.2f})",
            })
        else:
            it["status"] = "BALANCED"

    sector_weights = {
        sec: round((val / total_val) * 100.0, 1)
        for sec, val in sorted(sector_totals.items(), key=lambda x: x[1], reverse=True)
    }
    for sec, swt in sector_weights.items():
        if sec != "OTHER" and swt > max_sector_pct:
            suggestions.append({
                "symbol": f"SECTOR:{sec}",
                "reason": f"{sec} sector weight {swt:.1f}% exceeds {max_sector_pct:.0f}% cap",
                "suggested_action": f"Consider trimming overweight {sec} holdings or diversifying new buys",
            })

    return {
        "total_value_inr": round(total_val, 2),
        "sector_weights": sector_weights,
        "holdings_analysis": items,
        "rebalance_suggestions": suggestions,
    }
