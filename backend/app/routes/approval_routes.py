"""Routes for Human-in-the-Loop strategy approvals."""

from fastapi import APIRouter, Depends, HTTPException
from typing import List, Dict, Any
from backend.app.routes.auth_routes import get_current_user
from backend.app.db.models import AsyncSessionLocal, Signal, ApprovalStatus
from backend.app.core.logger import get_logger
from sqlalchemy import select, update
from backend.app.services.zerodha_service import zerodha_service

logger = get_logger("approval_routes")
router = APIRouter()


@router.get("/pending")
async def get_pending_approvals(user=Depends(get_current_user)):
    """Get all signals pending human approval."""
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Signal)
            .where(Signal.approval_status == ApprovalStatus.PENDING_APPROVAL)
            .order_by(Signal.created_at.desc())
        )
        signals = result.scalars().all()
        return [
            {
                "id": s.id,
                "symbol": s.symbol,
                "action": s.action,
                "suggested_qty": s.suggested_qty,
                "suggested_sl": s.suggested_sl,
                "suggested_tp": s.suggested_tp,
                "price_at_signal": s.price_at_signal,
                "agent_reasoning": s.agent_reasoning,
                "sim_win_rate_pct": s.sim_win_rate_pct,
                "sim_max_drawdown_pct": s.sim_max_drawdown_pct,
                "validation_status": s.validation_status,
                "auditor_reasoning": s.auditor_reasoning,
                "consensus_score": s.consensus_score,
                "sentiment_score": s.sentiment_consensus,
                "value_score": s.value_consensus,
                "risk_score": s.risk_consensus,
                "created_at": s.created_at.isoformat() if s.created_at else None,
            }
            for s in signals
        ]


@router.post("/{signal_id}/approve")
async def approve_signal(signal_id: str, user=Depends(get_current_user)):
    """Approve a pending strategy and execute it live."""
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Signal).where(Signal.id == signal_id))
        signal = result.scalar_one_or_none()

        if not signal:
            raise HTTPException(status_code=404, detail="Signal not found")
        if signal.approval_status != ApprovalStatus.PENDING_APPROVAL:
            raise HTTPException(status_code=400, detail="Signal is not pending approval")

        # Execute using Zerodha
        try:
            order_result = zerodha_service.place_order(
                symbol=signal.symbol,
                exchange=signal.exchange,
                side=signal.action,
                quantity=signal.suggested_qty or 1,
                product="CNC",  # default
                order_type="MARKET",
            )

            # Place GTT if applicable
            if signal.suggested_sl and signal.suggested_tp:
                try:
                    zerodha_service.place_gtt_oco(
                        symbol=signal.symbol,
                        exchange=signal.exchange,
                        quantity=signal.suggested_qty or 1,
                        last_price=signal.price_at_signal,
                        stop_loss_price=signal.suggested_sl,
                        target_price=signal.suggested_tp,
                    )
                except Exception as e:
                    logger.warning("GTT placement failed during approval: %s", e)

            # Update DB
            signal.approval_status = ApprovalStatus.EXECUTED
            signal.is_executed = True
            signal.order_id = order_result.get("order_id")
            await db.commit()

            return {
                "status": "success",
                "order": order_result,
                "message": "Strategy approved and executed.",
            }

        except Exception as e:
            logger.error("Failed to execute approved signal: %s", e)
            raise HTTPException(status_code=500, detail=str(e))


@router.post("/{signal_id}/reject")
async def reject_signal(signal_id: str, user=Depends(get_current_user)):
    """Reject a pending strategy."""
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Signal).where(Signal.id == signal_id))
        signal = result.scalar_one_or_none()

        if not signal:
            raise HTTPException(status_code=404, detail="Signal not found")

        signal.approval_status = ApprovalStatus.REJECTED
        await db.commit()
        return {"status": "success", "message": "Strategy rejected."}
