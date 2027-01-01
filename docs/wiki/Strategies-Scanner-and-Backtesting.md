# Strategies, Scanner & Backtesting

## Technical Indicators (`indicators/technical.py`)
- **Moving Averages**: EMA 9, 20, 50, 200 & VWAP
- **Momentum**: RSI (14), MACD (12, 26, 9 + Histogram), ROC (10)
- **Volatility & Bands**: ATR (14), Bollinger Bands (20, 2.0 + `%B`), Historical Volatility (20)
- **Trend & Volume**: ADX (14, `+DI`/`-DI`), RVOL (20), **Supertrend (10, 3.0)**, **OBV + OBV EMA (20)**
- **Price Levels**: **Classic Floor Pivots (`P`, `S1`, `R1`)**, **52-Week High/Low Proximity %**

## Stock Scanner (`scanner/stock_scanner.py`)
- Scores each stock 0–100 across **Trend**, **Momentum**, **Volume**, and **Volatility**.
- Enforces **Higher-Timeframe (HTF) Confluence** on intraday timeframes (`5m`/`15m`/`1h` vs daily `1d` EMA50).
- Computes **Accumulation %**, **Horizon** (`LONG_TERM` / `SHORT_TERM`), **Stop-Loss**, **Target**, and **Risk:Reward**.

## Strategy Lab & Auto-Strategy Synthesizer
- **9 Built-in Strategies**: EMA Crossover, Momentum Convergence, Donchian Breakout, Mean Reversion, RSI Research, Volume-Confirmed Thrust, Volatility Squeeze, Regime-Based Selector, and Custom Rule Builder.
- **✨ Auto-Generate Strategy (`POST /api/strategies/auto-generate`)**:
  Evaluates Market Regime, ATR%, ADX, RSI, RVOL, 52W High %, Supertrend, OBV, Pivot S1/R1, and RSS News Sentiment, backtests candidate rule profiles, persists the highest risk-adjusted rules into `custom_builder`, and explains each parameter choice.
- **Validation**: Walk-Forward Out-of-Sample ranking (`<15` trade penalty), Monte Carlo stress test, and 2D SL/TP Sharpe sensitivity heatmap.
