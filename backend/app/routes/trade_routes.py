"""
Trade routes — all order types wired to real Zerodha service.
"""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.app.core.config import settings
from backend.app.core.logger import get_logger
from backend.app.routes.auth_routes import get_current_user
from backend.app.services.zerodha_service import zerodha_service
from backend.app.db.crud import save_order, get_orders, get_trades

router = APIRouter()
logger = get_logger("trade_routes")


def _enforce_execution_safety_gate() -> None:
    """Block unapproved live broker execution when safety locks are active."""
    if not settings.PAPER_TRADING and not settings.LIVE_EXECUTION_ENABLED:
        raise HTTPException(
            status_code=403,
            detail=(
                "Live broker order execution is locked (LIVE_EXECUTION_ENABLED=false). "
                "Use POST /api/quant/trade-ticket for human-in-the-loop manual tickets, "
                "enable PAPER_TRADING=true, or explicitly set LIVE_EXECUTION_ENABLED=true."
            ),
        )


class OrderRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=50)
    exchange: str = "NSE"
    side: str  # BUY or SELL
    quantity: int = Field(..., gt=0)
    product: str = "CNC"  # MIS, CNC, NRML, CO, BO
    order_type: str = "MARKET"
    variety: str = "regular"
    price: float = 0.0
    trigger_price: float = 0.0
    stop_loss: float = 0.0
    take_profit: float = 0.0
    squareoff: float = 0.0
    stoploss: float = 0.0
    trailing_stoploss: float = 0.0


class GTTRequest(BaseModel):
    symbol: str
    exchange: str = "NSE"
    quantity: int
    last_price: float
    stop_loss_price: float
    target_price: float


@router.post("/order")
async def place_order(req: OrderRequest, user=Depends(get_current_user)):
    """Place any type of order: MIS, CNC, BO, CO, AMO (subject to Hybrid Safety Gate)."""
    _enforce_execution_safety_gate()
    try:
        if req.side.upper() not in ("BUY", "SELL"):
            raise HTTPException(400, "side must be BUY or SELL")

        result = zerodha_service.place_order(
            symbol=req.symbol.upper(),
            exchange=req.exchange,
            side=req.side.upper(),
            quantity=req.quantity,
            product=req.product,
            order_type=req.order_type,
            variety=req.variety,
            price=req.price,
            trigger_price=req.trigger_price,
            squareoff=req.squareoff,
            stoploss=req.stoploss,
            trailing_stoploss=req.trailing_stoploss,
        )

        # Place GTT if SL/TP provided for delivery
        if req.product == "CNC" and req.stop_loss > 0 and req.take_profit > 0:
            entry = req.price or result.get("fill_price", 0)
            if entry:
                try:
                    gtt_id = zerodha_service.place_gtt_oco(
                        symbol=req.symbol.upper(),
                        exchange=req.exchange,
                        quantity=req.quantity,
                        last_price=entry,
                        stop_loss_price=req.stop_loss,
                        target_price=req.take_profit,
                    )
                    result["gtt_id"] = gtt_id
                except Exception:
                    pass

        return {"success": True, "order": result}
    except Exception as e:
        raise HTTPException(500, str(e))


@router.delete("/order/{order_id}")
async def cancel_order(order_id: str, variety: str = "regular", user=Depends(get_current_user)):
    _enforce_execution_safety_gate()
    result = zerodha_service.cancel_order(order_id, variety)
    return {"cancelled": result}


@router.put("/order/{order_id}")
async def modify_order(order_id: str, req: OrderRequest, user=Depends(get_current_user)):
    _enforce_execution_safety_gate()
    result = zerodha_service.modify_order(
        order_id=order_id,
        quantity=req.quantity,
        price=req.price,
        order_type=req.order_type,
    )
    return {"modified": result}


@router.get("/orders")
async def get_all_orders(user=Depends(get_current_user)):
    """All orders for today (from Kite + local DB)."""
    kite_orders = zerodha_service.get_orders()
    return {"orders": kite_orders}


@router.get("/order/{order_id}/history")
async def order_history(order_id: str, user=Depends(get_current_user)):
    return {"history": zerodha_service.get_order_history(order_id)}


@router.get("/trades")
async def today_trades(user=Depends(get_current_user)):
    return {"trades": zerodha_service.get_trades()}


@router.get("/positions")
async def get_positions(user=Depends(get_current_user)):
    return zerodha_service.get_positions()


@router.get("/holdings")
async def get_holdings(user=Depends(get_current_user)):
    return {"holdings": zerodha_service.get_holdings()}


@router.post("/gtt")
async def place_gtt(req: GTTRequest, user=Depends(get_current_user)):
    """Place OCO GTT (stop loss + target simultaneously)."""
    _enforce_execution_safety_gate()
    gtt_id = zerodha_service.place_gtt_oco(
        symbol=req.symbol,
        exchange=req.exchange,
        quantity=req.quantity,
        last_price=req.last_price,
        stop_loss_price=req.stop_loss_price,
        target_price=req.target_price,
    )
    return {"gtt_id": gtt_id}


@router.get("/gtts")
async def get_gtts(user=Depends(get_current_user)):
    return {"gtts": zerodha_service.get_gtts()}


@router.delete("/gtt/{gtt_id}")
async def delete_gtt(gtt_id: int, user=Depends(get_current_user)):
    _enforce_execution_safety_gate()
    return zerodha_service.delete_gtt(gtt_id)
