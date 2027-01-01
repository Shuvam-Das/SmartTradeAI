# QuantPulse India — Quantitative Research & Human-in-the-Loop Trading Assistant

> **SAFETY & REGULATORY DISCLAIMER:**
> This software is strictly for **research, educational, and human-in-the-loop trading assistance**. It contains **zero automated live broker execution (`place_order`, `modify_order`, `cancel_order`, `place_gtt`)**. All broker integrations (`KiteReadOnlyDataAdapter` and `KiteTickStreamManager`) are **strictly read-only**. No guaranteed returns or maximum profits are promised. Past simulated performance in backtests or paper-trading runs is no guarantee of future results. Indian brokerage, STT, GST, SEBI turnover, and Stamp Duty are modeled mathematically for realistic simulation.

---

## Key Capabilities

- **Strictly Read-Only Zerodha Kite Connect v3 Sync**:
  - Live Demat holdings, net open positions, available equity margin/cash, today's **Order Book (`GET /orders`)**, and **Executed Trade Fills (`GET /trades`)** with silent 15-second auto-sync.
  - Real-time **Kite WebSocket Binary Tick Streaming** (`KiteTickStreamManager`) for live LTP updates.
  - Per-position **Current State** (`DEMAT HOLDING`, `OPEN (LONG)`, `OPEN (SHORT)`, `FLAT (CLOSED)`), **Action Signal** (`BUY / ADD`, `SELL / BOOK PROFIT`, `SELL / STOP-LOSS`, `HOLD`), **Best Price / Target & Stop-Loss**, and 1-click **Manual Trade Ticket** (`POST /api/trade-ticket`) to prepare risk-sized orders before you place them manually in Kite.
- **Multi-Exchange & Multi-Region Support**:
  - Supports Indian exchanges (`NSE`, `BSE`, `NFO`, `BFO`, `MCX`, `CDS`) and optional `MARKET_REGION=INDIA | US | GLOBAL`.
  - **`STRICT_LIVE_DATA=true`** default blocks silent fallback to synthetic mock data in live mode.
- **Multi-Factor Stock Scanner & Technical Engine**:
  - Scores equities 0–100 across **Trend, Momentum, Volume, and Volatility**, with **Market Regime Detection**, **Higher-Timeframe (HTF) Confluence**, **Accumulation %**, and **Horizon** (`LONG_TERM` / `SHORT_TERM`).
  - Full indicator suite: **EMA (9, 20, 50, 200)**, **RSI (14)**, **MACD**, **ATR (14)**, **Bollinger Bands + %B**, **ADX (+DI/-DI)**, **VWAP**, **RVOL**, **Supertrend (10, 3)**, **OBV + OBV EMA**, **Classic Floor Pivots (`P`, `S1`, `R1`)**, and **52-Week High/Low Proximity %**.
  - Intraday & daily charting (`5m`, `15m`, `1h`, `1d`) with `HH:MM` intraday timestamps, `BUY`/`SELL` markers, and interactive Plotly legends/tooltips across all 12 dashboard charts.
- **Strategy Lab, Auto-Strategy Synthesizer & Walk-Forward Validation**:
  - 9 built-in strategies + **Custom Strategy Builder** + **✨ Auto-Strategy Synthesizer** (`POST /api/strategies/auto-generate`) that inspects regime, volatility, pivots, 52W levels, Supertrend, OBV, RSS news sentiment, and historical backtest Sharpe to auto-generate and save an optimal rule set.
  - **Chronological Backtester**, **Monte Carlo Stress Test**, **2D Parameter Sensitivity Heatmap**, **Walk-Forward Out-of-Sample Ranking** (penalizing curve-fitting), and **ML Probability Calibration** (ROC-AUC & Brier Score).
- **Risk Management, Capital Allocation & F&O Analytics**:
  - **Smart Budget Capital Allocator** (whole-share allocation for ₹2,000, ₹3,000, or custom/synced Zerodha cash).
  - **Portfolio Rebalancer** (flags overweight stocks and sectors), **95% 1-Day VaR & Correlation Matrix**, **5%+ Drawdown Risk Step-Down**, **Max 2 Positions/Sector**, and **Delivery Short Guard**.
  - **Black-Scholes Option Chain Greeks** (Delta, Gamma, Theta, Vega, PCR, Max Pain).
  - **Personal Trade Journal** with SQLite persistence and CSV export.
- **Industry-Standard Security & Encryption (`config/crypto_vault.py`)**:
  - All sensitive credentials (`KITE_API_KEY`, `KITE_API_SECRET`, `KITE_ACCESS_TOKEN`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `API_AUTH_TOKEN`) are encrypted at rest with **Fernet (AES-128-CBC + HMAC-SHA256)**.
  - Local key in `storage/.vault.key` is protected by **Windows DPAPI (`CryptProtectData`)** on Windows 10/11 (or `0o600` on POSIX), with optional **PBKDF2-HMAC-SHA256 (480,000 iterations)** via `VAULT_MASTER_KEY`.
  - Automatic **Log Redaction** (`SecretRedactingFilter`) scrubs tokens and `Bearer` headers from `storage/platform.log`.
  - Localhost-restricted CORS (`127.0.0.1` / `localhost`) and optional `API_AUTH_TOKEN` middleware.

---

## Quick Start (Windows 10 / 11)

1. **Install Dependencies** (double-click `install_windows.bat` or run in PowerShell):
   ```powershell
   .\install_windows.bat
   ```
   *(If Windows Device Guard / Smart App Control blocks `pip.exe`, run `.venv\Scripts\python.exe -m pip install -r requirements.txt`.)*

2. **Configure `.env`**:
   Copy `.env.example` to `.env` and fill in your `KITE_API_KEY`, `KITE_API_SECRET` (optional for OAuth), and any Telegram/auth settings.
   - To encrypt existing plaintext secrets in `.env` immediately:
     ```powershell
     .venv\Scripts\python.exe -c "from indian_quant_platform.config.crypto_vault import encrypt_env_file; print(encrypt_env_file())"
     ```
   - Or use `POST /api/security/encrypt-env` after starting the server.

3. **Launch the Platform** (single command):
   ```powershell
   .venv\Scripts\python.exe run.py
   ```
   Open **http://127.0.0.1:8501** in your browser.

---

## Running Tests

```bash
python3 -m unittest discover -s indian_quant_platform/tests -p "test_*.py" -v
```
Current suite: **58 unit & API tests** covering indicators, strategies, auto-strategy synthesis, backtesting, walk-forward validation, risk & brokerage math, read-only Kite adapters, intraday charts, Fernet/DPAPI/PBKDF2 encryption, and log redaction.

---

## Documentation & GitHub Wiki

Full documentation pages ready for **GitHub Wiki** are included in [`wiki/`](./wiki/Home.md):
- [Home](./wiki/Home.md)
- [Architecture & Data Pipeline](./wiki/Architecture-and-Data-Pipeline.md)
- [Zerodha Kite Read-Only Setup](./wiki/Zerodha-Kite-ReadOnly-Setup.md)
- [Strategies, Scanner & Backtesting](./wiki/Strategies-Scanner-and-Backtesting.md)
- [Security, Encryption & Risk Controls](./wiki/Security-Encryption-and-Risk-Controls.md)
- [REST API Reference](./wiki/API-Reference.md)
