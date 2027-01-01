"""
Unified QuantPulse API Router (/api/quant/*).

Bridges all tested quantitative research, risk analytics, capital allocation,
strategy synthesis, ML calibration, human-in-the-loop manual trade tickets,
crypto vault security, NSE calendar, and system watchdog capabilities from
`indian_quant_platform` directly into the unified SmartTrade AI FastAPI server.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from backend.app.core.config import settings

router = APIRouter()

_qp_api_module = None


def _get_qp():
    """Lazily import `indian_quant_platform.web.api` with initialized engines."""
    global _qp_api_module
    if _qp_api_module is None:
        from indian_quant_platform.web import api as qp_api
        _qp_api_module = qp_api
    return _qp_api_module


# ── Request Models ─────────────────────────────────────────────────────────────

class BrokerageEstimateRequest(BaseModel):
    price: float = Field(..., gt=0)
    quantity: int = Field(..., gt=0)
    side: str = "BUY"
    is_intraday: bool = False
    slippage_pct: Optional[float] = None


class TradeTicketPayload(BaseModel):
    symbol: str
    signal_type: str = "BUY"
    entry: float = Field(..., gt=0)
    stop_loss: float = Field(..., gt=0)
    target: float = Field(..., gt=0)
    atr: float = 0.0


class AllocatePayload(BaseModel):
    budget_inr: float = 0.0  # <= 0 uses live Zerodha available cash when synced
    horizon: str = "ALL"
    max_stocks: int = Field(default=4, ge=1, le=15)


class BacktestPayload(BaseModel):
    strategy_name: str
    symbol: str = "RELIANCE.NS"
    lookback_days: int = 365
    initial_capital: float = 1_000_000.0


class AutoStrategyPayload(BaseModel):
    symbol: str = "RELIANCE.NS"
    lookback_days: int = 365


class CustomStrategyPayload(BaseModel):
    trend_ema: int = 50
    min_rsi: float = 45.0
    max_rsi: float = 70.0
    min_rvol: float = 1.2
    min_adx: float = 18.0
    require_macd_positive: bool = True
    atr_mult_sl: float = 2.0
    atr_mult_tp: float = 3.5
    max_risk_per_trade_pct: float = 1.0


class JournalPayload(BaseModel):
    symbol: str
    side: str
    quantity: int = Field(..., gt=0)
    entry_price: float = Field(..., gt=0)
    exit_price: Optional[float] = None
    strategy_name: str = "manual"
    notes: str = ""


class WatchlistAddPayload(BaseModel):
    symbol: str


class ProviderSwitchPayload(BaseModel):
    provider: str


# ── Safety Mode & System Endpoints ─────────────────────────────────────────────

@router.get("/safety-mode")
def get_safety_mode() -> Dict[str, Any]:
    """Reports hybrid execution safety locks and broker guard configuration."""
    return {
        "execution_mode": settings.execution_mode,
        "paper_trading": settings.PAPER_TRADING,
        "live_execution_enabled": settings.LIVE_EXECUTION_ENABLED,
        "require_user_approval": settings.REQUIRE_USER_APPROVAL,
        "strict_live_data": settings.STRICT_LIVE_DATA,
        "is_live_execution_allowed": settings.is_live_execution_allowed,
        "market_region": settings.MARKET_REGION,
        "read_only_quant_adapter": True,
        "external_mcp_enabled": settings.USE_EXTERNAL_MCP,
    }


@router.get("/health")
def quant_health() -> Dict[str, Any]:
    return _get_qp().get_health()


@router.get("/system/calendar")
def nse_calendar_status() -> Dict[str, Any]:
    from indian_quant_platform.config.nse_calendar import get_market_session_status
    return get_market_session_status()


@router.get("/system/watchdog")
def watchdog_status() -> Dict[str, Any]:
    return _get_qp().get_system_watchdog_status()


@router.post("/system/backup")
def backup_quant_db() -> Dict[str, Any]:
    return _get_qp().trigger_database_backup()


@router.get("/security/status")
def security_vault_status() -> Dict[str, Any]:
    """Reports Fernet encryption status for sensitive env keys without exposing secrets."""
    import os
    from indian_quant_platform.config.crypto_vault import (
        SENSITIVE_ENV_KEYS,
        get_secret_env,
        is_encrypted,
        mask_secret,
    )
    keys_status = {}
    for k in SENSITIVE_ENV_KEYS:
        raw = os.getenv(k, "").strip()
        dec = get_secret_env(k, "") if raw else ""
        keys_status[k] = {
            "configured": bool(raw),
            "encrypted": is_encrypted(raw) if raw else False,
            "masked": mask_secret(dec) if dec else "",
        }
    return {
        "algorithm": "Fernet (AES-128-CBC + HMAC-SHA256) + PBKDF2-SHA256 / DPAPI",
        "keys": keys_status,
    }


@router.post("/security/encrypt-env")
def encrypt_env_secrets() -> Dict[str, Any]:
    from indian_quant_platform.config.crypto_vault import encrypt_env_file
    return encrypt_env_file(Path(".env"))


# ── Brokerage & Human-in-the-Loop Manual Trade Tickets ─────────────────────────

@router.post("/brokerage/estimate")
def estimate_indian_brokerage(req: BrokerageEstimateRequest) -> Dict[str, Any]:
    """Exact Indian equity brokerage, STT, exchange fees, SEBI, stamp duty, GST & slippage."""
    from indian_quant_platform.data.models import OrderSide
    from indian_quant_platform.paper_trading.brokerage import IndianBrokerageCalculator

    side_str = req.side.upper()
    if side_str not in ("BUY", "SELL"):
        raise HTTPException(status_code=400, detail="side must be BUY or SELL")

    calc = IndianBrokerageCalculator(is_intraday=req.is_intraday)
    breakdown = calc.calculate_fees(
        price=req.price,
        quantity=req.quantity,
        side=OrderSide(side_str),
        slippage_pct=req.slippage_pct,
    )
    data = asdict(breakdown)
    data["side"] = side_str
    data["is_intraday"] = req.is_intraday
    data["breakeven_per_share"] = round(breakdown.total_cost / req.quantity, 4)
    return data


@router.post("/trade-ticket")
def generate_manual_trade_ticket(req: TradeTicketPayload) -> Dict[str, Any]:
    """Stages a risk-sized manual trade ticket (NEVER places a live broker order)."""
    qp = _get_qp()
    return qp.generate_manual_trade_ticket(qp.TradeTicketRequest(**req.model_dump()))


# ── Market Pulse, Provider, Watchlist, Scanner & Candles ───────────────────────

@router.get("/market/pulse")
def market_pulse() -> Dict[str, Any]:
    return _get_qp().get_market_pulse()


@router.post("/provider")
def switch_provider(req: ProviderSwitchPayload) -> Dict[str, Any]:
    qp = _get_qp()
    return qp.switch_data_provider(qp.ProviderSwitchRequest(provider=req.provider))


@router.get("/watchlist")
def get_watchlist() -> Dict[str, Any]:
    return _get_qp().get_watchlist()


@router.post("/watchlist/add")
def add_watchlist_symbol(req: WatchlistAddPayload) -> Dict[str, Any]:
    qp = _get_qp()
    return qp.add_to_watchlist(qp.WatchlistAddRequest(symbol=req.symbol))


@router.delete("/watchlist/{symbol}")
def delete_watchlist_symbol(symbol: str) -> Dict[str, Any]:
    return _get_qp().remove_from_watchlist(symbol)


@router.get("/instruments/search")
def search_quant_instruments(q: str = Query(..., min_length=1)) -> Dict[str, Any]:
    return _get_qp().search_instruments(q=q)


@router.get("/quote/{symbol}")
def live_quote_depth(symbol: str) -> Dict[str, Any]:
    return _get_qp().get_live_quote_depth(symbol=symbol)


@router.get("/scanner")
def run_multi_factor_scanner(
    min_score: float = Query(default=0.0),
    timeframe: Optional[str] = Query(default=None),
) -> Dict[str, Any]:
    return _get_qp().run_scanner(min_score=min_score, timeframe=timeframe)


@router.get("/stock/{symbol}/candles")
def get_stock_candles(
    symbol: str,
    lookback_days: int = Query(default=180),
    timeframe: str = Query(default="1d"),
) -> Dict[str, Any]:
    return _get_qp().get_stock_candles(symbol=symbol, lookback_days=lookback_days, timeframe=timeframe)


# ── Strategies, Auto-Synthesizer & Backtesting ─────────────────────────────────

@router.get("/strategies/rank")
def rank_strategies(symbol: str = Query(default="RELIANCE.NS")) -> Dict[str, Any]:
    return _get_qp().rank_strategies_endpoint(symbol=symbol)


@router.post("/strategies/auto-generate")
def auto_generate_strategy(req: AutoStrategyPayload) -> Dict[str, Any]:
    qp = _get_qp()
    return qp.auto_generate_strategy(qp.AutoStrategyRequest(**req.model_dump()))


@router.post("/strategies/custom")
def save_custom_strategy(req: CustomStrategyPayload) -> Dict[str, Any]:
    qp = _get_qp()
    return qp.configure_and_run_custom_strategy(qp.CustomStrategyConfigRequest(**req.model_dump()))


@router.post("/backtest/run")
def run_quant_backtest(req: BacktestPayload) -> Dict[str, Any]:
    qp = _get_qp()
    return qp.run_backtest_endpoint(qp.BacktestRequest(**req.model_dump()))


@router.post("/backtest/sensitivity")
def run_sensitivity(req: BacktestPayload) -> Dict[str, Any]:
    qp = _get_qp()
    return qp.run_backtest_sensitivity(qp.BacktestRequest(**req.model_dump()))


# ── ML, Risk Analytics, Portfolio Allocator & Rebalancer ───────────────────────

@router.get("/ml/train")
def train_ml_evaluator(symbol: str = Query(default="RELIANCE.NS")) -> Dict[str, Any]:
    return _get_qp().train_ml_model(symbol=symbol)


@router.post("/portfolio/allocate")
def allocate_capital(req: AllocatePayload) -> Dict[str, Any]:
    qp = _get_qp()
    return qp.allocate_budget_endpoint(qp.BudgetAllocateRequest(**req.model_dump()))


@router.get("/portfolio/rebalance")
def portfolio_rebalance(
    max_stock_pct: float = Query(default=25.0),
    max_sector_pct: float = Query(default=35.0),
) -> Dict[str, Any]:
    return _get_qp().get_portfolio_rebalance(max_stock_pct=max_stock_pct, max_sector_pct=max_sector_pct)


@router.get("/portfolio")
def quant_portfolio() -> Dict[str, Any]:
    return _get_qp().get_portfolio()


@router.get("/risk/analytics")
def risk_analytics() -> Dict[str, Any]:
    return _get_qp().get_risk_analytics()


@router.get("/risk/dashboard")
def risk_dashboard() -> Dict[str, Any]:
    return _get_qp().get_risk_dashboard()


# ── F&O Option Chain & News Sentiment ──────────────────────────────────────────

@router.get("/fno/option-chain")
def fno_option_chain(
    spot: float = Query(default=24200.0),
    spot_price: Optional[float] = Query(default=None),
    volatility: float = Query(default=0.14),
    days_to_expiry: int = Query(default=7),
    step: int = Query(default=100),
    symbol: str = Query(default="NIFTY"),
) -> Dict[str, Any]:
    effective_spot = float(spot_price) if (spot_price is not None and spot_price > 0) else float(spot)
    result = _get_qp().get_option_chain_greeks(
        spot=effective_spot,
        volatility=volatility,
        days_to_expiry=days_to_expiry,
        step=step,
    )
    if isinstance(result, dict):
        result.setdefault("symbol", symbol)
    return result


@router.get("/fno/summary")
def fno_summary(index: str = Query(default="NIFTY 50")) -> Dict[str, Any]:
    return _get_qp().get_fno_summary(index=index)


@router.get("/news/sentiment")
def news_sentiment(limit: int = Query(default=10)) -> Dict[str, Any]:
    return _get_qp().get_news_sentiment(limit=limit)


# ── Assistant Briefings, Journal, Alerts, Orders & Read-Only Zerodha Sync ──────

@router.get("/assistant/morning-briefing")
def morning_briefing() -> Dict[str, Any]:
    return _get_qp().get_morning_briefing()


@router.get("/assistant/eod-digest")
def eod_digest() -> Dict[str, Any]:
    return _get_qp().get_eod_digest()


@router.get("/journal")
def list_quant_journal(limit: int = Query(default=50)) -> List[Dict[str, Any]]:
    return _get_qp().list_journal_entries(limit=limit)


@router.post("/journal")
def add_quant_journal(req: JournalPayload) -> Dict[str, Any]:
    qp = _get_qp()
    return qp.add_journal_entry(qp.JournalEntryRequest(**req.model_dump()))


@router.get("/journal/export", response_class=PlainTextResponse)
def export_quant_journal_csv():
    return _get_qp().export_journal_csv()


@router.get("/alerts")
def quant_alerts(limit: int = Query(default=50)) -> List[Dict[str, Any]]:
    return _get_qp().get_alerts(limit=limit)


@router.get("/orders")
def quant_orders(limit: int = Query(default=50)) -> List[Dict[str, Any]]:
    return _get_qp().get_orders(limit=limit)


@router.get("/logs")
def quant_audit_logs(limit: int = Query(default=50)) -> List[Dict[str, Any]]:
    return _get_qp().get_audit_logs(limit=limit)


@router.get("/zerodha/sync")
def zerodha_readonly_sync() -> Dict[str, Any]:
    return _get_qp().sync_zerodha_readonly()


@router.get("/stream/status")
def tick_stream_status() -> Dict[str, Any]:
    return _get_qp().get_stream_status()


@router.post("/stream/start")
def tick_stream_start() -> Dict[str, Any]:
    return _get_qp().start_tick_stream()


@router.post("/stream/stop")
def tick_stream_stop() -> Dict[str, Any]:
    return _get_qp().stop_tick_stream()
