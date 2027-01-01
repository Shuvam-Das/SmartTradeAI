"""FastAPI Web Server and REST API.

Provides clean REST endpoints for portfolio, market scanner, backtesting,
risk analytics, strategy lab, ML research, and logs, alongside serving the
responsive financial dashboard.
"""

from __future__ import annotations

import logging
import math
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from indian_quant_platform.alerts.notifier import AlertManager, AlertSeverity
from indian_quant_platform.backtesting.engine import BacktestEngine
from indian_quant_platform.backtesting.walk_forward import WalkForwardValidator
from indian_quant_platform.config.nse_calendar import get_market_session_status
from indian_quant_platform.config.logging_config import setup_logging
from indian_quant_platform.config.crypto_vault import SENSITIVE_ENV_KEYS, encrypt_env_file, encrypt_secret, get_secret_env, is_encrypted, mask_secret
from indian_quant_platform.config.settings import settings

setup_logging()
from indian_quant_platform.data.database import get_db
from indian_quant_platform.data.market_engine import MarketDataEngine
from indian_quant_platform.data.models import MarketRegime, OrderSide, SignalType, TradeSignal
from indian_quant_platform.ml.evaluator import MLEvaluator
from indian_quant_platform.paper_trading.execution_engine import EngineState, PaperExecutionEngine
from indian_quant_platform.scanner.regime import MarketRegimeDetector
from indian_quant_platform.scanner.stock_scanner import StockScanner
from indian_quant_platform.scheduler.job_runner import QuantScheduler
from indian_quant_platform.scheduler.system_watchdog import SystemWatchdog
from indian_quant_platform.strategies.strategy_lab import StrategyLab

logger = logging.getLogger(__name__)

