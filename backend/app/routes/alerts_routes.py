"""Alerts routes — CRUD for price/RSI/volume alerts."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional
from backend.app.routes.auth_routes import get_current_user
from backend.app.services.alert_service import alert_service

router = APIRouter()

CONDITION_TYPES = [
    "PRICE_ABOVE",
    "PRICE_BELOW",
    "RSI_ABOVE",
    "RSI_BELOW",
    "VOLUME_SPIKE",
    "PERCENT_CHANGE",
]


class AlertCreate(BaseModel):
    symbol: str
    exchange: str = "NSE"
    condition_type: str
    trigger_value: float
    notes: Optional[str] = ""


@router.post("/")
async def create_alert(req: AlertCreate, user=Depends(get_current_user)):
    if req.condition_type not in CONDITION_TYPES:
        raise HTTPException(400, f"Invalid condition_type. Use: {CONDITION_TYPES}")
    result = await alert_service.create_alert(req.model_dump())
    return {"created": True, "alert": result}


@router.get("/")
async def list_alerts(user=Depends(get_current_user)):
    alerts = await alert_service.get_all_alerts()
    return {"alerts": alerts, "count": len(alerts)}


@router.delete("/{alert_id}")
async def delete_alert(alert_id: str, user=Depends(get_current_user)):
    await alert_service.delete_alert(alert_id)
    return {"deleted": alert_id}


@router.get("/condition-types")
async def condition_types():
    return {
        "types": CONDITION_TYPES,
        "descriptions": {
            "PRICE_ABOVE": "Alert when price goes ABOVE trigger_value",
            "PRICE_BELOW": "Alert when price goes BELOW trigger_value",
            "RSI_ABOVE": "Alert when RSI goes ABOVE trigger_value (e.g. 70 = overbought)",
            "RSI_BELOW": "Alert when RSI goes BELOW trigger_value (e.g. 30 = oversold)",
            "VOLUME_SPIKE": "Alert when volume exceeds trigger_value × average",
            "PERCENT_CHANGE": "Alert when intraday % change exceeds trigger_value",
        },
    }
