"""Extended analytics routes — benchmark comparison, Monte Carlo, margin, earnings."""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from backend.app.routes.auth_routes import get_current_user
from backend.app.services.portfolio_analytics import (
    compute_portfolio_metrics,
    compute_drawdown_curve,
    get_nifty_regime,
)

router = APIRouter()


@router.get("/metrics")
async def portfolio_metrics(user=Depends(get_current_user)):
    from backend.app.db.crud import get_trades

    trades = await get_trades(500)
    trade_dicts = [
        {
            "pnl": t.net_pnl,
            "opened_at": str(t.opened_at),
            "closed_at": str(t.closed_at),
            "symbol": t.symbol,
            "side": t.side,
        }
        for t in trades
        if t.closed_at
    ]
    metrics = compute_portfolio_metrics(trade_dicts)
    return vars(metrics)


@router.get("/drawdown")
async def drawdown_curve(user=Depends(get_current_user)):
    from backend.app.db.crud import get_trades

    trades = await get_trades(500)
    trade_dicts = [
        {
            "pnl": t.net_pnl,
            "opened_at": str(t.opened_at),
            "closed_at": str(t.closed_at),
            "symbol": t.symbol,
        }
        for t in trades
        if t.closed_at
    ]
    return {"curve": compute_drawdown_curve(trade_dicts)}


@router.get("/regime")
async def market_regime():
    return await get_nifty_regime()


@router.get("/feedback/analysis")
async def feedback_analysis(user=Depends(get_current_user)):
    from backend.app.db.crud import get_trades
    from backend.app.agents.feedback import trade_feedback

    trades = await get_trades(50)
    trade_dicts = [
        {
            "symbol": t.symbol,
            "net_pnl": t.net_pnl,
            "side": t.side,
            "opened_at": str(t.opened_at),
            "closed_at": str(t.closed_at),
        }
        for t in trades
    ]
    analysis = await trade_feedback.analyze_performance_pattern(trade_dicts)
    return {"analysis": analysis}


@router.post("/feedback/record/{trade_id}")
async def record_trade_feedback(trade_id: str, user=Depends(get_current_user)):
    from backend.app.db.models import AsyncSessionLocal
    from backend.app.agents.feedback import trade_feedback
    from sqlalchemy import text

    async with AsyncSessionLocal() as db:
        result = await db.execute(text("SELECT * FROM trades WHERE id=:id"), {"id": trade_id})
        row = result.mappings().first()
        if not row:
            return {"error": "Trade not found"}
        await trade_feedback.record_outcome(dict(row))
    return {"recorded": trade_id}


@router.get("/correlation")
async def position_correlation(user=Depends(get_current_user)):
    from backend.app.services.zerodha_service import zerodha_service
    from datetime import date, timedelta
    import pandas as pd
    import numpy as np

    positions = zerodha_service.get_positions()
    active = [p["tradingsymbol"] for p in positions.get("net", []) if p.get("quantity", 0) != 0]
    if len(active) < 2:
        return {"correlation": {}, "message": "Need 2+ positions for correlation"}

    to = date.today().strftime("%Y-%m-%d")
    from_ = (date.today() - timedelta(days=60)).strftime("%Y-%m-%d")
    price_data = {}
    for sym in active[:10]:
        token = zerodha_service.get_instrument_token(sym, "NSE")
        if not token:
            continue
        raw = zerodha_service.get_historical_data(token, from_, to, "day")
        if raw:
            df = pd.DataFrame(raw)
            price_data[sym] = df["close"].astype(float).values if "close" in df.columns else []

    if len(price_data) < 2:
        return {"correlation": {}, "message": "Insufficient data"}

    min_len = min(len(v) for v in price_data.values())
    aligned = {k: v[-min_len:] for k, v in price_data.items()}
    df = pd.DataFrame(aligned).pct_change().dropna()
    corr = df.corr().round(3).to_dict()

    syms = list(aligned.keys())
    high_corr_pairs = []
    for i in range(len(syms)):
        for j in range(i + 1, len(syms)):
            c = df.corr().iloc[i, j]
            if abs(c) > 0.8:
                high_corr_pairs.append({"pair": f"{syms[i]}-{syms[j]}", "correlation": round(float(c), 3)})

    return {
        "correlation_matrix": corr,
        "high_correlation_warnings": high_corr_pairs,
        "note": "Correlations > 0.8 indicate concentrated risk",
    }


