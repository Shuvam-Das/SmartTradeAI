"""
TradingView Webhook Bridge
Receives Pine Script alerts from TradingView and converts them
to live orders via Zerodha Kite Connect.

Pine Script alert message format (JSON):
{
  "secret": "TV_WEBHOOK_SECRET",
  "symbol": "NSE:INFY",
  "action": "BUY",           -- BUY / SELL / EXIT
  "qty": 10,
  "order_type": "MARKET",
  "product": "MIS",
  "price": 0,
  "strategy": "EMA_Cross",
  "comment": "EMA 20 crossed above EMA 50"
}
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel
from typing import Optional

from backend.app.core.config import settings
from backend.app.core.logger import get_logger
from backend.app.services.zerodha_service import zerodha_service
from backend.app.notifier import notifier

router = APIRouter()
logger = get_logger("webhook")


class TVAlert(BaseModel):
    secret: str
    symbol: str  # NSE:INFY or just INFY
    action: str  # BUY | SELL | EXIT
    qty: int = 1
    order_type: str = "MARKET"
    product: str = "MIS"
    price: float = 0.0
    trigger_price: float = 0.0
    strategy: Optional[str] = "TV_Alert"
    comment: Optional[str] = ""


@router.post("/tradingview")
async def tradingview_webhook(alert: TVAlert, request: Request):
    """
    Receive TradingView Pine Script alerts and place Zerodha orders.
    Secured by IP Whitelisting and an Agentic Sanity Check.
    """
    # 🔒 Security Phase 1: IP Whitelisting
    client_ip = request.client.host if request.client else "unknown"
    # Official TradingView IPs + Localhost for testing
    allowed_ips = [
        "52.89.214.238",
        "34.212.75.30",
        "54.218.53.128",
        "52.32.178.7",
        "127.0.0.1",
        "::1",
    ]
    if client_ip not in allowed_ips:
        logger.error("🚨 Webhook intrusion attempt from untrusted IP: %s", client_ip)
        raise HTTPException(403, "Access denied: Untrusted IP")

    # 🔒 Security Phase 2: Secret Validation
    expected = getattr(settings, "WEBHOOK_SECRET", "change_me_in_env")
    if alert.secret != expected:
        logger.warning("Invalid webhook secret from TV alert for %s", alert.symbol)
        raise HTTPException(403, "Invalid webhook secret")

    # ── Paper trading guard ──────────────────────────────────────────────────────
    if settings.PAPER_TRADING:
        logger.info("[PAPER] TV Alert: %s %s %s", alert.action, alert.symbol, alert.qty)
        await notifier.send_telegram(
            f"[TV] TradingView Alert (Paper)\n"
            f"Strategy: `{alert.strategy}`\n"
            f"Signal: `{alert.action} {alert.symbol}` — {alert.qty}\n"
            f"Comment: _{alert.comment}_"
        )
        return {
            "mode": "paper",
            "action": alert.action,
            "symbol": alert.symbol,
            "qty": alert.qty,
            "timestamp": datetime.now().isoformat(),
        }

    sym_part = alert.symbol
    exchange = "NSE"
    if ":" in sym_part:
        exchange, sym_part = sym_part.split(":", 1)

    # 🧠 Advanced Intelligence: Agentic Sanity Check (Smart Triggers)
    if alert.action.upper() in ["BUY", "SELL"] and not settings.PAPER_TRADING:
        from backend.app.agents.rag_agent import trading_agent

        logger.info("🤖 TV triggered Agentic Sanity Check for %s...", sym_part)
        try:
            decision = await trading_agent.analyze_symbol(sym_part, exchange=exchange)
            if decision.action != alert.action.upper() or decision.consensus_score < 0.6:
                logger.warning(
                    "❌ Smart Trigger Rejected TV Alert: AI Agent disagrees. "
                    "TV wanted %s, AI suggested %s (score: %.2f)",
                    alert.action.upper(),
                    decision.action,
                    decision.consensus_score,
                )
                await notifier.send_telegram(
                    f"🛡️ *SMART TRIGGER REJECTED*\n"
                    f"TV Alert requested `{alert.action.upper()} {sym_part}`\n"
                    f"AI Agent overrode it: `{decision.action}` (Confidence: {decision.consensus_score*100:.0f}%)"
                )
                return {"status": "rejected_by_ai", "reason": decision.reasoning}
        except Exception as e:
            logger.error("Agentic sanity check failed: %s", e)
            # If AI fails, we skip execution for safety
            raise HTTPException(500, "Internal AI validation failed")

    # ── Map action → order side ────────────────────────────────────────────────
    action = alert.action.upper()
    if action == "EXIT":
        # Close open position
        positions = zerodha_service.get_positions()
        net = {p["tradingsymbol"]: p for p in positions.get("net", [])}
        if sym_part in net:
            pos = net[sym_part]
            qty = abs(int(pos.get("quantity", 0)))
            side = "SELL" if pos["quantity"] > 0 else "BUY"
        else:
            return {"error": f"No open position in {sym_part} to exit"}
    elif action == "BUY":
        side = "BUY"
        qty = alert.qty
    elif action == "SELL":
        side = "SELL"
        qty = alert.qty
    else:
        raise HTTPException(400, f"Unknown action: {action}")

    # ── Place order via Kite ───────────────────────────────────────────────────
    try:
        order_id = zerodha_service.place_order(
            symbol=sym_part,
            exchange=exchange,
            transaction_type=side,
            quantity=qty,
            order_type=alert.order_type,
            product=alert.product,
            price=alert.price if alert.price > 0 else None,
            trigger_price=alert.trigger_price if alert.trigger_price > 0 else None,
        )
        logger.info("TV Alert executed: %s %s %s → order %s", side, sym_part, qty, order_id)

        await notifier.send_telegram(
            f"[TV] TradingView Alert — Order Placed!\n"
            f"Strategy: `{alert.strategy}`\n"
            f"Action: `{side} {sym_part}` × {qty}\n"
            f"Order ID: `{order_id}`\n"
            f"Comment: _{alert.comment}_"
        )
        return {
            "success": True,
            "order_id": order_id,
            "action": side,
            "symbol": sym_part,
            "qty": qty,
        }

    except Exception as e:
        logger.error("TV Webhook order failed: %s", e)
        await notifier.send_telegram(f"[ERR] TV Alert Order Failed: {sym_part} {side} — {str(e)[:100]}")
        raise HTTPException(500, f"Order failed: {str(e)}")


@router.get("/tradingview/test")
async def webhook_test():
    """Test endpoint to verify webhook URL is reachable."""
    return {
        "status": "active",
        "paper_trading": settings.PAPER_TRADING,
        "message": "TradingView webhook is ready. POST JSON alerts to /api/webhook/tradingview",
    }
