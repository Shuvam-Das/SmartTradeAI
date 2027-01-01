"""Backtest routes — run enhanced backtests and optimizer."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from typing import Optional, Dict, Any
from backend.app.routes.auth_routes import get_current_user
from backend.app.db.crud import save_backtest_result, get_backtest_results

router = APIRouter()


class BacktestRequest(BaseModel):
    symbol: str
    exchange: str = "NSE"
    from_date: str
    to_date: str
    strategy_type: str = "RSI"
    params: Dict[str, Any] = {}
    initial_capital: float = 100000.0
    use_optimizer: bool = False


@router.post("/run-agentic")
async def run_agentic_backtest(req: BacktestRequest, user=Depends(get_current_user)):
    """Run AI Agent simulation over historical data (Max 30 days)."""
    from backend.app.services.agentic_backtester import agentic_backtester

    try:
        result = await agentic_backtester.run_simulation(
            symbol=req.symbol,
            from_date=req.from_date,
            to_date=req.to_date,
            initial_capital=req.initial_capital,
        )
        return result
    except Exception as e:
        return {"error": str(e)}


@router.post("/run")
async def run_backtest(req: BacktestRequest, user=Depends(get_current_user)):
    """Run backtest for a symbol and strategy."""
    import pandas as pd
    import numpy as np
    from backend.app.services.zerodha_service import zerodha_service

    try:
        token = zerodha_service.get_instrument_token(req.symbol, req.exchange)
        if token:
            raw = zerodha_service.get_historical_data(token, req.from_date, req.to_date, "day")
            df = pd.DataFrame(raw)
        else:
            import yfinance as yf

            df = yf.download(f"{req.symbol}.NS", start=req.from_date, end=req.to_date)
            df.columns = [c.lower() for c in df.columns]

        if df.empty:
            return {"error": "No data available for backtesting"}

        df = df.rename(
            columns={
                "Close": "close",
                "Open": "open",
                "High": "high",
                "Low": "low",
                "Volume": "volume",
            }
        )

        # Simple RSI backtest
        import pandas_ta_classic as ta

        close = df["close"] if "close" in df.columns else df.iloc[:, 3]
        rsi = ta.rsi(close, length=14)

        rsi_buy = req.params.get("rsi_buy", 35)
        rsi_sell = req.params.get("rsi_sell", 70)
        cash = req.initial_capital
        holdings = 0
        entry_price = 0.0
        trades = []

        for i in range(14, len(df)):
            price = float(close.iloc[i])
            r = float(rsi.iloc[i]) if rsi is not None and not pd.isna(rsi.iloc[i]) else 50

            if holdings == 0 and r < rsi_buy:
                qty = int(cash / price)
                if qty > 0:
                    holdings = qty
                    entry_price = price
                    cash -= qty * price

            elif holdings > 0 and r > rsi_sell:
                pnl = (price - entry_price) * holdings
                cash += holdings * price
                trades.append({"entry": entry_price, "exit": price, "qty": holdings, "pnl": pnl})
                holdings = 0

        final_val = cash + (holdings * float(close.iloc[-1]))
        total_return = (final_val - req.initial_capital) / req.initial_capital * 100
        win_trades = [t for t in trades if t["pnl"] > 0]
        win_rate = len(win_trades) / len(trades) if trades else 0

        result = {
            "symbol": req.symbol,
            "strategy": req.strategy_type,
            "from_date": req.from_date,
            "to_date": req.to_date,
            "initial_capital": req.initial_capital,
            "final_capital": round(final_val, 2),
            "total_return_pct": round(total_return, 2),
            "total_trades": len(trades),
            "win_rate": round(win_rate * 100, 1),
            "total_pnl": round(final_val - req.initial_capital, 2),
            "params": req.params,
        }
        await save_backtest_result(
            {
                "strategy_name": req.strategy_type,
                "symbol": req.symbol,
                "from_date": req.from_date,
                "to_date": req.to_date,
                "initial_capital": req.initial_capital,
                "final_capital": final_val,
                "total_return_pct": total_return,
                "win_rate": win_rate,
                "total_trades": len(trades),
                "params": req.params,
                "trade_log": trades,
            }
        )
        return result
    except Exception as e:
        return {"error": str(e)}


@router.get("/results")
async def backtest_results(user=Depends(get_current_user)):
    results = await get_backtest_results()
    return [
        {
            "id": r.id,
            "symbol": r.symbol,
            "strategy": r.strategy_name,
            "return_pct": r.total_return_pct,
            "win_rate": r.win_rate,
            "trades": r.total_trades,
            "created_at": r.created_at,
        }
        for r in results
    ]


@router.post("/monte-carlo/{result_id}")
async def backtest_monte_carlo(
    result_id: str,
    simulations: int = 1000,
    periods: int = 252,
    user=Depends(get_current_user),
):
    """Run Monte Carlo on a saved backtest result's trade log."""
    from backend.app.db.models import AsyncSessionLocal
    from backend.app.services.monte_carlo import run_monte_carlo
    from sqlalchemy import text

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            text("SELECT initial_capital, trade_log FROM backtest_results WHERE id=:id"),
            {"id": result_id},
        )
        row = result.mappings().first()

    if not row:
        return {"error": "Backtest result not found"}

    trades = row["trade_log"] or []
    if isinstance(trades, str):
        import json

        trades = json.loads(trades)

    pnls = [float(t.get("pnl", 0)) for t in trades if t.get("pnl") is not None]
    if len(pnls) < 3:
        return {"error": "Need ≥ 3 trades for simulation"}

    return run_monte_carlo(pnls, float(row["initial_capital"]), simulations, periods)


