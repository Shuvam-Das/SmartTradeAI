"""
Options Analytics Service
- Black-Scholes options pricing model
- Greeks: Delta, Gamma, Theta, Vega, Rho
- Options chain builder
- Payoff diagrams for common strategies
"""

from __future__ import annotations

import math
from dataclasses import dataclass, asdict
from typing import Dict, List, Optional, Tuple

import numpy as np


@dataclass
class GreeksResult:
    delta: float
    gamma: float
    theta: float  # per day
    vega: float  # per 1% IV move
    rho: float
    price: float
    iv: float  # implied volatility used
    intrinsic: float
    time_value: float


@dataclass
class StrategyLeg:
    symbol: str
    option_type: str  # CE or PE
    strike: float
    expiry: str
    action: str  # BUY or SELL
    quantity: int
    premium: float
    lot_size: int = 50


def _norm_cdf(x: float) -> float:
    return (1.0 + math.erf(x / math.sqrt(2.0))) / 2.0


def _norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def black_scholes(
    S: float,  # Spot price
    K: float,  # Strike price
    T: float,  # Time to expiry in years
    r: float,  # Risk-free rate (0.065 for India)
    sigma: float,  # Implied volatility (decimal, e.g. 0.20 for 20%)
    option_type: str,  # "CE" or "PE"
) -> GreeksResult:
    """Full Black-Scholes pricing and Greeks."""
    if T <= 0:
        intrinsic = max(S - K, 0) if option_type == "CE" else max(K - S, 0)
        return GreeksResult(0, 0, 0, 0, 0, intrinsic, sigma, intrinsic, 0)

    d1 = (math.log(S / K) + (r + 0.5 * sigma**2) * T) / (sigma * math.sqrt(T))
    d2 = d1 - sigma * math.sqrt(T)

    if option_type == "CE":
        price = S * _norm_cdf(d1) - K * math.exp(-r * T) * _norm_cdf(d2)
        delta = _norm_cdf(d1)
        rho = K * T * math.exp(-r * T) * _norm_cdf(d2) / 100
    else:  # PE
        price = K * math.exp(-r * T) * _norm_cdf(-d2) - S * _norm_cdf(-d1)
        delta = _norm_cdf(d1) - 1.0
        rho = -K * T * math.exp(-r * T) * _norm_cdf(-d2) / 100

    gamma = _norm_pdf(d1) / (S * sigma * math.sqrt(T))
    theta = (
        -S * _norm_pdf(d1) * sigma / (2 * math.sqrt(T))
        - r * K * math.exp(-r * T) * (_norm_cdf(d2) if option_type == "CE" else _norm_cdf(-d2))
    ) / 365  # per day
    vega = S * _norm_pdf(d1) * math.sqrt(T) / 100  # per 1% vol change

    intrinsic = max(S - K, 0) if option_type == "CE" else max(K - S, 0)

    return GreeksResult(
        delta=round(delta, 4),
        gamma=round(gamma, 6),
        theta=round(theta, 4),
        vega=round(vega, 4),
        rho=round(rho, 4),
        price=round(max(price, 0), 2),
        iv=round(sigma * 100, 2),
        intrinsic=round(intrinsic, 2),
        time_value=round(max(price, 0) - intrinsic, 2),
    )


def implied_volatility(
    market_price: float,
    S: float,
    K: float,
    T: float,
    r: float,
    option_type: str,
    precision: float = 0.0001,
    max_iter: int = 100,
) -> float:
    """Newton-Raphson IV solver."""
    if T <= 0 or market_price <= 0:
        return 0.0
    sigma = 0.3  # initial guess
    for _ in range(max_iter):
        result = black_scholes(S, K, T, r, sigma, option_type)
        price = result.price
        vega = result.vega * 100  # convert back
        diff = price - market_price
        if abs(diff) < precision:
            break
        if vega < 1e-10:
            break
        sigma = sigma - diff / vega
        sigma = max(0.001, min(sigma, 10.0))  # clamp to sane range
    return round(sigma * 100, 2)  # return as percentage