# Initialize FastAPI App
app = FastAPI(
    title="Indian Stock Market Paper-Trading Platform",
    description="Professional-grade quantitative analysis and simulated paper-trading platform for Indian Equities (NSE).",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:8501",
        "http://localhost:8501",
        "http://127.0.0.1:8000",
        "http://localhost:8000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Core singletons
db = get_db()
market_engine = MarketDataEngine(db=db)
scanner = StockScanner(market_engine=market_engine)
strategy_lab = StrategyLab(db=db)
execution_engine = PaperExecutionEngine(db=db)
execution_engine.set_state(EngineState.PAUSED)  # Assistant mode: no auto-trades on startup
alert_manager = AlertManager(db=db)
system_watchdog = SystemWatchdog(alert_manager=alert_manager)
scheduler = QuantScheduler(
    market_engine=market_engine,
    scanner=scanner,
    execution_engine=execution_engine,
    alert_manager=alert_manager,
)
ml_evaluator = MLEvaluator(db=db)
backtest_engine = BacktestEngine(db=db)
wfv = WalkForwardValidator()
from indian_quant_platform.data.adapters.kite_ticker_ws import KiteTickStreamManager
tick_stream = KiteTickStreamManager()
market_engine.tick_stream = tick_stream
_oauth_states: set = set()

# Static directories
STATIC_DIR = Path(__file__).parent / "static"
TEMPLATES_DIR = Path(__file__).parent / "templates"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")




@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(f"Unhandled API error on {request.method} {request.url.path}: {exc}", exc_info=True)
    db.log_system_event("CRITICAL", "FastAPI", f"Unhandled error on {request.url.path}: {exc}")
    return JSONResponse(status_code=500, content={"detail": "Internal server error. Check storage/platform.log for details."})


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.url.scheme == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


@app.middleware("http")
async def optional_api_auth_middleware(request: Request, call_next):
    """Enforces Bearer / X-API-Key auth on /api/* when API_AUTH_TOKEN is configured."""
    token = settings.api_auth_token
    if token and request.url.path.startswith("/api/") and request.url.path != "/api/health":
        auth_hdr = request.headers.get("Authorization", "")
        api_key_hdr = request.headers.get("X-API-Key", "")
        if auth_hdr != f"Bearer {token}" and api_key_hdr != token:
            return JSONResponse(status_code=401, content={"detail": "Unauthorized: invalid or missing API token"})
    return await call_next(request)


@app.on_event("startup")
def startup_event():
    logger.info("Initializing Indian Quant Platform Web API...")
    # Seed symbols into instruments table
    for sym in settings.watchlist:
        db.execute(
            "INSERT INTO instruments (symbol, exchange, is_active) VALUES (?, 'NSE', 1) ON CONFLICT(symbol) DO NOTHING;",
            (sym,),
        )
    rows = db.fetch_all("SELECT symbol FROM instruments WHERE is_active = 1;")
    for r in rows:
        if r["symbol"] not in settings.watchlist:
            settings.watchlist.append(r["symbol"])
    system_watchdog.start()
    scheduler.start()


@app.on_event("shutdown")
def shutdown_event():
    scheduler.stop()
    system_watchdog.stop()
    tick_stream.stop()


# --- REST API Endpoints ---



@app.get("/api/market/pulse")
def get_market_pulse() -> Dict[str, Any]:
    """Returns live NIFTY 50 & SENSEX index values and overall market trend/sentiment."""
    nifty_q = market_engine.get_latest_quote("^NSEI")
    sensex_q = market_engine.get_latest_quote("^BSESN")
    vix_q = market_engine.get_latest_quote("^INDIAVIX")

    overall_trend = "UNKNOWN"
    trend_conf = 0.0
    try:
        df_n = market_engine.get_historical_dataframe("^NSEI", lookback_days=180)
        if not df_n.empty and len(df_n) >= 30:
            from indian_quant_platform.indicators.technical import calculate_all_indicators
            df_ind = calculate_all_indicators(df_n)
            reg, conf, _, _ = MarketRegimeDetector.detect_regime(df_ind)
            overall_trend = reg.value
            trend_conf = conf
    except Exception as e:
        logger.debug(f"Market pulse regime skipped: {e}")

    return {
        "nifty": nifty_q,
        "sensex": sensex_q,
        "india_vix": vix_q,
        "overall_trend": overall_trend,
        "trend_confidence": trend_conf,
        "strict_live_data": settings.strict_live_data,
    }


@app.get("/api/health")
def get_health() -> Dict[str, Any]:
    """System health, data freshness, and NSE market session status."""
    return {
        "status": "ONLINE",
        "watchdog": system_watchdog.get_status(),
        "app_name": settings.app_name,
        "version": settings.version,
        "environment": settings.environment,
        "market_session": get_market_session_status(),
        "market_engine": market_engine.get_engine_status(),
        "scheduler": scheduler.get_status(),
        "execution_state": execution_engine.state.value,
        "timestamp": datetime.now().isoformat(),
    }






class WatchlistAddRequest(BaseModel):
    symbol: str


@app.post("/api/watchlist/add")
def add_to_watchlist(req: WatchlistAddRequest) -> Dict[str, Any]:
    """Dynamically adds an NSE equity symbol (e.g. TRENT.NS) to the active watchlist."""
    raw = req.symbol.strip().upper()
    if not raw:
        raise HTTPException(status_code=400, detail="Symbol cannot be empty")
    sym = raw if (raw.endswith((".NS", ".BO")) or ":" in raw or raw.startswith("^")) else f"{raw}.NS"
    if sym not in settings.watchlist:
        settings.watchlist.append(sym)
        db.execute(
            "INSERT INTO instruments (symbol, exchange, is_active) VALUES (?, 'NSE', 1) ON CONFLICT(symbol) DO NOTHING;",
            (sym,),
        )
    return {"status": "ADDED", "symbol": sym, "watchlist": settings.watchlist}


@app.get("/api/instruments/search")
def search_instruments(q: str = Query(..., min_length=1)) -> Dict[str, Any]:
    """Searches NSE instruments (uses Kite master if configured, else formats .NS ticker)."""
    kite = market_engine.adapters.get("kite")
    results = kite.search_nse_instruments(q) if kite is not None else [f"{q.strip().upper().replace('.NS', '')}.NS"]
    return {"query": q, "results": results}


@app.get("/api/quote/{symbol}")
def get_live_quote_depth(symbol: str) -> Dict[str, Any]:
    """Returns live quote and 5-level market depth (when Kite is active) or fallback quote."""
    kite = market_engine.adapters.get("kite")
    if kite is not None and kite.is_configured():
        depth = kite.fetch_quote_with_depth(symbol)
        if depth:
            return depth
    q = market_engine.get_latest_quote(symbol)
    if not q:
        raise HTTPException(status_code=404, detail=f"Quote unavailable for {symbol}")
    return {"symbol": symbol, **q, "buy_depth": [], "sell_depth": []}


@app.get("/api/fno/summary")
def get_fno_summary(index: str = Query("NIFTY 50")) -> Dict[str, Any]:
    """Returns read-only index / NFO snapshot."""
    kite = market_engine.adapters.get("kite")
    if kite is None:
        return {"configured": False, "index": index}
    return kite.fetch_fno_summary(index)




class ProviderSwitchRequest(BaseModel):
    provider: str


@app.post("/api/provider")
def switch_data_provider(req: ProviderSwitchRequest) -> Dict[str, Any]:
    """Switches the active read-only market data provider ('yahoo', 'kite', 'mock', 'csv')."""
    try:
        market_engine.set_active_adapter(req.provider.strip().lower())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return market_engine.get_engine_status()


@app.delete("/api/watchlist/{symbol}")
def remove_from_watchlist(symbol: str) -> Dict[str, Any]:
    """Removes a symbol from the active watchlist."""
    sym = symbol.strip().upper()
    if sym in settings.watchlist:
        settings.watchlist.remove(sym)
    db.execute("UPDATE instruments SET is_active = 0 WHERE symbol = ?;", (sym,))
    return {"status": "REMOVED", "symbol": sym, "watchlist": settings.watchlist}


@app.get("/api/watchlist")
def get_watchlist() -> Dict[str, Any]:
    """Returns dynamic NSE watchlist symbols for all UI dropdowns and scanner."""
    return {
        "count": len(settings.watchlist),
        "symbols": settings.watchlist,
    }




@app.get("/api/zerodha/login-url")
def get_zerodha_login_url() -> Dict[str, Any]:
    """Returns official Kite Connect login URL for daily manual 2FA authentication."""
    kite = market_engine.adapters.get("kite")
    api_key = kite.api_key if kite else ""
    if not api_key:
        raise HTTPException(status_code=400, detail="Set KITE_API_KEY in .env first.")
    import secrets
    state_nonce = secrets.token_urlsafe(16)
    _oauth_states.add(state_nonce)
    return {"login_url": f"https://kite.zerodha.com/connect/login?v=3&api_key={api_key}&redirect_params=state%3D{state_nonce}", "state": state_nonce}


@app.get("/api/zerodha/callback", response_class=HTMLResponse)
def zerodha_oauth_callback(request_token: str = Query(...), state: Optional[str] = Query(None)):
    if state is not None and _oauth_states:
        if state not in _oauth_states:
            return HTMLResponse("<h3>Invalid OAuth state nonce (CSRF check failed).</h3>", status_code=403)
        _oauth_states.discard(state)
    """Exchanges Kite request_token for daily access_token using SHA-256 checksum and updates .env."""
    import hashlib
    import os
    import requests as req_lib

    kite = market_engine.adapters.get("kite")
    api_key = kite.api_key if kite else get_secret_env("KITE_API_KEY", "")
    api_secret = settings.kite_api_secret or get_secret_env("KITE_API_SECRET", "")
    if not api_key or not api_secret:
        return HTMLResponse("<h3>Missing KITE_API_KEY or KITE_API_SECRET in .env</h3>", status_code=400)

    checksum = hashlib.sha256(f"{api_key}{request_token}{api_secret}".encode("utf-8")).hexdigest()
    try:
        resp = req_lib.post(
            "https://api.kite.trade/session/token",
            headers={"X-Kite-Version": "3"},
            data={"api_key": api_key, "request_token": request_token, "checksum": checksum},
            timeout=10,
        )
        if resp.status_code != 200:
            return HTMLResponse(f"<h3>Kite Token Exchange Failed ({resp.status_code}): {resp.text}</h3>", status_code=400)
        access_token = resp.json().get("data", {}).get("access_token", "")
        if not access_token:
            return HTMLResponse("<h3>No access_token returned by Kite.</h3>", status_code=400)

        if kite:
            kite.access_token = access_token
            kite.is_healthy = True
            kite.last_error = None

        # Persist to .env in working directory if present
        env_path = Path(".env")
        if env_path.exists():
            lines = env_path.read_text(encoding="utf-8").splitlines()
            updated = False
            enc_token = encrypt_secret(access_token)
            for idx, ln in enumerate(lines):
                if ln.startswith("KITE_ACCESS_TOKEN="):
                    lines[idx] = f"KITE_ACCESS_TOKEN={enc_token}"
                    updated = True
                    break
            if not updated:
                lines.append(f"KITE_ACCESS_TOKEN={enc_token}")
            env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        return HTMLResponse(
            "<h2>Zerodha Kite Connected!</h2><p>Access token saved for today. You can close this tab and return to <a href='/'>India Quant Lab</a>.</p>"
        )
    except Exception as e:
        return HTMLResponse(f"<h3>Kite Callback Error: {e}</h3>", status_code=500)


@app.get("/api/portfolio/rebalance")
def get_portfolio_rebalance(max_stock_pct: float = Query(25.0), max_sector_pct: float = Query(35.0)) -> Dict[str, Any]:
    """Analyzes synced Zerodha holdings by stock/sector weights and suggests rebalance trims."""
    from indian_quant_platform.paper_trading.rebalancer import analyze_and_rebalance_holdings
    kite = market_engine.adapters.get("kite")
    holdings = kite.fetch_holdings() if (kite and kite.is_configured()) else []
    return analyze_and_rebalance_holdings(holdings, max_stock_pct=max_stock_pct, max_sector_pct=max_sector_pct)


@app.get("/api/fno/option-chain")
def get_option_chain_greeks(
    spot: float = Query(24200.0),
    volatility: float = Query(0.14),
    days_to_expiry: int = Query(7),
    step: int = Query(100),
) -> Dict[str, Any]:
    """Computes Black-Scholes Option Chain Greeks (Delta, Gamma, Theta, Vega) across +/- 5 strikes."""
    from indian_quant_platform.indicators.options_greeks import black_scholes_greeks

    t_years = max(days_to_expiry, 1) / 365.0
    atm = round(spot / step) * step
    strikes = [atm + i * step for i in range(-5, 6)]
    chain = []
    for k in strikes:
        ce = black_scholes_greeks(spot, k, t_years, volatility, option_type="CE")
        pe = black_scholes_greeks(spot, k, t_years, volatility, option_type="PE")
        chain.append({
            "strike": k,
            "is_atm": (k == atm),
            "ce_price": ce["price"],
            "ce_delta": ce["delta"],
            "ce_theta": ce["theta"],
            "ce_vega": ce["vega"],
            "pe_price": pe["price"],
            "pe_delta": pe["delta"],
            "pe_theta": pe["theta"],
            "pe_vega": pe["vega"],
        })
    return {"spot": spot, "atm_strike": atm, "days_to_expiry": days_to_expiry, "iv_pct": round(volatility * 100, 1), "chain": chain}


@app.get("/api/stream/status")
def get_stream_status() -> Dict[str, Any]:
    return tick_stream.get_status()


@app.post("/api/stream/start")
def start_tick_stream() -> Dict[str, Any]:
    kite = market_engine.adapters.get("kite")
    if not kite or not kite.is_configured():
        raise HTTPException(status_code=400, detail="Configure KITE_API_KEY and KITE_ACCESS_TOKEN first.")
    if not kite.instrument_token_map:
        kite.load_instrument_tokens(exchanges=("NSE", "BSE", "NFO", "BFO", "MCX", "CDS"))
    tokens = [kite.instrument_token_map[s] for s in settings.watchlist if s in kite.instrument_token_map]
    ok = tick_stream.start(kite.api_key, kite.access_token, tokens[:50])
    if not ok:
        raise HTTPException(status_code=400, detail=tick_stream.last_error or "Failed to start WebSocket stream.")
    return tick_stream.get_status()


@app.post("/api/stream/stop")
def stop_tick_stream() -> Dict[str, Any]:
    tick_stream.stop()
    return tick_stream.get_status()


@app.get("/api/zerodha/sync")
def sync_zerodha_readonly() -> Dict[str, Any]:
    """Read-only sync of Zerodha holdings, net positions, margins, and dynamic watchlist."""
    kite = market_engine.adapters.get("kite")
    if kite is None:
        return {"configured": False, "holdings": [], "positions": [], "orders": [], "trades": [], "available_cash": 0.0, "net_margin": 0.0}

    snap = kite.sync_account_snapshot()
    added_symbols: List[str] = []
    if snap.get("configured"):
        for item in snap.get("holdings", []) + snap.get("positions", []):
            tsym = str(item.get("tradingsymbol", "")).strip()
            exch = str(item.get("exchange", "NSE")).strip()
            if tsym and exch in ("NSE", "BSE", "NFO", "BFO", "MCX", "CDS"):
                sym_fmt = f"{tsym}.NS" if exch == "NSE" else (f"{tsym}.BO" if exch == "BSE" else f"{exch}:{tsym}")
                if sym_fmt not in settings.watchlist:
                    settings.watchlist.append(sym_fmt)
                    added_symbols.append(sym_fmt)
                    db.execute(
                        "INSERT INTO instruments (symbol, exchange, is_active) VALUES (?, ?, 1) ON CONFLICT(symbol) DO NOTHING;",
                        (sym_fmt, exch),
                    )
    # Attach current_state, BUY/SELL/HOLD indication, and Best Price (Target / SL / Add) to synced Zerodha holdings & positions
    for item in snap.get("holdings", []):
        qty = int(item.get("quantity", 0))
        avg_p = float(item.get("average_price", 0.0))
        ltp_p = float(item.get("last_price", 0.0))
        item["current_state"] = "DEMAT HOLDING" if qty > 0 else "CLOSED"
        if avg_p > 0 and ltp_p > 0:
            pct = ((ltp_p - avg_p) / avg_p) * 100.0
            target_p = round(max(ltp_p * 1.02, avg_p * 1.06), 2)
            sl_p = round(avg_p * 0.96, 2)
            item["target_price"] = target_p
            item["stop_loss_price"] = sl_p
            if pct >= 5.0:
                item["assistant_action"] = "SELL / BOOK PROFIT"
                item["best_price"] = round(ltp_p * 1.005, 2)
            elif pct <= -3.0:
                item["assistant_action"] = "SELL / STOP-LOSS"
                item["best_price"] = round(ltp_p * 0.998, 2)
            elif -2.0 <= pct <= 1.0:
                item["assistant_action"] = "BUY / ADD"
                item["best_price"] = round(ltp_p * 0.995, 2)
            else:
                item["assistant_action"] = "HOLD"
                item["best_price"] = target_p
        else:
            item["assistant_action"] = "HOLD"
            item["best_price"] = round(ltp_p, 2)
            item["target_price"] = round(ltp_p * 1.05, 2)
            item["stop_loss_price"] = round(ltp_p * 0.96, 2)

    for item in snap.get("positions", []):
        qty = int(item.get("quantity", 0))
        avg_p = float(item.get("average_price", 0.0))
        ltp_p = float(item.get("last_price", 0.0))
        item["current_state"] = "OPEN (LONG)" if qty > 0 else ("OPEN (SHORT)" if qty < 0 else "FLAT (CLOSED)")
        if qty != 0 and avg_p > 0 and ltp_p > 0:
            direction = 1 if qty > 0 else -1
            pct = ((ltp_p - avg_p) / avg_p) * 100.0 * direction
            target_p = round(avg_p * (1.025 if direction > 0 else 0.975), 2)
            sl_p = round(avg_p * (0.985 if direction > 0 else 1.015), 2)
            item["target_price"] = target_p
            item["stop_loss_price"] = sl_p
            if pct >= 1.5:
                item["assistant_action"] = "SELL / BOOK PROFIT" if direction > 0 else "BUY / COVER PROFIT"
                item["best_price"] = round(ltp_p * (1.002 if direction > 0 else 0.998), 2)
            elif pct <= -1.0:
                item["assistant_action"] = "SELL / STOP-LOSS" if direction > 0 else "BUY / STOP-LOSS"
                item["best_price"] = round(ltp_p, 2)
            else:
                item["assistant_action"] = "HOLD"
                item["best_price"] = target_p
        else:
            item["assistant_action"] = "FLAT"
            item["best_price"] = round(ltp_p, 2)
            item["target_price"] = round(ltp_p, 2)
            item["stop_loss_price"] = round(ltp_p, 2)

    snap["added_to_watchlist"] = added_symbols
    snap["watchlist"] = settings.watchlist
    return snap




class BudgetAllocateRequest(BaseModel):
    budget_inr: float = 0.0
    horizon: str = "ALL"
    max_stocks: int = 4


@app.post("/api/portfolio/allocate")
def allocate_budget_endpoint(req: BudgetAllocateRequest) -> Dict[str, Any]:
    """Builds a diversified whole-share allocation plan; if budget_inr <= 0, syncs live Zerodha available cash."""
    from indian_quant_platform.paper_trading.allocator import allocate_capital_plan
    budget = float(req.budget_inr or 0.0)
    budget_source = "custom"
    if budget <= 0:
        kite = market_engine.adapters.get("kite")
        if kite is not None and kite.is_configured():
            snap = kite.sync_account_snapshot()
            budget = float(snap.get("available_cash", 0.0))
            budget_source = "zerodha_available_cash"
    results = scanner.scan_universe(settings.watchlist, timeframe=settings.scan_timeframe)
    plan = allocate_capital_plan(
        budget_inr=budget,
        scan_results=results,
        horizon_filter=req.horizon.upper(),
        max_stocks=max(1, min(10, req.max_stocks)),
    )
    plan["budget_source"] = budget_source
    return plan


@app.get("/api/portfolio")
def get_portfolio() -> Dict[str, Any]:
    """Virtual portfolio summary and open positions."""
    summary = execution_engine.portfolio.get_summary()
    positions = [
        {
            "symbol": p.symbol,
            "side": p.side.value,
            "quantity": p.quantity,
            "average_price": p.average_price,
            "current_price": p.current_price,
            "stop_loss": p.stop_loss,
            "target_price": p.target_price,
            "unrealized_pnl": p.unrealized_pnl,
            "realized_pnl": p.realized_pnl,
            "opened_at": p.opened_at.strftime("%Y-%m-%d %H:%M"),
        }
        for p in execution_engine.portfolio.positions.values()
    ]
    return {"summary": summary, "positions": positions}


@app.get("/api/scanner")
def run_scanner(min_score: float = Query(0.0), timeframe: Optional[str] = Query(None)) -> Dict[str, Any]:
    """Runs real-time multi-factor scan on Indian stock watchlist."""
    results = scanner.scan_universe(settings.watchlist, min_score=min_score, timeframe=timeframe)
    data = []
    for r in results:
        data.append({
            "symbol": r.symbol,
            "price": r.current_price,
            "change_pct": r.change_pct,
            "volume": r.volume,
            "rvol": r.rvol,
            "regime": r.regime.value,
            "composite_score": r.composite_score,
            "trend_score": r.trend_score,
            "momentum_score": r.momentum_score,
            "volume_score": r.volume_score,
            "volatility_score": r.volatility_score,
            "candidate_signal": r.candidate_signal.value,
            "horizon": r.horizon,
            "htf_confluence": r.htf_confluence,
            "accumulation_pct": r.accumulation_pct,
            "suggested_entry": r.suggested_entry,
            "suggested_stop_loss": r.suggested_stop_loss,
            "suggested_target": r.suggested_target,
            "risk_reward_ratio": r.risk_reward_ratio,
            "explanation": r.explanation,
            "ema9": r.ema9,
            "ema20": r.ema20,
            "ema50": r.ema50,
            "ema200": r.ema200,
            "rsi14": r.rsi14,
            "macd_hist": r.macd_hist,
            "atr14": r.atr14,
        })
    return {"count": len(data), "results": data}


@app.get("/api/stock/{symbol}/candles")
def get_stock_candles(symbol: str, lookback_days: int = Query(180), timeframe: str = Query('1d')) -> Dict[str, Any]:
    """Returns OHLCV candles with indicator overlays for interactive charting."""
    tf = timeframe.lower().strip()
    if tf == "5m":
        eff_lookback = min(lookback_days, 5)
    elif tf == "15m":
        eff_lookback = min(lookback_days, 15)
    elif tf == "1h":
        eff_lookback = min(lookback_days, 45)
    else:
        eff_lookback = lookback_days

    df = market_engine.get_historical_dataframe(symbol, lookback_days=eff_lookback, timeframe=tf)
    if df.empty:
        raise HTTPException(status_code=404, detail=f"No data for {symbol}")

    from indian_quant_platform.indicators.technical import calculate_all_indicators
    df_ind = calculate_all_indicators(df)

    def _safe_float(val: Any, fallback: float) -> float:
        try:
            f = float(val)
            return f if math.isfinite(f) else fallback
        except (TypeError, ValueError):
            return fallback

    candles = []
    for dt, row in df_ind.iterrows():
        c_close = _safe_float(row.get("close"), 0.0)
        candles.append({
            "date": dt.strftime("%Y-%m-%d %H:%M" if tf != "1d" else "%Y-%m-%d") if hasattr(dt, "strftime") else str(dt)[:16],
            "open": _safe_float(row.get("open"), c_close),
            "high": _safe_float(row.get("high"), c_close),
            "low": _safe_float(row.get("low"), c_close),
            "close": c_close,
            "volume": _safe_float(row.get("volume"), 0.0),
            "ema9": _safe_float(row.get("ema9"), c_close),
            "vwap": _safe_float(row.get("vwap"), c_close),
            "ema20": _safe_float(row.get("ema20"), c_close),
            "ema50": _safe_float(row.get("ema50"), c_close),
            "ema200": _safe_float(row.get("ema200"), c_close),
            "rsi14": _safe_float(row.get("rsi14"), 50.0),
            "macd": _safe_float(row.get("macd"), 0.0),
            "macd_signal": _safe_float(row.get("macd_signal"), 0.0),
            "macd_hist": _safe_float(row.get("macd_hist"), 0.0),
            "bb_upper": _safe_float(row.get("bb_upper"), c_close),
            "bb_lower": _safe_float(row.get("bb_lower"), c_close),
        })

    regime, conf, expl, metrics = MarketRegimeDetector.detect_regime(df_ind)
    signals = strategy_lab.evaluate_all_strategies_latest(df, symbol)

    # Generate historical BUY / SELL chart markers using regime_based selector
    buy_markers = []
    sell_markers = []
    reg_strat = strategy_lab.get_strategy("regime_based")
    if reg_strat is not None:
        hist_sigs = reg_strat.generate_all_signals(df, symbol)
        for hs in hist_sigs:
            d_str = hs.timestamp.strftime("%Y-%m-%d %H:%M" if tf != "1d" else "%Y-%m-%d") if hasattr(hs.timestamp, "strftime") else str(hs.timestamp)[:16]
            if hs.signal_type == SignalType.BUY:
                buy_markers.append({"date": d_str, "price": hs.current_price, "reason": hs.reason})
            elif hs.signal_type == SignalType.SELL:
                sell_markers.append({"date": d_str, "price": hs.current_price, "reason": hs.reason})

    return {
        "symbol": symbol,
        "timeframe": tf,
        "candles": candles,
        "buy_markers": buy_markers,
        "sell_markers": sell_markers,
        "regime": {"name": regime.value, "confidence": conf, "explanation": expl, "metrics": metrics},
        "signals": [
            {
                "strategy": s.strategy_name,
                "signal": s.signal_type.value,
                "confidence": s.confidence_score,
                "entry": s.suggested_entry,
                "stop_loss": s.suggested_stop_loss,
                "target": s.suggested_target,
                "reason": s.reason,
            }
            for s in signals
        ],
    }


class BacktestRequest(BaseModel):
    strategy_name: str
    symbol: str
    lookback_days: int = 365
    initial_capital: float = 1_000_000.0


@app.post("/api/backtest/run")
def run_backtest_endpoint(req: BacktestRequest) -> Dict[str, Any]:
    """Runs on-demand backtest with equity curve, fees, and metrics."""
    strat = strategy_lab.get_strategy(req.strategy_name)
    if not strat:
        raise HTTPException(status_code=400, detail=f"Strategy {req.strategy_name} not found")

    df = market_engine.get_historical_dataframe(req.symbol, lookback_days=req.lookback_days)
    if df.empty:
        raise HTTPException(status_code=404, detail=f"No data for {req.symbol}")

    bench_df = market_engine.get_historical_dataframe(settings.benchmark_symbol, lookback_days=req.lookback_days)

    engine = BacktestEngine(initial_capital=req.initial_capital)
    res = engine.run_backtest(strat, df, req.symbol, benchmark_ohlcv=bench_df)

    eq_curve = [
        {"date": dt.strftime("%Y-%m-%d"), "equity": round(float(val), 2)}
        for dt, val in res.equity_curve.items()
    ]
    dd_curve = [
        {"date": dt.strftime("%Y-%m-%d"), "drawdown_pct": round(float(val) * 100.0, 2)}
        for dt, val in res.drawdown_curve.items()
    ]

    trade_log = [
        {
            "id": t.trade_id,
            "side": t.side.value,
            "entry_date": str(t.entry_date)[:10],
            "entry_price": t.entry_price,
            "exit_date": str(t.exit_date)[:10],
            "exit_price": t.exit_price,
            "quantity": t.quantity,
            "net_pnl": t.net_pnl,
            "return_pct": t.return_pct,
            "exit_reason": t.exit_reason,
            "regime": t.entry_regime.value,
        }
        for t in res.trades
    ]

    from indian_quant_platform.backtesting.metrics import run_monte_carlo_stress_test
    mc_stats = run_monte_carlo_stress_test([t.net_pnl for t in res.trades], req.initial_capital)

    return {
        "metrics": res.metrics.dict(),
        "monte_carlo": mc_stats,
        "equity_curve": eq_curve,
        "drawdown_curve": dd_curve,
        "trades": trade_log,
    }




class AutoStrategyRequest(BaseModel):
    symbol: str = "RELIANCE.NS"
    lookback_days: int = 365


@app.post("/api/strategies/auto-generate")
def auto_generate_strategy(req: AutoStrategyRequest) -> Dict[str, Any]:
    """Synthesizes an optimal CustomRuleStrategy from available market regime, indicators, 52W/Pivots/Supertrend/OBV, news sentiment, and historical backtest validation."""
    import json
    from indian_quant_platform.indicators.technical import calculate_all_indicators
    from indian_quant_platform.strategies.custom_builder import CustomRuleStrategy
    from indian_quant_platform.data.news_rss import fetch_market_news_sentiment

    df = market_engine.get_historical_dataframe(req.symbol, lookback_days=req.lookback_days)
    if df.empty or len(df) < 30:
        raise HTTPException(status_code=404, detail=f"Insufficient historical data to synthesize strategy for {req.symbol}")

    df_ind = calculate_all_indicators(df)
    latest = df_ind.iloc[-1]
    regime, reg_conf, reg_expl, _ = MarketRegimeDetector.detect_regime(df_ind)

    price = float(latest.get("close", 0.0))
    atr = float(latest.get("atr14", price * 0.015))
    atr_pct = (atr / price * 100.0) if price > 0 else 1.5
    adx = float(latest.get("adx14", 20.0))
    rsi = float(latest.get("rsi14", 50.0))
    rvol = float(latest.get("rvol", 1.0))
    dist_52w = float(latest.get("dist_52w_high_pct", 0.0))
    st_dir = int(latest.get("supertrend_dir", 1))
    obv_bull = float(latest.get("obv", 0.0)) >= float(latest.get("obv_ema20", 0.0))
    pivot_s1 = float(latest.get("pivot_s1", price * 0.98))
    pivot_r1 = float(latest.get("pivot_r1", price * 1.02))

    news_sentiment = "NEUTRAL"
    try:
        news = fetch_market_news_sentiment(limit=6)
        news_sentiment = str(news.get("market_sentiment", "NEUTRAL"))
    except Exception:
        pass

    # Candidate rule profiles tailored to market conditions
    candidates = [
        ("Trend-Momentum Ride", {"trend_ema": 50, "min_rsi": 48.0, "max_rsi": 72.0, "min_rvol": 1.1, "min_adx": 20.0, "require_macd_positive": True, "atr_mult_sl": 2.0, "atr_mult_tp": 3.5, "max_risk_per_trade_pct": 1.0}),
        ("Fast Swing Breakout", {"trend_ema": 20, "min_rsi": 50.0, "max_rsi": 75.0, "min_rvol": 1.2, "min_adx": 18.0, "require_macd_positive": True, "atr_mult_sl": 1.8, "atr_mult_tp": 3.2, "max_risk_per_trade_pct": 1.0}),
        ("Oversold Mean-Reversion", {"trend_ema": 200, "min_rsi": 30.0, "max_rsi": 55.0, "min_rvol": 0.9, "min_adx": 12.0, "require_macd_positive": False, "atr_mult_sl": 2.2, "atr_mult_tp": 3.0, "max_risk_per_trade_pct": 0.75}),
        ("High-Volatility Defensive", {"trend_ema": 50, "min_rsi": 45.0, "max_rsi": 65.0, "min_rvol": 1.3, "min_adx": 22.0, "require_macd_positive": True, "atr_mult_sl": 2.5, "atr_mult_tp": 4.0, "max_risk_per_trade_pct": 0.5}),
    ]

    best_score = -1e9
    best_name = candidates[0][0]
    best_params = candidates[0][1]
    best_metrics = None

    engine = BacktestEngine(initial_capital=1_000_000.0)
    for prof_name, p_dict in candidates:
        strat = CustomRuleStrategy(parameters=p_dict)
        bt_res = engine.run_backtest(strat, df, req.symbol)
        m = bt_res.metrics
        # Penalize zero-trade configs and deep drawdowns; bonus if profile aligns with live regime
        trade_bonus = 0.5 if m.total_trades >= 3 else -2.0
        regime_bonus = 0.0
        if regime == MarketRegime.BULLISH_TREND and "Trend" in prof_name:
            regime_bonus = 0.3
        elif regime == MarketRegime.SIDEWAYS and "Mean-Reversion" in prof_name:
            regime_bonus = 0.3
        elif regime == MarketRegime.HIGH_VOLATILITY and "Defensive" in prof_name:
            regime_bonus = 0.3
        score = float(m.sharpe_ratio) - (0.05 * float(m.max_drawdown_pct)) + trade_bonus + regime_bonus
        if score > best_score:
            best_score = score
            best_name = prof_name
            best_params = p_dict
            best_metrics = m

    # Persist synthesized strategy into StrategyLab & SQLite
    strategy_lab.update_strategy_parameters("custom_builder", best_params)
    db.execute(
        """
        INSERT INTO strategy_configs (strategy_name, symbol, params_json, is_active)
        VALUES ('custom_builder', ?, ?, 1)
        ON CONFLICT(strategy_name, symbol) DO UPDATE SET params_json = excluded.params_json;
        """,
        (req.symbol, json.dumps(best_params)),
    )

    best_strat = strategy_lab.get_strategy("custom_builder")
    latest_sig = best_strat.evaluate_bar(df_ind, len(df_ind) - 1, req.symbol)

    rationale = [
        f"Regime detected: {regime.value} ({reg_conf:.0f}% confidence) — selected {best_name} profile.",
        f"Volatility (ATR): {atr_pct:.2f}% — set Stop-Loss at {best_params['atr_mult_sl']}x ATR and Target at {best_params['atr_mult_tp']}x ATR.",
        f"Trend & Flow: Supertrend is {'BULLISH' if st_dir > 0 else 'BEARISH'}, OBV is {'Accumulating' if obv_bull else 'Distributing'}, 52W High distance: {dist_52w:.1f}%.",
        f"Key Levels: Pivot Support S1 = ₹{pivot_s1:.2f}, Resistance R1 = ₹{pivot_r1:.2f}; Market News Sentiment: {news_sentiment}.",
        f"Backtest Validation: Sharpe {best_metrics.sharpe_ratio:.2f}, Return {best_metrics.total_return_pct:.2f}%, Win Rate {best_metrics.win_rate_pct:.1f}%, Max DD {best_metrics.max_drawdown_pct:.2f}% ({best_metrics.total_trades} trades).",
    ]

    return {
        "symbol": req.symbol,
        "selected_profile": best_name,
        "regime": regime.value,
        "parameters": best_params,
        "rationale": rationale,
        "latest_context": {
            "price": round(price, 2),
            "atr_pct": round(atr_pct, 2),
            "adx14": round(adx, 1),
            "rsi14": round(rsi, 1),
            "rvol": round(rvol, 2),
            "dist_52w_high_pct": round(dist_52w, 2),
            "supertrend": "BULLISH" if st_dir > 0 else "BEARISH",
            "obv_trend": "ACCUMULATING" if obv_bull else "DISTRIBUTING",
            "pivot_s1": round(pivot_s1, 2),
            "pivot_r1": round(pivot_r1, 2),
            "news_sentiment": news_sentiment,
        },
        "backtest": {
            "sharpe_ratio": round(float(best_metrics.sharpe_ratio), 2),
            "total_return_pct": round(float(best_metrics.total_return_pct), 2),
            "win_rate_pct": round(float(best_metrics.win_rate_pct), 1),
            "max_drawdown_pct": round(float(best_metrics.max_drawdown_pct), 2),
            "total_trades": int(best_metrics.total_trades),
        },
        "latest_signal": {
            "signal": latest_sig.signal_type.value,
            "confidence": round(float(latest_sig.confidence_score), 1),
            "entry": latest_sig.suggested_entry,
            "stop_loss": latest_sig.suggested_stop_loss,
            "target": latest_sig.suggested_target,
            "reason": latest_sig.reason,
        },
    }


class CustomStrategyConfigRequest(BaseModel):
    trend_ema: int = 50
    min_rsi: float = 45.0
    max_rsi: float = 70.0
    min_rvol: float = 1.2
    min_adx: float = 18.0
    require_macd_positive: bool = True
    atr_mult_sl: float = 2.0
    atr_mult_tp: float = 3.5
    max_risk_per_trade_pct: float = 1.0


@app.post("/api/strategies/custom")
def configure_and_run_custom_strategy(req: CustomStrategyConfigRequest) -> Dict[str, Any]:
    """Updates custom_builder strategy parameters, persists to SQLite, and screens the watchlist."""
    import json
    params = req.dict() if hasattr(req, "dict") else req.model_dump()
    strategy_lab.update_strategy_parameters("custom_builder", params)
    db.execute(
        """
        INSERT INTO strategy_configs (strategy_name, symbol, params_json, is_active)
        VALUES ('custom_builder', 'GLOBAL', ?, 1)
        ON CONFLICT(strategy_name, symbol) DO UPDATE SET params_json=excluded.params_json;
        """,
        (json.dumps(params),),
    )

    strat = strategy_lab.get_strategy("custom_builder")
    matches = []
    for sym in settings.watchlist:
        df = market_engine.get_historical_dataframe(sym, lookback_days=250, timeframe=settings.scan_timeframe)
        if df.empty or len(df) < 35:
            continue
        sig = strat.generate_latest_signal(df, sym)
        # Enforce Stop-Loss & Risk sizing as mandatory part of final strategy output
        risk_pct = min(2.0, max(0.25, float(req.max_risk_per_trade_pct)))
        stop_dist = max(abs(sig.current_price - sig.suggested_stop_loss), sig.current_price * 0.005)
        target_dist = abs(sig.suggested_target - sig.current_price)
        rr_ratio = round(target_dist / (stop_dist + 1e-10), 2)
        risk_budget = execution_engine.portfolio.total_equity * (risk_pct / 100.0)
        risk_qty = max(1, int(risk_budget / stop_dist)) if sig.signal_type != SignalType.NO_TRADE else 0

        matches.append({
            "symbol": sym,
            "signal": sig.signal_type.value,
            "confidence": sig.confidence_score,
            "price": sig.current_price,
            "stop_loss": sig.suggested_stop_loss,
            "target": sig.suggested_target,
            "risk_reward": rr_ratio,
            "suggested_qty": risk_qty,
            "max_risk_inr": round(risk_qty * stop_dist, 2),
            "reason": sig.reason,
        })
    matches.sort(key=lambda x: (x["signal"] != "NO_TRADE", x["confidence"]), reverse=True)
    return {"status": "UPDATED", "parameters": params, "results": matches}




@app.post("/api/backtest/sensitivity")
def run_backtest_sensitivity(req: BacktestRequest) -> Dict[str, Any]:
    """Runs 2D ATR Stop-Loss x Take-Profit parameter sensitivity sweep."""
    strat = strategy_lab.get_strategy(req.strategy_name)
    if not strat:
        raise HTTPException(status_code=400, detail=f"Strategy {req.strategy_name} not found")
    df = market_engine.get_historical_dataframe(req.symbol, lookback_days=req.lookback_days)
    if df.empty:
        raise HTTPException(status_code=404, detail=f"No data for {req.symbol}")
    return wfv.run_parameter_sensitivity(strat, df, req.symbol)


@app.get("/api/strategies/rank")
def rank_strategies_endpoint(symbol: str = Query("RELIANCE.NS")) -> Dict[str, Any]:
    """Walk-forward ranks all 9 strategies with out-of-sample anti-overfit scorecards."""
    df = market_engine.get_historical_dataframe(symbol, lookback_days=500)
    strategies = strategy_lab.get_all_strategies()
    scorecards = wfv.rank_strategies(strategies, df, symbol)
    return {
        "symbol": symbol,
        "rankings": [
            {
                "strategy": sc.strategy_name,
                "final_rank_score": sc.final_composite_rank_score,
                "verdict": sc.verdict,
                "is_sharpe": sc.in_sample_sharpe,
                "oos_sharpe": sc.out_of_sample_sharpe,
                "oos_return_pct": sc.out_of_sample_return_pct,
                "oos_drawdown_pct": sc.out_of_sample_drawdown_pct,
                "oos_win_rate_pct": sc.out_of_sample_win_rate_pct,
                "oos_profit_factor": sc.out_of_sample_profit_factor,
                "oos_trades": sc.out_of_sample_trades,
                "overfit_penalty": sc.overfit_penalty_score,
            }
            for sc in scorecards
        ],
    }


@app.get("/api/ml/train")
def train_ml_model(symbol: str = Query("RELIANCE.NS")) -> Dict[str, Any]:
    """Trains and validates ML probability model on out-of-sample data."""
    df = market_engine.get_historical_dataframe(symbol, lookback_days=700)
    report = ml_evaluator.train_and_evaluate(df, symbol)
    if not report:
        raise HTTPException(status_code=400, detail="Insufficient data to train ML model")
    return {
        "model_name": report.model_name,
        "version": report.version,
        "symbol": report.symbol,
        "train_samples": report.train_samples,
        "test_samples": report.test_samples,
        "accuracy_pct": report.test_accuracy_pct,
        "precision_pct": report.test_precision_pct,
        "recall_pct": report.test_recall_pct,
        "roc_auc": report.test_roc_auc,
        "brier_score": report.test_brier_score,
        "baseline_brier": report.baseline_brier_score,
        "high_confidence_win_rate_pct": report.high_confidence_win_rate_pct,
        "feature_importances": report.feature_importances,
        "is_approved": report.is_approved,
        "verdict": report.verdict,
    }




@app.get("/api/risk/analytics")
def get_risk_analytics() -> Dict[str, Any]:
    """Returns 60-day portfolio correlation matrix and 1-day 95% Value-at-Risk (VaR)."""
    from indian_quant_platform.paper_trading.risk_analytics import compute_correlation_and_var
    return compute_correlation_and_var(
        symbols=settings.watchlist,
        market_engine=market_engine,
        portfolio_value=execution_engine.portfolio.total_equity,
    )


class JournalEntryRequest(BaseModel):
    symbol: str
    side: str
    quantity: int
    entry_price: float
    exit_price: Optional[float] = None
    strategy_name: str = "manual"
    notes: str = ""


@app.post("/api/journal")
def add_journal_entry(req: JournalEntryRequest) -> Dict[str, Any]:
    """Records a manual trade execution into the persistent Trade Journal."""
    import uuid
    j_id = str(uuid.uuid4())[:8]
    pnl = 0.0
    if req.exit_price is not None and req.exit_price > 0:
        diff = (req.exit_price - req.entry_price) if req.side.upper() == "BUY" else (req.entry_price - req.exit_price)
        pnl = round(diff * req.quantity, 2)
    now_iso = datetime.now().isoformat()
    db.execute(
        """
        INSERT INTO trade_journal (id, symbol, side, quantity, entry_price, exit_price, pnl, strategy_name, notes, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (j_id, req.symbol.upper(), req.side.upper(), req.quantity, req.entry_price, req.exit_price, pnl, req.strategy_name, req.notes, now_iso),
    )
    return {"status": "RECORDED", "id": j_id, "pnl": pnl}


@app.get("/api/journal")
def list_journal_entries(limit: int = Query(50)) -> List[Dict[str, Any]]:
    return db.fetch_all(
        "SELECT id, symbol, side, quantity, entry_price, exit_price, pnl, strategy_name, notes, created_at FROM trade_journal ORDER BY created_at DESC LIMIT ?;",
        (limit,),
    )


@app.get("/api/journal/export", response_class=PlainTextResponse)
def export_journal_csv():
    """Exports trade journal entries as a downloadable CSV file."""
    import csv
    import io
    rows = db.fetch_all(
        "SELECT id, created_at, symbol, side, quantity, entry_price, exit_price, pnl, strategy_name, notes FROM trade_journal ORDER BY created_at DESC;"
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["ID", "Date", "Symbol", "Side", "Quantity", "EntryPrice", "ExitPrice", "PnL_INR", "Strategy", "Notes"])
    for r in rows:
        writer.writerow([r["id"], r["created_at"], r["symbol"], r["side"], r["quantity"], r["entry_price"], r["exit_price"], r["pnl"], r["strategy_name"], r["notes"]])
    return PlainTextResponse(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=trade_journal.csv"},
    )


@app.get("/api/risk/dashboard")
def get_risk_dashboard() -> Dict[str, Any]:
    """Risk analytics and circuit breaker warnings."""
    return execution_engine.risk_manager.get_risk_dashboard_data()


@app.post("/api/engine/control")
def control_engine(action: str = Query(...)) -> Dict[str, Any]:
    """Engine controls: 'pause', 'resume', 'emergency_stop', 'run_cycle'."""
    act = action.lower()
    if act == "pause":
        execution_engine.set_state(EngineState.PAUSED)
        return {"status": "PAUSED"}
    elif act == "resume":
        execution_engine.set_state(EngineState.RUNNING)
        return {"status": "RUNNING"}
    elif act == "emergency_stop":
        res = execution_engine.emergency_stop()
        return res
    elif act == "run_cycle":
        res = scheduler.run_cycle_now()
        return res
    else:
        raise HTTPException(status_code=400, detail=f"Unknown action: {action}")




@app.get("/api/news/sentiment")
def get_news_sentiment(limit: int = Query(10)) -> Dict[str, Any]:
    """Fetches free public Indian market RSS headlines and scores corporate event sentiment."""
    from indian_quant_platform.data.news_rss import fetch_market_news_sentiment
    return fetch_market_news_sentiment(limit=limit)


@app.get("/api/assistant/morning-briefing")
def get_morning_briefing() -> Dict[str, Any]:
    """Generates Morning Briefing with VIX-adaptive risk limits and top setups."""
    from indian_quant_platform.scheduler.assistant_routines import generate_morning_briefing
    return generate_morning_briefing(market_engine, scanner)


@app.get("/api/assistant/eod-digest")
def get_eod_digest() -> Dict[str, Any]:
    """Returns End-of-Day summary of signals, alerts, and manual journal P&L."""
    from indian_quant_platform.scheduler.assistant_routines import generate_eod_digest
    return generate_eod_digest(db)


@app.post("/api/system/backup")
def trigger_database_backup() -> Dict[str, Any]:
    """Creates an immediate timestamped SQLite backup under storage/backups/."""
    from indian_quant_platform.scheduler.assistant_routines import backup_database
    path = backup_database(db.db_path)
    return {"status": "BACKUP_CREATED", "filename": path.name}


@app.get("/api/alerts")
def get_alerts(limit: int = Query(50)) -> List[Dict[str, Any]]:
    return alert_manager.get_recent_alerts(limit)


@app.get("/api/orders")
def get_orders(limit: int = Query(50)) -> List[Dict[str, Any]]:
    return execution_engine.get_recent_orders(limit)


@app.get("/api/logs")
def get_audit_logs(limit: int = Query(50)) -> List[Dict[str, Any]]:
    query = """
    SELECT id, timestamp, level, module, message, details_json
    FROM system_logs
    ORDER BY timestamp DESC
    LIMIT ?;
    """
    return db.fetch_all(query, (limit,))




class TradeTicketRequest(BaseModel):
    symbol: str
    signal_type: str
    entry: float
    stop_loss: float
    target: float
    atr: float = 0.0


@app.post("/api/trade-ticket")
def generate_manual_trade_ticket(req: TradeTicketRequest) -> Dict[str, Any]:
    """Stages a risk-sized manual trade ticket for review (does NOT place any broker order)."""
    try:
        sig_type = SignalType(req.signal_type.upper())
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid signal_type: {req.signal_type}")

    if sig_type == SignalType.NO_TRADE:
        return {
            "approved": False,
            "reason": "NO_TRADE signal — no manual trade ticket generated.",
            "ticket_text": "",
        }

    sig = TradeSignal(
        symbol=req.symbol,
        strategy_name="manual_ticket",
        timestamp=datetime.now(),
        signal_type=sig_type,
        confidence_score=0.0,
        current_price=req.entry,
        suggested_entry=req.entry,
        suggested_stop_loss=req.stop_loss,
        suggested_target=req.target,
        reason="Manual trade ticket staged from scanner",
        market_regime=MarketRegime.UNKNOWN,
    )

    atr_val = req.atr if req.atr > 0 else req.entry * 0.015
    risk_res = execution_engine.risk_manager.evaluate_signal_pre_trade(sig, atr=atr_val)

    if not risk_res.is_approved:
        return {
            "approved": False,
            "reason": risk_res.rejection_reason,
            "ticket_text": "",
        }

    side = OrderSide.BUY if sig_type == SignalType.BUY else OrderSide.SELL
    fees = execution_engine.fee_calculator.calculate_fees(req.entry, risk_res.approved_quantity, side)
    nse_sym = req.symbol.replace(".NS", "")

    ticket_text = (
        f"MANUAL TRADE TICKET (NOT EXECUTED)\n"
        f"Exchange: NSE | Symbol: {nse_sym} | Side: {side.value}\n"
        f"Qty (1% Risk Sized): {risk_res.approved_quantity}\n"
        f"Entry: ₹{req.entry:.2f} | Stop-Loss: ₹{req.stop_loss:.2f} | Target: ₹{req.target:.2f}\n"
        f"Max Risk: ₹{risk_res.estimated_risk_amount:.2f} | Est. Charges: ₹{fees.total_cost:.2f}"
    )

    zerodha_note = ""
    final_qty = risk_res.approved_quantity
    kite = market_engine.adapters.get("kite")
    if kite is not None and kite.is_configured():
        snap = kite.sync_account_snapshot()
        held_syms = {str(h.get("tradingsymbol", "")).upper() for h in snap.get("holdings", [])}
        avail_cash = float(snap.get("available_cash", 0.0))
        if avail_cash > 0 and req.entry > 0:
            cash_capped_qty = int(avail_cash / req.entry)
            if cash_capped_qty < final_qty:
                final_qty = max(0, cash_capped_qty)
                zerodha_note = f"Qty capped to {final_qty} by Zerodha available cash (₹{avail_cash:,.2f}). "
        if nse_sym.upper() in held_syms:
            zerodha_note += f"Note: {nse_sym} is already in your synced Zerodha holdings."

    if final_qty < 1:
        return {
            "approved": False,
            "reason": "Insufficient Zerodha available cash for 1 share while respecting risk limits.",
            "ticket_text": "",
        }

    return {
        "approved": True,
        "zerodha_note": zerodha_note,
        "symbol": nse_sym,
        "side": side.value,
        "quantity": final_qty,
        "entry": req.entry,
        "stop_loss": req.stop_loss,
        "target": req.target,
        "estimated_risk_inr": risk_res.estimated_risk_amount,
        "estimated_charges_inr": fees.total_cost,
        "ticket_text": ticket_text,
    }


# --- Main Web UI ---

@app.get("/", response_class=HTMLResponse)
def serve_dashboard():
    """Serves the main HTML5/Plotly responsive dashboard."""
    index_file = TEMPLATES_DIR / "index.html"
    if not index_file.exists():
        return HTMLResponse("<h1>Dashboard template not found</h1>", status_code=500)
    with open(index_file, "r", encoding="utf-8") as f:
        return HTMLResponse(f.read())


@app.get("/api/security/status")
def get_security_encryption_status() -> Dict[str, Any]:
    """Reports encryption status of sensitive .env keys without ever exposing raw secrets."""
    import os
    env_status = {}
    for k in SENSITIVE_ENV_KEYS:
        raw = os.getenv(k, "").strip()
        dec = get_secret_env(k, "") if raw else ""
        env_status[k] = {
            "configured": bool(raw),
            "encrypted": is_encrypted(raw) if raw else False,
            "masked": mask_secret(dec) if dec else "",
        }
    return {
        "algorithm": "Fernet (AES-128-CBC + HMAC-SHA256) + PBKDF2-SHA256 / Windows DPAPI",
        "keys": env_status,
    }


@app.post("/api/security/encrypt-env")
def encrypt_env_secrets_endpoint() -> Dict[str, Any]:
    """Encrypts all plaintext sensitive keys in .env in-place using industry-standard Fernet encryption."""
    return encrypt_env_file(Path(".env"))


@app.get("/api/system/watchdog")
def get_system_watchdog_status() -> Dict[str, Any]:
    """Returns live process heartbeat, business-hours keep-awake state, and any detected sleep/freeze gaps."""
    return system_watchdog.get_status()