@router.post("/walk-forward")
async def walk_forward_backtest(req: BacktestRequest, user=Depends(get_current_user)):
    """Run walk-forward optimization: train/test on rolling windows."""
    import pandas as pd
    import pandas_ta_classic as ta
    from backend.app.services.zerodha_service import zerodha_service
    from backend.app.services.monte_carlo import walk_forward_optimize

    try:
        token = zerodha_service.get_instrument_token(req.symbol, req.exchange)
        if token:
            raw = zerodha_service.get_historical_data(token, req.from_date, req.to_date, "day")
            df = pd.DataFrame(raw)
        else:
            import yfinance as yf

            df = yf.download(f"{req.symbol}.NS", start=req.from_date, end=req.to_date, progress=False)
            df.columns = [c.lower() for c in df.columns]

        if df is None or df.empty:
            return {"error": "No data"}

        close = df["close"] if "close" in df.columns else df.iloc[:, 3]

        def rsi_strategy(sub_df, params):
            """RSI strategy — returns list of trade P&Ls."""
            c = sub_df["close"] if "close" in sub_df.columns else sub_df.iloc[:, 3]
            rsi = ta.rsi(c.astype(float), length=params.get("rsi_period", 14))
            buy_l = params.get("rsi_buy", 35)
            sell_l = params.get("rsi_sell", 70)
            pnls_list = []
            hold = 0
            ep = 0.0
            for i in range(1, len(c)):
                price = float(c.iloc[i])
                r = float(rsi.iloc[i]) if rsi is not None and not pd.isna(rsi.iloc[i]) else 50
                if hold == 0 and r < buy_l:
                    hold = int(100_000 / price)
                    ep = price
                elif hold > 0 and r > sell_l:
                    pnls_list.append((price - ep) * hold)
                    hold = 0
            return pnls_list

        param_grid = {
            "rsi_period": [10, 14, 21],
            "rsi_buy": [25, 35, 40],
            "rsi_sell": [65, 70, 75],
        }
        results = walk_forward_optimize(rsi_strategy, df, param_grid, n_splits=5)
        return {"symbol": req.symbol, "strategy": "RSI_Walk_Forward", "splits": results}
    except Exception as e:
        return {"error": str(e)}