# ── Monte Carlo ────────────────────────────────────────────────────────────────


@router.post("/monte-carlo")
async def monte_carlo(
    simulations: int = 1000,
    periods: int = 252,
    initial_capital: float = 100000,
    user=Depends(get_current_user),
):
    """Run Monte Carlo simulation on actual trade history."""
    from backend.app.db.crud import get_trades
    from backend.app.services.monte_carlo import run_monte_carlo

    trades = await get_trades(500)
    pnls = [t.net_pnl for t in trades if t.closed_at and t.net_pnl is not None]
    if len(pnls) < 3:
        return {"error": "Need at least 3 completed trades"}
    return run_monte_carlo(pnls, initial_capital, simulations, periods)


@router.post("/monte-carlo/custom")
async def monte_carlo_custom(
    trade_pnls: List[float],
    initial_capital: float = 100000,
    simulations: int = 1000,
    periods: int = 252,
    user=Depends(get_current_user),
):
    """Run Monte Carlo on custom P&L list (e.g., from backtest)."""
    from backend.app.services.monte_carlo import run_monte_carlo

    return run_monte_carlo(trade_pnls, initial_capital, simulations, periods)


# ── Benchmark Comparison ──────────────────────────────────────────────────────


@router.get("/benchmark")
async def nifty_benchmark(user=Depends(get_current_user)):
    """Compare portfolio vs Nifty 50 benchmark returns."""
    from backend.app.db.crud import get_portfolio_history
    from datetime import date, timedelta
    import yfinance as yf
    import pandas as pd
    import numpy as np

    history = await get_portfolio_history(90)
    if len(history) < 5:
        return {"message": "Insufficient portfolio history. Trade for a few days first."}

    history_sorted = sorted(history, key=lambda h: h.date)
    dates = [h.date for h in history_sorted]
    values = [h.total_value for h in history_sorted]

    # Portfolio daily returns
    port_returns = pd.Series(values).pct_change().dropna().tolist()

    # Nifty returns for same period
    start = dates[0]
    end = dates[-1]
    try:
        nifty = yf.download("^NSEI", start=start, end=end, interval="1d", progress=False)
        nifty_close = nifty["Close"].dropna()
        nifty_returns = nifty_close.pct_change().dropna().tolist()

        # Align lengths
        n = min(len(port_returns), len(nifty_returns))
        port_returns = port_returns[-n:]
        nifty_returns = nifty_returns[-n:]
    except Exception:
        nifty_returns = [0] * len(port_returns)

    from backend.app.services.portfolio_analytics import compare_vs_nifty

    comparison = await compare_vs_nifty(port_returns, nifty_returns)

    # Build chart data
    port_cum = [1.0]
    nifty_cum = [1.0]
    for pr, nr in zip(port_returns, nifty_returns):
        port_cum.append(port_cum[-1] * (1 + pr))
        nifty_cum.append(nifty_cum[-1] * (1 + nr))

    chart_data = [
        {"day": i, "portfolio": round(port_cum[i], 4), "nifty": round(nifty_cum[i], 4)} for i in range(len(port_cum))
    ]

    return {**comparison, "chart_data": chart_data, "dates": [dates[0], dates[-1]]}


# ── FII/DII Data ──────────────────────────────────────────────────────────────


@router.get("/fii-dii")
async def fii_dii_data():
    """Fetch latest FII and DII activity (NSE website / smart API)."""
    try:
        import aiohttp

        url = "https://www.nseindia.com/api/fiidiiTradeReact"
        headers = {
            "User-Agent": "Mozilla/5.0",
            "Accept": "*/*",
            "Referer": "https://www.nseindia.com/",
        }
        async with aiohttp.ClientSession() as session:
            async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=8)) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    # Returns list of recent sessions
                    return {"source": "NSE", "data": data[:10]}
    except Exception as e:
        pass

    # Fallback — static dummy for demo
    return {
        "source": "estimated",
        "message": "NSE API requires browser session. Use NSE website for exact FII/DII data.",
        "data": [
            {
                "date": "Latest",
                "fii_net": "Check NSE India",
                "dii_net": "Check NSE India",
            }
        ],
    }


