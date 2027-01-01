"""Options analytics routes — Greeks, payoff, chain, max pain, strategy builder."""

from typing import List, Optional
from fastapi import APIRouter, Depends, Query, HTTPException
from pydantic import BaseModel
from backend.app.routes.auth_routes import get_current_user
from backend.app.services.options_analytics import (
    black_scholes,
    build_options_chain,
    max_pain,
    build_predefined_strategy,
    compute_payoff,
)

router = APIRouter()

STRATEGIES = [
    "long_straddle",
    "short_straddle",
    "long_strangle",
    "bull_call_spread",
    "bear_put_spread",
    "iron_condor",
    "covered_call",
    "protective_put",
]


class GreeksRequest(BaseModel):
    spot: float
    strike: float
    expiry_days: int
    option_type: str = "CE"
    iv: float = 18.0  # In percentage, e.g. 18 for 18%
    risk_free_rate: float = 6.5  # In percentage


class ChainRequest(BaseModel):
    spot: float
    atm_strike: float
    num_strikes: int = 10
    strike_gap: float = 50.0
    expiry_days: int = 30
    iv: float = 18.0


@router.post("/greeks")
async def compute_greeks(req: GreeksRequest, user=Depends(get_current_user)):
    """Compute Black-Scholes Greeks for a single option."""
    T = req.expiry_days / 365
    r = req.risk_free_rate / 100
    sigma = req.iv / 100
    result = black_scholes(req.spot, req.strike, T, r, sigma, req.option_type)
    return {
        "symbol": f"{req.option_type} {req.strike}",
        "spot": req.spot,
        "strike": req.strike,
        "expiry_days": req.expiry_days,
        **vars(result),
    }


@router.post("/chain")
async def get_options_chain(req: ChainRequest, user=Depends(get_current_user)):
    """Build complete options chain with Greeks for multiple strikes."""
    half = req.num_strikes // 2
    strikes = [round(req.atm_strike + (i * req.strike_gap), 0) for i in range(-half, half + 1)]
    chain = build_options_chain(
        spot=req.spot,
        strikes=strikes,
        days_to_expiry=req.expiry_days,
        iv_estimate=req.iv / 100,
    )
    return {"spot": req.spot, "chain": chain}


@router.get("/live-chain/{symbol}")
async def live_options_chain(symbol: str, expiry: Optional[str] = None, user=Depends(get_current_user)):
    """Fetch live options chain from Zerodha + enrich with BS Greeks."""
    from backend.app.services.zerodha_service import zerodha_service

    # Get spot price
    ltp_data = zerodha_service.get_ltp([f"NSE:{symbol}"])
    spot = float((ltp_data or {}).get(f"NSE:{symbol}", {}).get("last_price", 0))
    if spot == 0:
        raise HTTPException(404, f"Could not get price for {symbol}")

    # Get instruments from NFO
    instruments = zerodha_service.get_all_instruments("NFO")
    options = [
        i
        for i in instruments
        if i.get("name", "").upper() == symbol.upper() and i.get("instrument_type") in ("CE", "PE")
    ]
    if expiry:
        options = [o for o in options if str(o.get("expiry", "")) == expiry]

    # Group by expiry and strike
    expiries = sorted(set(str(o.get("expiry")) for o in options))[:3]
    selected_expiry = expiries[0] if expiries else None
    opts_for_expiry = [o for o in options if str(o.get("expiry")) == selected_expiry]

    strikes = sorted(set(float(o.get("strike", 0)) for o in opts_for_expiry))

    # ATM ± 10 strikes (20 total)
    closest = min(strikes, key=lambda s: abs(s - spot)) if strikes else spot
    strike_idx = strikes.index(closest) if closest in strikes else 0
    selected_strikes = strikes[max(0, strike_idx - 10) : strike_idx + 11]

    # Days to expiry
    from datetime import date

    dte = 30
    if selected_expiry:
        try:
            exp_date = date.fromisoformat(selected_expiry)
            dte = max((exp_date - date.today()).days, 1)
        except Exception:
            pass

    # Build theoretical chain (India VIX ≈ 15-18%)
    chain = build_options_chain(spot, selected_strikes, dte, iv_estimate=0.17)

    return {
        "symbol": symbol,
        "spot": spot,
        "expiry": selected_expiry,
        "days_to_expiry": dte,
        "available_expiries": expiries,
        "chain": chain,
    }


@router.get("/strategies")
async def list_strategies():
    """List available predefined F&O strategies."""
    return {"strategies": STRATEGIES}


@router.post("/strategy/build")
async def build_strategy(
    strategy_name: str,
    spot: float,
    atm_strike: float,
    expiry_days: int = 30,
    iv: float = 18.0,
    lot_size: int = 50,
    user=Depends(get_current_user),
):
    """Build a predefined strategy: return legs, costs, and payoff data."""
    if strategy_name not in STRATEGIES:
        raise HTTPException(400, f"Invalid strategy. Choose from: {STRATEGIES}")

    legs, description = build_predefined_strategy(strategy_name, spot, atm_strike, expiry_days, iv / 100, lot_size)

    # Total cost
    net_premium = sum(leg.premium * leg.quantity * leg.lot_size * (-1 if leg.action == "SELL" else 1) for leg in legs)
    max_profit = "Unlimited" if strategy_name in ("long_straddle", "long_strangle") else "Limited"

    # Payoff curve
    spot_range = [round(spot * (1 + i / 100), 2) for i in range(-20, 21)]
    payoff_data = compute_payoff(strategy_name, spot_range, legs)

    # Breakeven points
    breakevens = [
        p["spot"] for i, p in enumerate(payoff_data) if i > 0 and (payoff_data[i - 1]["pnl"] < 0) != (p["pnl"] < 0)
    ]

    return {
        "strategy": strategy_name,
        "description": description,
        "legs": [
            {
                "option_type": leg.option_type,
                "strike": leg.strike,
                "action": leg.action,
                "premium": leg.premium,
                "lot_size": leg.lot_size,
                "quantity": leg.quantity,
            }
            for leg in legs
        ],
        "net_premium_cost": round(net_premium, 2),
        "max_profit": max_profit,
        "payoff": payoff_data,
        "breakevens": breakevens[:4],
    }


@router.post("/max-pain")
async def calculate_max_pain(symbol: str = "NIFTY", expiry: Optional[str] = None, user=Depends(get_current_user)):
    """Calculate options max pain strike."""
    from backend.app.services.zerodha_service import zerodha_service

    instruments = zerodha_service.get_all_instruments("NFO")
    options = [
        i
        for i in instruments
        if i.get("name", "").upper() == symbol.upper() and i.get("instrument_type") in ("CE", "PE")
    ]
    if expiry:
        options = [o for o in options if str(o.get("expiry")) == expiry]

    # Group OI by strike
    oi_data: dict = {}
    for o in options[:100]:
        strike = float(o.get("strike", 0))
        if strike not in oi_data:
            oi_data[strike] = {"CE_OI": 0, "PE_OI": 0}
        oi_type = o.get("instrument_type", "CE")
        # Note: instrument list doesn't have OI — use lot_size as proxy
        oi_data[strike][f"{oi_type}_OI"] = oi_data[strike].get(f"{oi_type}_OI", 0) + int(o.get("lot_size", 50))

    if not oi_data:
        return {"symbol": symbol, "max_pain": 0, "message": "Insufficient OI data"}

    pain_strike = max_pain(oi_data)
    return {"symbol": symbol, "max_pain": pain_strike, "expiry": expiry}
