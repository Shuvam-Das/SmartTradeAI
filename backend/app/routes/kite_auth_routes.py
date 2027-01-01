"""Kite OAuth flow + token management routes."""

from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import RedirectResponse, HTMLResponse
from backend.app.services.zerodha_service import zerodha_service
from backend.app.db.crud import save_kite_session
from backend.app.core.config import settings
from backend.app.core.logger import get_logger

router = APIRouter()
logger = get_logger("kite_auth")


@router.get("/login")
async def kite_login():
    """Redirect to Zerodha login page."""
    url = zerodha_service.get_login_url()
    return RedirectResponse(url=url)


@router.get("/callback")
async def kite_callback(request: Request):
    """Handle Zerodha redirect with request_token."""
    request_token = request.query_params.get("request_token")
    if not request_token:
        raise HTTPException(400, "No request_token in callback")
    try:
        session = await zerodha_service.exchange_request_token(request_token)
        await save_kite_session(session["access_token"], session.get("user_id"))
        return HTMLResponse(
            "<html><body style='font-family:sans-serif;text-align:center;padding:50px'>"
            "<h2>✅ Zerodha Login Successful!</h2>"
            f"<p>Welcome {session.get('user_name', '')}!</p>"
            "<p>You can close this window and return to the dashboard.</p>"
            "</body></html>"
        )
    except Exception as e:
        logger.error("Kite callback error: %s", e)
        raise HTTPException(500, str(e))


@router.get("/status")
async def kite_status():
    """Check if Kite token is valid."""
    valid = zerodha_service.is_token_valid()
    return {"token_valid": valid, "paper_trading": settings.PAPER_TRADING}


@router.post("/refresh")
async def refresh_token():
    """Manually trigger TOTP auto-login."""
    token = await zerodha_service.auto_login_totp()
    if token:
        return {"success": True, "message": "Token refreshed via TOTP"}
    return {
        "success": False,
        "message": "Auto-login failed. Please login manually via /api/kite/login",
    }