def build_options_chain(
    spot: float,
    strikes: List[float],
    days_to_expiry: int,
    risk_free_rate: float = 0.065,
    iv_estimate: float = 0.18,  # 18% default — approximate Nifty IV
) -> List[Dict]:
    """Build enriched options chain with Greeks for all strikes."""
    T = days_to_expiry / 365.0
    chain = []
    for strike in strikes:
        ce = black_scholes(spot, strike, T, risk_free_rate, iv_estimate, "CE")
        pe = black_scholes(spot, strike, T, risk_free_rate, iv_estimate, "PE")
        chain.append(
            {
                "strike": strike,
                "CE": {
                    "price": ce.price,
                    "delta": ce.delta,
                    "gamma": ce.gamma,
                    "theta": ce.theta,
                    "vega": ce.vega,
                    "iv": ce.iv,
                    "intrinsic": ce.intrinsic,
                    "time_value": ce.time_value,
                },
                "PE": {
                    "price": pe.price,
                    "delta": pe.delta,
                    "gamma": pe.gamma,
                    "theta": pe.theta,
                    "vega": pe.vega,
                    "iv": pe.iv,
                    "intrinsic": pe.intrinsic,
                    "time_value": pe.time_value,
                },
                "straddle_premium": round(ce.price + pe.price, 2),
                "pcr": round(pe.price / ce.price, 2) if ce.price > 0 else 0,
            }
        )
    return chain


def max_pain(open_interest_data: Dict[float, Dict]) -> float:
    """Calculate max pain strike from open interest data."""
    strikes = list(open_interest_data.keys())
    pain_values = []
    for test_strike in strikes:
        total_pain = 0
        for strike, oi in open_interest_data.items():
            ce_oi = oi.get("CE_OI", 0)
            pe_oi = oi.get("PE_OI", 0)
            # CE pain: if spot > strike, CE writers lose
            total_pain += max(test_strike - strike, 0) * ce_oi
            # PE pain: if spot < strike, PE writers lose
            total_pain += max(strike - test_strike, 0) * pe_oi
        pain_values.append(total_pain)

    if not pain_values:
        return 0.0
    min_idx = pain_values.index(min(pain_values))
    return strikes[min_idx]


# ── Strategy Payoff Calculators ────────────────────────────────────────────────


def compute_payoff(strategy: str, spot_range: List[float], legs: List[StrategyLeg]) -> List[Dict]:
    """Compute P&L at expiry for given strategy across spot range."""
    payoffs = []
    for spot in spot_range:
        pnl = 0.0
        for leg in legs:
            intrinsic = max(spot - leg.strike, 0) if leg.option_type == "CE" else max(leg.strike - spot, 0)
            leg_pnl = (intrinsic - leg.premium) * leg.quantity * leg.lot_size
            if leg.action == "SELL":
                leg_pnl = -leg_pnl
            pnl += leg_pnl
        payoffs.append({"spot": round(spot, 2), "pnl": round(pnl, 2)})
    return payoffs


