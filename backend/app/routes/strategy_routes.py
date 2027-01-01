"""Strategy CRUD routes."""

from typing import Any, Dict
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from backend.app.routes.auth_routes import get_current_user
from backend.app.db.crud import get_strategies, create_strategy, update_strategy

router = APIRouter()


class StrategyCreate(BaseModel):
    name: str
    description: str = ""
    strategy_type: str = "AI_AGENT"
    params: Dict[str, Any] = {}
    is_active: bool = False


@router.get("/")
async def list_strategies(user=Depends(get_current_user)):
    strategies = await get_strategies()
    return [
        {
            "id": s.id,
            "name": s.name,
            "type": s.strategy_type,
            "is_active": s.is_active,
            "pnl": s.total_pnl,
            "win_rate": s.win_rate,
            "trades": s.total_trades,
        }
        for s in strategies
    ]


@router.post("/")
async def add_strategy(req: StrategyCreate, user=Depends(get_current_user)):
    return await create_strategy(req.model_dump())


@router.put("/{strategy_id}")
async def modify_strategy(strategy_id: str, req: StrategyCreate, user=Depends(get_current_user)):
    await update_strategy(strategy_id, req.model_dump())
    return {"updated": strategy_id}


@router.post("/{strategy_id}/activate")
async def activate_strategy(strategy_id: str, user=Depends(get_current_user)):
    await update_strategy(strategy_id, {"is_active": True})
    return {"activated": strategy_id}


@router.post("/{strategy_id}/deactivate")
async def deactivate_strategy(strategy_id: str, user=Depends(get_current_user)):
    await update_strategy(strategy_id, {"is_active": False})
    return {"deactivated": strategy_id}