# ── Earnings Calendar ─────────────────────────────────────────────────────────


@router.get("/earnings")
async def earnings_calendar(days_ahead: int = 7, user=Depends(get_current_user)):
    """Upcoming earnings/result dates for watchlist stocks."""
    from backend.app.services.earnings_calendar import earnings_calendar

    results = await earnings_calendar.get_upcoming_earnings(days_ahead=days_ahead)
    return {"earnings": results, "days_ahead": days_ahead}


@router.get("/earnings/check/{symbol}")
async def check_earnings_safety(symbol: str, user=Depends(get_current_user)):
    """Check if a symbol has earnings in the next 3 days."""
    from backend.app.services.earnings_calendar import earnings_calendar

    return await earnings_calendar.is_earnings_safe(symbol)


# ── Margin Calculator ─────────────────────────────────────────────────────────


class MarginRequest(BaseModel):
    symbol: str
    exchange: str = "NSE"
    quantity: int
    price: float
    product: str = "MIS"
    instrument_type: str = "EQ"  # EQ / FUT / CE / PE


@router.post("/margin")
async def calculate_margin(req: MarginRequest, user=Depends(get_current_user)):
    """Calculate required margin for an order."""
    from backend.app.services.margin_calculator import margin_calculator

    if req.instrument_type == "EQ":
        return margin_calculator.calculate_equity_margin(req.symbol, req.quantity, req.price, req.product, req.exchange)
    else:
        return margin_calculator.calculate_fo_margin(
            req.symbol,
            req.exchange,
            req.instrument_type,
            quantity=req.quantity,
            price=req.price,
        )


# ── Log Viewer ────────────────────────────────────────────────────────────────


@router.get("/logs")
async def get_agent_logs(limit: int = 100, user=Depends(get_current_user)):
    """Fetch recent agent decision logs for the log viewer."""
    from backend.app.db.crud import get_agent_logs

    logs = await get_agent_logs(limit)
    return {
        "logs": [
            {
                "id": log_entry.id,
                "query": log_entry.query[:200],
                "response": log_entry.response[:500],
                "tools_used": log_entry.tools_used,
                "duration_ms": log_entry.duration_ms,
                "created_at": str(log_entry.created_at),
            }
            for log_entry in logs
        ]
    }


@router.get("/system-logs")
async def get_system_logs(lines: int = 200, user=Depends(get_current_user)):
    """Read recent lines from the system log file."""
    import os

    log_file = "logs/app.log"
    if not os.path.exists(log_file):
        return {"logs": [], "message": "Log file not found"}
    try:
        with open(log_file, "r", encoding="utf-8", errors="replace") as f:
            all_lines = f.readlines()
        return {"logs": all_lines[-lines:], "total_lines": len(all_lines)}
    except Exception as e:
        return {"error": str(e)}


# ── Backup & Restore ──────────────────────────────────────────────────────────


@router.post("/backup")
async def backup_database(user=Depends(get_current_user)):
    """Create a timestamped SQLite backup in ./data/backups/."""
    import shutil
    import os
    from datetime import datetime
    from backend.app.core.config import settings

    src = settings.DATABASE_URL.replace("sqlite+aiosqlite:///", "")
    if not os.path.exists(src):
        return {"error": "Database file not found"}

    os.makedirs("./data/backups", exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    dst = f"./data/backups/algotrading_{ts}.db"
    shutil.copy2(src, dst)
    size_mb = os.path.getsize(dst) / 1024 / 1024
    return {"backup": dst, "size_mb": round(size_mb, 3), "timestamp": ts}


@router.get("/backups")
async def list_backups(user=Depends(get_current_user)):
    """List available backup files."""
    import os
    import glob

    files = sorted(glob.glob("./data/backups/*.db"), reverse=True)
    result = []
    for f in files:
        stat = os.stat(f)
        result.append(
            {
                "filename": os.path.basename(f),
                "path": f,
                "size_mb": round(stat.st_size / 1024 / 1024, 3),
                "created": stat.st_mtime,
            }
        )
    return {"backups": result}
