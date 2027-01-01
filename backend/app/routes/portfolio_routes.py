"""Portfolio routes — real positions, holdings, P&L, risk metrics."""

from fastapi import APIRouter, Depends
from backend.app.routes.auth_routes import get_current_user
from backend.app.services.zerodha_service import zerodha_service
from backend.app.db.crud import get_portfolio_history, get_trades

router = APIRouter()


@router.get("/summary")
async def portfolio_summary(user=Depends(get_current_user)):
    """Complete portfolio summary: cash, positions, P&L."""
    try:
        margins = zerodha_service.get_margins("equity")
        positions = zerodha_service.get_positions()
        holdings = zerodha_service.get_holdings()

        net_pos = positions.get("net", [])
        active_positions = [p for p in net_pos if p.get("quantity", 0) != 0]

        total_pnl = sum(float(p.get("pnl", 0)) for p in active_positions)
        invested = sum(float(p.get("average_price", 0)) * abs(int(p.get("quantity", 0))) for p in active_positions)
        cash = float(margins.get("equity", {}).get("available", {}).get("live_balance", 0))

        return {
            "cash": round(cash, 2),
            "invested": round(invested, 2),
            "total_value": round(cash + invested, 2),
            "unrealized_pnl": round(total_pnl, 2),
            "positions_count": len(active_positions),
            "holdings_count": len(holdings),
            "margins": margins,
        }
    except Exception as e:
        return {"error": str(e), "note": "Paper trading mode or token invalid"}


@router.get("/positions")
async def get_positions(user=Depends(get_current_user)):
    return zerodha_service.get_positions()


@router.get("/holdings")
async def get_holdings(user=Depends(get_current_user)):
    return {"holdings": zerodha_service.get_holdings()}


@router.get("/pnl")
async def daily_pnl(user=Depends(get_current_user)):
    """Today's P&L from trades."""
    trades = zerodha_service.get_trades()
    total = sum(float(t.get("pnl", 0)) for t in trades)
    return {"trades": trades, "total_pnl": round(total, 2)}


@router.get("/history")
async def portfolio_history(user=Depends(get_current_user)):
    """Historical daily portfolio snapshots (90 days)."""
    history = await get_portfolio_history(90)
    return [
        {
            "date": h.date,
            "total_value": h.total_value,
            "pnl": h.realized_pnl_today,
            "cash": h.cash,
        }
        for h in history
    ]


@router.get("/trade-history")
async def trade_history(user=Depends(get_current_user)):
    """All completed trades."""
    trades = await get_trades(200)
    return [
        {
            "symbol": t.symbol,
            "side": t.side,
            "qty": t.quantity,
            "entry": t.entry_price,
            "exit": t.exit_price,
            "pnl": t.net_pnl,
            "opened_at": t.opened_at,
            "closed_at": t.closed_at,
        }
        for t in trades
    ]
