"""
SmartTrade AI v3.0 — Unified FastAPI Application Server.

Combines:
- AlgoTradingWithZerodha (RAG agent, autonomous orchestrator, Zerodha execution, options, screener, analytics, journal, approvals)
- QuantPulse India (read-only Kite v3 adapter, multi-factor scanner, auto-strategy synthesizer, walk-forward backtester, ML calibration, capital allocator, rebalancer, exact Indian brokerage calculator, Fernet crypto vault, NSE calendar, system watchdog)
- Hybrid Safe Defaults: Paper Trading + Human-in-the-Loop Manual Trade Tickets enabled by default; live orders double-locked behind PAPER_TRADING=false AND LIVE_EXECUTION_ENABLED=true.
"""
from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Dict, List

import pytz
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response

try:
    from apscheduler.schedulers.asyncio import AsyncIOScheduler
    from apscheduler.triggers.cron import CronTrigger
    from apscheduler.triggers.interval import IntervalTrigger
    _HAS_APSCHEDULER = True
except ImportError:
    AsyncIOScheduler = None
    _HAS_APSCHEDULER = False

try:
    from slowapi import Limiter, _rate_limit_exceeded_handler
    from slowapi.errors import RateLimitExceeded
    from slowapi.util import get_remote_address
    _HAS_SLOWAPI = True
except ImportError:
    _HAS_SLOWAPI = False

try:
    from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
    _HAS_PROMETHEUS = True
except ImportError:
    _HAS_PROMETHEUS = False

from backend.app.core.config import settings
from backend.app.core.logger import setup_logger
from backend.app.db.models import init_db
from backend.app.trading.orchestrator import orchestrator
from backend.app.services.zerodha_service import zerodha_service

# ── Route imports ──────────────────────────────────────────────────────────────
from backend.app.routes import (
    auth_routes,
    trade_routes,
    portfolio_routes,
    ai_routes,
    market_routes,
    kite_auth_routes,
    strategy_routes,
    backtest_routes,
    control_routes,
    screener_routes,
    alerts_routes,
    options_routes,
    webhook_routes,
    journal_routes,
    approval_routes,
    analytics_routes,
    quant_routes,
)

logger = setup_logger("server")
IST = pytz.timezone("Asia/Kolkata")

# ── Rate Limiter ───────────────────────────────────────────────────────────────
limiter = Limiter(key_func=get_remote_address) if _HAS_SLOWAPI else None

# ── Scheduler ──────────────────────────────────────────────────────────────────
scheduler = AsyncIOScheduler(timezone=IST) if _HAS_APSCHEDULER else None


def setup_scheduler():
    """Configure all scheduled trading jobs."""
    if scheduler is None:
        return

    # Pre-market (8:30 AM) — token refresh + KB update
    scheduler.add_job(
        orchestrator.pre_market_prep,
        trigger=CronTrigger(hour=8, minute=30, timezone=IST),
        id="pre_market_prep", replace_existing=True,
    )
    # Market open (9:15 AM) — morning scan
    scheduler.add_job(
        orchestrator.morning_scan,
        trigger=CronTrigger(hour=9, minute=15, timezone=IST),
        id="morning_scan", replace_existing=True,
    )
    scheduler.add_job(
        orchestrator.position_monitor,
        trigger=IntervalTrigger(minutes=5, timezone=IST),
        id="position_monitor", replace_existing=True,
    )
    # Deep Catalyst Research Bout (11:30 AM)
    scheduler.add_job(
        orchestrator.catalyst_research_bout,
        trigger=CronTrigger(hour=11, minute=30, timezone=IST),
        id="catalyst_research_bout", replace_existing=True,
    )
    # Mid-day scan (12:00 PM)
    scheduler.add_job(
        orchestrator.mid_day_scan,
        trigger=CronTrigger(hour=12, minute=0, timezone=IST),
        id="mid_day_scan", replace_existing=True,
    )
    # Pre-close review (2:30 PM)
    scheduler.add_job(
        orchestrator.pre_close_review,
        trigger=CronTrigger(hour=14, minute=30, timezone=IST),
        id="pre_close_review", replace_existing=True,
    )
    # Force close MIS (3:15 PM)
    scheduler.add_job(
        orchestrator.force_close_mis,
        trigger=CronTrigger(hour=15, minute=15, timezone=IST),
        id="force_close_mis", replace_existing=True,
    )
    # Commodity Evening Scan (7:00 PM)
    scheduler.add_job(
        orchestrator.evening_scan,
        trigger=CronTrigger(hour=19, minute=0, timezone=IST),
        id="evening_scan", replace_existing=True,
    )
    # EOD report (11:45 PM after MCX close)
    scheduler.add_job(
        orchestrator.eod_report,
        trigger=CronTrigger(hour=23, minute=45, timezone=IST),
        id="eod_report", replace_existing=True,
    )


