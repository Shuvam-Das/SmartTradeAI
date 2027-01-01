"""Streamlit Native Dashboard for Indian Stock Market Quant Platform.

Alternative desktop presentation layer running via:
    streamlit run indian_quant_platform/streamlit_app.py
"""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure root import path
root_dir = Path(__file__).resolve().parent.parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

import streamlit as st
import pandas as pd
from datetime import datetime

from indian_quant_platform.config.logging_config import setup_logging
from indian_quant_platform.config.settings import settings

setup_logging()
from indian_quant_platform.config.nse_calendar import get_market_session_status
from indian_quant_platform.data.market_engine import MarketDataEngine
from indian_quant_platform.scanner.stock_scanner import StockScanner
from indian_quant_platform.strategies.strategy_lab import StrategyLab
from indian_quant_platform.paper_trading.execution_engine import PaperExecutionEngine
from indian_quant_platform.backtesting.engine import BacktestEngine
from indian_quant_platform.backtesting.walk_forward import WalkForwardValidator

st.set_page_config(
    page_title="Indian Stock Market Quant Lab | Paper Trading",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.title("📈 NSE Quantitative Research & Paper-Trading Platform")
st.caption("Local Indian Stock Market Simulation, Multi-Strategy Walk-Forward Lab & Risk Engine (Paper Trading Only)")

# Safety Banner
st.warning("⚠️ **SAFETY & REGULATORY NOTICE:** Paper trading simulation only. No live broker execution or real-money transactions are performed.")

# Top status row
session = get_market_session_status()
col1, col2, col3, col4 = st.columns(4)
with col1:
    st.metric("Market Status", "OPEN" if session["is_open"] else "CLOSED", session["session"])
with col2:
    st.metric("Data Provider", settings.data_provider.upper(), "Read-Only Feed")
with col3:
    st.metric("Risk Per Trade", f"{settings.risk.max_risk_per_trade_pct}%", "ATR Budgeted")
with col4:
    st.metric("Daily DD Limit", f"{settings.risk.daily_drawdown_limit_pct}%", "Circuit Breaker")

# Engine initialization
@st.cache_resource
def get_platform_components():
    me = MarketDataEngine()
    sc = StockScanner(market_engine=me)
    lab = StrategyLab()
    ee = PaperExecutionEngine()
    return me, sc, lab, ee

market_engine, scanner, strategy_lab, execution_engine = get_platform_components()

# Sidebar Navigation
nav = st.sidebar.radio("Navigate Platform", [
    "Virtual Portfolio",
    "Stock Scanner & Signals",
    "Backtesting Lab",
    "Strategy Ranking Matrix",
    "Risk Dashboard",
])

if nav == "Virtual Portfolio":
    st.subheader("💼 Simulated Virtual Portfolio (Paper Trading)")
    summary = execution_engine.portfolio.get_summary()

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total Equity", f"₹{summary['total_equity']:,.2f}")
    m2.metric("Cash Balance", f"₹{summary['cash_balance']:,.2f}")
    m3.metric("Unrealized P&L", f"₹{summary['unrealized_pnl']:,.2f}")
    m4.metric("Realized Net P&L", f"₹{summary['realized_pnl']:,.2f}")

    st.markdown("### Open Simulated Positions")
    positions = list(execution_engine.portfolio.positions.values())
    if positions:
        pos_data = [
            {
                "Symbol": p.symbol,
                "Side": p.side.value,
                "Quantity": p.quantity,
                "Avg Price": f"₹{p.average_price:,.2f}",
                "Current Price": f"₹{p.current_price:,.2f}",
                "Stop Loss": f"₹{p.stop_loss:,.2f}",
                "Target": f"₹{p.target_price:,.2f}",
                "Unrealized P&L": f"₹{p.unrealized_pnl:,.2f}",
            }
            for p in positions
        ]
        st.dataframe(pd.DataFrame(pos_data), use_container_width=True)
    else:
        st.info("No active open positions currently.")

elif nav == "Stock Scanner & Signals":
    st.subheader("🔍 Multi-Factor Stock Scanner (NSE Universe)")
    if st.button("⚡ Run Real-Time Scan"):
        with st.spinner("Analyzing price, volume, momentum, and volatility across universe..."):
            results = scanner.scan_universe(settings.watchlist)
            if results:
                scan_df = pd.DataFrame([
                    {
                        "Symbol": r.symbol,
                        "Price": f"₹{r.current_price:,.2f}",
                        "Change %": f"{r.change_pct:.2f}%",
                        "RVOL": f"{r.rvol:.2f}",
                        "Regime": r.regime.value,
                        "Composite Score": f"{r.composite_score:.1f}/100",
                        "Signal": r.candidate_signal.value,
                        "Entry": f"₹{r.suggested_entry:,.2f}",
                        "Stop Loss": f"₹{r.suggested_stop_loss:,.2f}",
                        "Target": f"₹{r.suggested_target:,.2f}",
                        "Explanation": r.explanation,
                    }
                    for r in results
                ])
                st.dataframe(scan_df, use_container_width=True)

elif nav == "Backtesting Lab":
    st.subheader("⏪ Chronological Event-Driven Backtest")
    b_strat = st.selectbox("Select Strategy", strategy_lab.list_strategy_names())
    b_sym = st.selectbox("Select Symbol", settings.watchlist)
    b_days = st.slider("Lookback Window (Days)", 90, 730, 365)

    if st.button("🚀 Run Backtest"):
        strat = strategy_lab.get_strategy(b_strat)
        df = market_engine.get_historical_dataframe(b_sym, lookback_days=b_days)
        bt = BacktestEngine()
        res = bt.run_backtest(strat, df, b_sym)
        m = res.metrics

        st.success(f"Backtest completed: Total Return {m.total_return_pct:.2f}% | Sharpe: {m.sharpe_ratio:.2f}")
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Final Equity", f"₹{m.final_equity:,.2f}")
        c2.metric("Sharpe Ratio", f"{m.sharpe_ratio:.2f}")
        c3.metric("Max Drawdown", f"{m.max_drawdown_pct:.2f}%")
        c4.metric("Win Rate", f"{m.win_rate_pct:.1f}% ({m.total_trades} trades)")

        st.line_chart(res.equity_curve)

elif nav == "Strategy Ranking Matrix":
    st.subheader("🔬 Walk-Forward Out-Of-Sample Strategy Ranking")
    r_sym = st.selectbox("Ranking Stock", settings.watchlist)
    if st.button("🔄 Compute Walk-Forward Scorecards"):
        df = market_engine.get_historical_dataframe(r_sym, lookback_days=500)
        wfv = WalkForwardValidator()
        cards = wfv.rank_strategies(strategy_lab.get_all_strategies(), df, r_sym)
        c_df = pd.DataFrame([
            {
                "Strategy": c.strategy_name,
                "Composite Score": c.final_composite_rank_score,
                "Verdict": c.verdict,
                "IS Sharpe": c.in_sample_sharpe,
                "OOS Sharpe": c.out_of_sample_sharpe,
                "OOS Return %": f"{c.out_of_sample_return_pct:.2f}%",
                "OOS Drawdown %": f"{c.out_of_sample_drawdown_pct:.2f}%",
                "OOS Win Rate %": f"{c.out_of_sample_win_rate_pct:.1f}%",
                "Trades": c.out_of_sample_trades,
            }
            for c in cards
        ])
        st.dataframe(c_df, use_container_width=True)

elif nav == "Risk Dashboard":
    st.subheader("🛡 Pre-Trade Risk Limits & Circuit Breaker")
    risk_data = execution_engine.risk_manager.get_risk_dashboard_data()
    r1, r2, r3 = st.columns(3)
    r1.metric("Daily Drawdown", f"{risk_data['daily_drawdown_pct']:.2f}%", f"Limit: {risk_data['daily_drawdown_limit_pct']}%")
    r2.metric("Circuit Breaker", "HALTED" if risk_data['is_circuit_breaker_active'] else "NORMAL")
    r3.metric("Open Positions", f"{risk_data['open_positions']} / {risk_data['max_open_positions']}")
