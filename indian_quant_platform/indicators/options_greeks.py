"""Black-Scholes Option Pricing, Greeks, PCR, and Max Pain Analytics.

Implemented with SciPy & NumPy for NSE/BSE index & equity options (NFO/BFO).
"""

from __future__ import annotations

import math
from typing import Any, Dict, List
from scipy.stats import norm


def black_scholes_greeks(
    spot: float,
    strike: float,
    time_to_expiry_years: float,
    volatility: float,
    risk_free_rate: float = 0.065,
    option_type: str = "CE",
) -> Dict[str, float]:
    """Computes theoretical Black-Scholes price and Greeks (Delta, Gamma, Theta/day, Vega)."""
    if spot <= 0 or strike <= 0 or time_to_expiry_years <= 0 or volatility <= 0:
        return {"price": 0.0, "delta": 0.0, "gamma": 0.0, "theta": 0.0, "vega": 0.0}

    sqrt_t = math.sqrt(time_to_expiry_years)
    d1 = (math.log(spot / strike) + (risk_free_rate + 0.5 * volatility**2) * time_to_expiry_years) / (volatility * sqrt_t)
    d2 = d1 - volatility * sqrt_t

    pdf_d1 = float(norm.pdf(d1))
    cdf_d1 = float(norm.cdf(d1))
    cdf_d2 = float(norm.cdf(d2))

    if option_type.upper() in ("CE", "CALL"):
        price = spot * cdf_d1 - strike * math.exp(-risk_free_rate * time_to_expiry_years) * cdf_d2
        delta = cdf_d1
        theta_annual = (
            -(spot * pdf_d1 * volatility) / (2.0 * sqrt_t)
            - risk_free_rate * strike * math.exp(-risk_free_rate * time_to_expiry_years) * cdf_d2
        )
    else:
        cdf_neg_d1 = float(norm.cdf(-d1))
        cdf_neg_d2 = float(norm.cdf(-d2))
        price = strike * math.exp(-risk_free_rate * time_to_expiry_years) * cdf_neg_d2 - spot * cdf_neg_d1
        delta = cdf_d1 - 1.0
        theta_annual = (
            -(spot * pdf_d1 * volatility) / (2.0 * sqrt_t)
            + risk_free_rate * strike * math.exp(-risk_free_rate * time_to_expiry_years) * cdf_neg_d2
        )

    gamma = pdf_d1 / (spot * volatility * sqrt_t)
    vega = (spot * pdf_d1 * sqrt_t) / 100.0  # per 1% IV change
    theta_daily = theta_annual / 365.0

    return {
        "price": round(float(price), 2),
        "delta": round(float(delta), 3),
        "gamma": round(float(gamma), 5),
        "theta": round(float(theta_daily), 2),
        "vega": round(float(vega), 2),
    }


def compute_pcr_and_max_pain(strikes_data: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Computes Put-Call Ratio (OI-based) and Max Pain strike from option chain rows."""
    if not strikes_data:
        return {"pcr_oi": 0.0, "max_pain_strike": 0.0, "total_ce_oi": 0, "total_pe_oi": 0}

    total_ce_oi = sum(int(r.get("ce_oi", 0) or 0) for r in strikes_data)
    total_pe_oi = sum(int(r.get("pe_oi", 0) or 0) for r in strikes_data)
    pcr = round(total_pe_oi / total_ce_oi, 2) if total_ce_oi > 0 else 0.0

    min_pain = float("inf")
    max_pain_strike = 0.0
    for candidate in strikes_data:
        k = float(candidate["strike"])
        pain = 0.0
        for row in strikes_data:
            row_k = float(row["strike"])
            ce_oi = int(row.get("ce_oi", 0) or 0)
            pe_oi = int(row.get("pe_oi", 0) or 0)
            if k > row_k:
                pain += (k - row_k) * ce_oi
            elif k < row_k:
                pain += (row_k - k) * pe_oi
        if pain < min_pain:
            min_pain = pain
            max_pain_strike = k

    return {
        "pcr_oi": pcr,
        "max_pain_strike": max_pain_strike,
        "total_ce_oi": total_ce_oi,
        "total_pe_oi": total_pe_oi,
    }