# ── WebSocket Manager ──────────────────────────────────────────────────────────
class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.active_connections.append(ws)
        logger.info("WS client connected. Total: %d", len(self.active_connections))

    def disconnect(self, ws: WebSocket):
        if ws in self.active_connections:
            self.active_connections.remove(ws)
        logger.info("WS client disconnected. Total: %d", len(self.active_connections))

    async def broadcast(self, data: dict):
        payload = json.dumps(data)
        dead = []
        for ws in self.active_connections:
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


ws_manager = ConnectionManager()


def register_tick_handler():
    """Register Kite tick callback → broadcast to WebSocket clients safely from background thread."""
    try:
        main_loop = asyncio.get_running_loop()
    except RuntimeError:
        logger.warning("No running event loop found for tick handler.")
        return

    async def on_tick(ticks):
        if ws_manager.active_connections:
            await ws_manager.broadcast({"type": "tick", "data": ticks})

    def sync_on_tick(ticks):
        main_loop.call_soon_threadsafe(asyncio.create_task, on_tick(ticks))

    zerodha_service.register_tick_callback(sync_on_tick)


# ── App Lifespan ───────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup + shutdown logic."""
    # ── Startup ──
    os.makedirs("./data", exist_ok=True)
    os.makedirs("./logs", exist_ok=True)

    # Log startup banner
    logger.info("========================================================")
    logger.info("   >>> %s v%s (Mode: %s) <<<", settings.APP_NAME, settings.VERSION, settings.execution_mode)
    logger.info("========================================================")

    # Initialize database
    await init_db()
    logger.info("[OK] Database initialized")

    # Ensure default admin user exists
    from backend.app.db.crud import ensure_admin_exists
    await ensure_admin_exists()
    logger.info("[OK] Admin user ready")

    # Initialize RAG knowledge base (best-effort in local mode)
    try:
        from backend.app.agents.knowledge_base import knowledge_base
        asyncio.create_task(knowledge_base.initialize())
    except Exception as e:
        logger.warning("Knowledge base skipped in local mode: %s", e)

    # Initialize Alerts table (not in SQLAlchemy models — raw SQL table)
    from backend.app.services.alert_service import alert_service
    await alert_service.ensure_table_exists()
    logger.info("[OK] Alerts table ready")

    # Initialize Trade Journal table
    from backend.app.routes.journal_routes import ensure_journal_table
    await ensure_journal_table()
    logger.info("[OK] Journal table ready")

    # Initialize tick forwarding
    register_tick_handler()

    # Start scheduler
    if scheduler is not None:
        setup_scheduler()
        scheduler.start()
        logger.info("[OK] Scheduler started with %d jobs", len(scheduler.get_jobs()))

    # Hybrid safety: only auto-start orchestrator if explicitly allowed
    if not settings.REQUIRE_USER_APPROVAL and settings.is_live_execution_allowed:
        await orchestrator.start()
    else:
        logger.info("[SAFE MODE] Engine awaiting explicit start (mode=%s, require_approval=%s)", settings.execution_mode, settings.REQUIRE_USER_APPROVAL)

    yield  # ←─ App is running

    # ── Shutdown ──
    logger.info("[SHUTDOWN] Shutting down...")
    if scheduler is not None and scheduler.running:
        scheduler.shutdown(wait=False)
    zerodha_service.stop_ticker()


# ── Application ────────────────────────────────────────────────────────────────
app = FastAPI(
    title=settings.APP_NAME,
    description="Unified SmartTrade AI v3.0 — Quantitative Research, RAG Agentic AI & Hybrid Safe Zerodha Platform",
    version=settings.VERSION,
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url="/redoc" if settings.DEBUG else None,
    lifespan=lifespan,
)

# ── Middleware ─────────────────────────────────────────────────────────────────
if _HAS_SLOWAPI and limiter is not None:
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.all_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


