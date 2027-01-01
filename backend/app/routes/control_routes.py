"""Control routes — Start/Stop/Pause/Panic the trading system."""

from fastapi import APIRouter, Depends
from backend.app.trading.orchestrator import orchestrator
from backend.app.routes.auth_routes import get_current_user

router = APIRouter()


@router.post("/start")
async def start_trading(user=Depends(get_current_user)):
    return await orchestrator.start()


@router.post("/pause")
async def pause_trading(user=Depends(get_current_user)):
    return await orchestrator.pause()


@router.post("/stop")
async def stop_trading(user=Depends(get_current_user)):
    return await orchestrator.stop()


@router.post("/panic")
async def panic_stop(user=Depends(get_current_user)):
    """Emergency stop — cancel all orders and close all positions immediately."""
    return await orchestrator.panic()


@router.get("/status")
async def get_status():
    return await orchestrator.get_status()


@router.get("/mode")
async def get_mode(user=Depends(get_current_user)):
    """Get current TRADING_MODE."""
    mode = await orchestrator._get_trading_mode()
    return {"mode": mode}


@router.post("/mode")
async def set_mode(mode: str, user=Depends(get_current_user)):
    """Set TRADING_MODE (AUTONOMOUS or COLLABORATIVE)."""
    if mode not in ("AUTONOMOUS", "COLLABORATIVE"):
        return {"status": "error", "message": "Invalid mode"}

    from backend.app.db.models import AsyncSessionLocal, SystemConfig
    from sqlalchemy import select, update

    async with AsyncSessionLocal() as db:
        # Check if exists
        result = await db.execute(select(SystemConfig).where(SystemConfig.key == "TRADING_MODE"))
        exists = result.scalar_one_or_none()

        if exists:
            await db.execute(update(SystemConfig).where(SystemConfig.key == "TRADING_MODE").values(value=mode))
        else:
            db.add(SystemConfig(key="TRADING_MODE", value=mode))

        await db.commit()

    return {"status": "success", "mode": mode}