def build_predefined_strategy(
    strategy_name: str,
    spot: float,
    atm_strike: float,
    expiry_days: int,
    iv: float = 0.18,
    lot_size: int = 50,
) -> Tuple[List[StrategyLeg], str]:
    """Return legs and description for predefined F&O strategies."""
    T = expiry_days / 365
    r = 0.065

    def premium(K, opt_type):
        return black_scholes(spot, K, T, r, iv, opt_type).price

    step = round(atm_strike * 0.02 / 50) * 50  # ~2% OTM step

    strategies = {
        "long_straddle": {
            "desc": "Buy ATM CE + ATM PE. Profits from big moves in either direction. Best before events.",
            "legs": [
                StrategyLeg(
                    "CE",
                    "CE",
                    atm_strike,
                    "",
                    "BUY",
                    1,
                    premium(atm_strike, "CE"),
                    lot_size,
                ),
                StrategyLeg(
                    "PE",
                    "PE",
                    atm_strike,
                    "",
                    "BUY",
                    1,
                    premium(atm_strike, "PE"),
                    lot_size,
                ),
            ],
        },
        "short_straddle": {
            "desc": "Sell ATM CE + ATM PE. Profits from low volatility/range bound moves.",
            "legs": [
                StrategyLeg(
                    "CE",
                    "CE",
                    atm_strike,
                    "",
                    "SELL",
                    1,
                    premium(atm_strike, "CE"),
                    lot_size,
                ),
                StrategyLeg(
                    "PE",
                    "PE",
                    atm_strike,
                    "",
                    "SELL",
                    1,
                    premium(atm_strike, "PE"),
                    lot_size,
                ),
            ],
        },
        "long_strangle": {
            "desc": "Buy OTM CE + OTM PE. Cheaper than straddle, needs bigger move.",
            "legs": [
                StrategyLeg(
                    "CE",
                    "CE",
                    atm_strike + step,
                    "",
                    "BUY",
                    1,
                    premium(atm_strike + step, "CE"),
                    lot_size,
                ),
                StrategyLeg(
                    "PE",
                    "PE",
                    atm_strike - step,
                    "",
                    "BUY",
                    1,
                    premium(atm_strike - step, "PE"),
                    lot_size,
                ),
            ],
        },
        "bull_call_spread": {
            "desc": "Buy ATM CE + Sell OTM CE. Limited risk, limited profit on bullish view.",
            "legs": [
                StrategyLeg(
                    "CE_long",
                    "CE",
                    atm_strike,
                    "",
                    "BUY",
                    1,
                    premium(atm_strike, "CE"),
                    lot_size,
                ),
                StrategyLeg(
                    "CE_short",
                    "CE",
                    atm_strike + step,
                    "",
                    "SELL",
                    1,
                    premium(atm_strike + step, "CE"),
                    lot_size,
                ),
            ],
        },
        "bear_put_spread": {
            "desc": "Buy ATM PE + Sell OTM PE. Limited risk, limited profit on bearish view.",
            "legs": [
                StrategyLeg(
                    "PE_long",
                    "PE",
                    atm_strike,
                    "",
                    "BUY",
                    1,
                    premium(atm_strike, "PE"),
                    lot_size,
                ),
                StrategyLeg(
                    "PE_short",
                    "PE",
                    atm_strike - step,
                    "",
                    "SELL",
                    1,
                    premium(atm_strike - step, "PE"),
                    lot_size,
                ),
            ],
        },
        "iron_condor": {
            "desc": "Sell strangle + Buy wider strangle. Max profit in range, limited risk.",
            "legs": [
                StrategyLeg(
                    "CE_sell",
                    "CE",
                    atm_strike + step,
                    "",
                    "SELL",
                    1,
                    premium(atm_strike + step, "CE"),
                    lot_size,
                ),
                StrategyLeg(
                    "CE_buy",
                    "CE",
                    atm_strike + step * 2,
                    "",
                    "BUY",
                    1,
                    premium(atm_strike + step * 2, "CE"),
                    lot_size,
                ),
                StrategyLeg(
                    "PE_sell",
                    "PE",
                    atm_strike - step,
                    "",
                    "SELL",
                    1,
                    premium(atm_strike - step, "PE"),
                    lot_size,
                ),
                StrategyLeg(
                    "PE_buy",
                    "PE",
                    atm_strike - step * 2,
                    "",
                    "BUY",
                    1,
                    premium(atm_strike - step * 2, "PE"),
                    lot_size,
                ),
            ],
        },
        "covered_call": {
            "desc": "Hold shares + Sell OTM CE. Earn premium, cap upside.",
            "legs": [
                StrategyLeg(
                    "CE_short",
                    "CE",
                    atm_strike + step,
                    "",
                    "SELL",
                    1,
                    premium(atm_strike + step, "CE"),
                    lot_size,
                ),
            ],
        },
        "protective_put": {
            "desc": "Hold shares + Buy OTM PE. Insurance against downside.",
            "legs": [
                StrategyLeg(
                    "PE_long",
                    "PE",
                    atm_strike - step,
                    "",
                    "BUY",
                    1,
                    premium(atm_strike - step, "PE"),
                    lot_size,
                ),
            ],
        },
    }

    config = strategies.get(strategy_name, strategies["long_straddle"])
    return config["legs"], config["desc"]


options_analytics = None  # Stateless — use functions directly