# ── Routes ─────────────────────────────────────────────────────────────────────
app.include_router(auth_routes.router,        prefix="/api/auth",       tags=["Auth"])
app.include_router(kite_auth_routes.router,   prefix="/api/kite",       tags=["Kite OAuth"])
app.include_router(trade_routes.router,       prefix="/api/trade",      tags=["Trading"])
app.include_router(portfolio_routes.router,   prefix="/api/portfolio",  tags=["Portfolio"])
app.include_router(ai_routes.router,          prefix="/api/ai",         tags=["AI Agent"])
app.include_router(market_routes.router,      prefix="/api/market",     tags=["Market Data"])
app.include_router(strategy_routes.router,    prefix="/api/strategies", tags=["Strategies"])
app.include_router(backtest_routes.router,    prefix="/api/backtest",   tags=["Backtest"])
app.include_router(control_routes.router,     prefix="/api/control",    tags=["Control"])
app.include_router(screener_routes.router,    prefix="/api/screener",   tags=["Screener"])
app.include_router(alerts_routes.router,      prefix="/api/alerts",     tags=["Alerts"])
app.include_router(options_routes.router,     prefix="/api/options",    tags=["Options"])
app.include_router(analytics_routes.router,   prefix="/api/analytics",  tags=["Analytics"])
app.include_router(webhook_routes.router,     prefix="/api/webhook",    tags=["Webhooks"])
app.include_router(journal_routes.router,     prefix="/api/journal",    tags=["Journal"])
app.include_router(approval_routes.router,    prefix="/api/approvals",  tags=["Approvals"])
# ── Unified QuantPulse Engine Routes ───────────────────────────────────────────
app.include_router(quant_routes.router,       prefix="/api/quant",      tags=["QuantPulse Engine"])

# ── WebSocket ──────────────────────────────────────────────────────────────────
@app.websocket("/ws/market")
async def market_ws(websocket: WebSocket, token: str = ""):
    """
    Real-time market data WebSocket.
    Forwards KiteTicker ticks to connected frontend clients.
    """
    await ws_manager.connect(websocket)
    await websocket.send_json({
        "type": "connected",
        "message": "SmartTrade AI Market WebSocket connected",
        "timestamp": datetime.now(IST).isoformat(),
        "execution_mode": settings.execution_mode,
        "paper_trading": settings.PAPER_TRADING,
    })
    try:
        while True:
            data = await websocket.receive_text()
            try:
                msg = json.loads(data)
                if msg.get("action") == "subscribe":
                    symbols = msg.get("symbols", settings.watchlist_symbols)
                    tokens = [
                        t for s in symbols
                        if (t := zerodha_service.get_instrument_token(s)) is not None
                    ]
                    if tokens:
                        zerodha_service.start_ticker(tokens)
                    await websocket.send_json({
                        "type": "subscribed",
                        "symbols": symbols,
                        "tokens": tokens,
                    })
                elif msg.get("action") == "ping":
                    await websocket.send_json({"type": "pong", "ts": datetime.now(IST).isoformat()})
            except json.JSONDecodeError:
                pass
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)


# ── Metrics ────────────────────────────────────────────────────────────────────
@app.get("/metrics", tags=["System"])
async def metrics():
    """Prometheus metrics endpoint (when prometheus_client is installed)."""
    if not _HAS_PROMETHEUS:
        return Response(content="# prometheus_client not installed\n", media_type="text/plain")
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


# ── Health & Root ──────────────────────────────────────────────────────────────
@app.get("/", tags=["Root"])
async def root():
    return {
        "app": settings.APP_NAME,
        "version": settings.VERSION,
        "status": "running",
        "execution_mode": settings.execution_mode,
        "paper_trading": settings.PAPER_TRADING,
        "live_execution_enabled": settings.LIVE_EXECUTION_ENABLED,
        "require_user_approval": settings.REQUIRE_USER_APPROVAL,
        "market_open": zerodha_service.is_market_open,
        "endpoints": {
            "docs": "/docs",
            "health": "/health",
            "auth": "/api/auth",
            "trading": "/api/trade",
            "ai_agent": "/api/ai",
            "market": "/api/market",
            "portfolio": "/api/portfolio",
            "quant": "/api/quant",
            "trade_ticket": "/api/quant/trade-ticket",
            "security_vault": "/api/quant/security/status",
            "control": "/api/control",
        },
    }


@app.get("/health", tags=["System"])
async def health():
    """System health check for monitoring."""
    return {
        "status": "healthy",
        "app": settings.APP_NAME,
        "version": settings.VERSION,
        "timestamp": datetime.now(IST).isoformat(),
        "safety": {
            "execution_mode": settings.execution_mode,
            "paper_trading": settings.PAPER_TRADING,
            "live_execution_enabled": settings.LIVE_EXECUTION_ENABLED,
            "require_user_approval": settings.REQUIRE_USER_APPROVAL,
            "strict_live_data": settings.STRICT_LIVE_DATA,
        },
        "services": {
            "database": "ok",
            "quant_engine": "ready",
            "kite_token": zerodha_service.is_token_valid(),
            "kite_websocket": zerodha_service.is_ticker_connected,
            "scheduler": bool(scheduler and scheduler.running),
            "paper_trading": settings.PAPER_TRADING,
        },
        "trading": await orchestrator.get_status(),
    }
