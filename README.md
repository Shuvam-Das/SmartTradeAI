# SmartTrade AI v3.0 — Unified Quantitative, RAG Agentic & Safe Zerodha Trading Platform

SmartTrade AI v3.0 merges four repositories (`SmartTradeAI`, `AlgoTradingWithZerodha`, `AlgoTradingWithZerodha.io`, and `quantpulse`) into a single, cohesive, **local-first** algorithmic trading and quantitative research platform built for Indian markets (`NSE`, `BSE`, `NFO`, `BFO`, `MCX`, `CDS`) with optional global research support.

> **SAFETY & REGULATORY DISCLAIMER:**
> This software defaults to **Paper Trading + Human-in-the-Loop Manual Trade Tickets** (`PAPER_TRADING=true`, `LIVE_EXECUTION_ENABLED=false`, `REQUIRE_USER_APPROVAL=true`). It is intended for research, simulation, and assisted trading — not automated investment advice. Always verify strategies in paper mode before unlocking live execution.

---

## Architecture Overview

```text
SmartTradeAI/
├── backend/                     # Unified FastAPI Server (port 55555)
│   ├── server.py                # Mounts all 16 AlgoAgent routers + /api/quant/* + WebSocket + APScheduler
│   └── app/
│       ├── agents/              # RAG Agent (Gemini / Groq / Ollama + ChromaDB + Reflection + Feedback)
│       ├── core/                # Config (hybrid locks + Fernet decryption), Logger (secret redaction), Metrics
│       ├── db/                  # SQLAlchemy models & CRUD (SQLite local default)
│       ├── routes/              # Auth, Kite, Trade (double-locked), Portfolio, AI, Market, Strategies,
│       │                        # Backtest, Control, Screener, Alerts, Options, Analytics, Webhook,
│       │                        # Journal, Approvals, and quant_routes.py (/api/quant/*)
│       ├── services/            # Zerodha service, Options analytics, Monte Carlo, Margin, Screener, News
│       └── trading/             # Orchestrator, Risk Manager, Dry-Run Audit
├── indian_quant_platform/       # QuantPulse Quantitative Engine (strictly read-only Kite v3 adapter)
│   ├── config/                  # Fernet/DPAPI/PBKDF2 Crypto Vault, NSE Calendar, TLS Cert, Log Redaction
│   ├── data/                    # Market engine, RSS news, adapters (Kite read-only, WS ticks, Yahoo, CSV, Mock)
│   ├── indicators/              # EMA, RSI, MACD, ATR, Bollinger, ADX, VWAP, RVOL, Supertrend, OBV, Pivots, Greeks
│   ├── strategies/              # 9 built-in strategies + Custom Builder + Auto-Strategy Synthesizer
│   ├── backtesting/             # Chronological backtester, metrics, Walk-Forward OOS validator
│   ├── ml/                      # Feature pipeline, models, ROC-AUC & Brier Score evaluator
│   ├── paper_trading/           # Smart Budget Allocator, Rebalancer, 95% VaR, exact Indian brokerage/STT/GST math
│   ├── scanner/                 # Multi-factor stock scanner & market regime detector
│   ├── scheduler/               # Morning briefing, EOD digest, system watchdog
│   └── tests/                   # 58 QuantPulse unit & API tests
├── frontend/                    # Unified React + Vite + Tailwind + TradingView + Recharts UI (17 pages)
│   └── src/
│       ├── pages/               # Dashboard, Trading, TradeTicket, Portfolio, CapitalAllocator, Review Queue,
│       │                        # QuantLab, AIAgent, Screener, Options, Strategies, Backtest,
│       │                        # Analytics, Journal, Reports, SecurityVault, SettingsPage, Login
│       ├── components/          # TradingChart, CookieBanner, Footer
│       └── services/api.js      # Unified REST API client
├── docs/wiki/                   # Unified architecture, API, security, and setup documentation
├── scripts/                     # One-click local launchers (launch.sh / launch.bat)
├── tests/                       # Unified SmartTrade AI safety-gate, redaction, and integration tests
├── .env.example                 # Safe local config template (zero secrets)
└── requirements.txt             # Core local-mode Python requirements (optional extras commented)
```

---

## Hybrid Safety Model (Safe by Default)

| Flag | Default | Effect |
|---|---|---|
| `PAPER_TRADING` | `true` | Routes orders to paper trading simulation. |
| `LIVE_EXECUTION_ENABLED` | `false` | **Second lock:** even if `PAPER_TRADING=false`, live broker orders/modifications/cancellations/GTTs return HTTP `403` until explicitly unlocked. |
| `REQUIRE_USER_APPROVAL` | `true` | Disables unapproved autonomous engine startup; AI trade ideas queue in **Review Queue**. |
| `STRICT_LIVE_DATA` | `false` | Allows offline mock data fallback during local research; set `true` in live mode. |
| `USE_EXTERNAL_MCP` | `false` | Zero external Node MCP processes required in local mode. |

---

## Key Features Merged Across All 4 Repos

- **Trading & Execution (`AlgoTradingWithZerodha`):** Orders (`MIS`, `CNC`, `NRML`, `BO`, `CO`, `AMO`, `GTT OCO`), Watchlist, Portfolio, Review Queue, Emergency Panic Stop, Real-time WebSocket ticks.
- **Human-in-the-Loop Safety (`quantpulse`):** Risk-sized **Manual Trade Ticket** (`POST /api/quant/trade-ticket` — never submits live orders), strictly read-only Kite v3 adapter, exact **Indian Brokerage/STT/GST/SEBI/Stamp Duty/Slippage Calculator** (`POST /api/quant/brokerage/estimate`).
- **QuantPulse Research Lab (`quantpulse`):** Multi-Factor Scanner (Trend, Momentum, Volume, Volatility, Regime, HTF Confluence), **Auto-Strategy Synthesizer**, Custom Strategy Builder, **Walk-Forward Out-of-Sample Ranking**, **ML Probability Calibration** (ROC-AUC & Brier Score), RSS News Sentiment.
- **Capital Allocation & Risk (`quantpulse` + `AlgoTradingWithZerodha`):** **Smart Budget Capital Allocator** (₹2k / ₹3k / ₹10k / custom / live Zerodha cash), **Portfolio Rebalancer**, 95% 1-Day VaR & Correlation Matrix, Monte Carlo stress tests, Margin calculator, Black-Scholes Option Chain Greeks, PCR & Max Pain.
- **AI RAG Agent (`AlgoTradingWithZerodha`):** Multi-provider LLM analysis (Gemini / Groq / Ollama), optional ChromaDB knowledge base, Reflection & Feedback loop, Intraday Plan, Morning Briefing & EOD Digest.
- **Security Vault & Observability (`quantpulse` + `AlgoTradingWithZerodha`):** **Fernet (AES-128-CBC + HMAC-SHA256)** credential encryption (`POST /api/quant/security/encrypt-env`), automatic **Secret Redaction** in logs, security response headers, **NSE Holiday Calendar**, **System Watchdog**, Trade Journal with CSV export.
- **Unified UX (`SmartTradeAI` + `AlgoTradingWithZerodha.io`):** 17-page responsive dark-glass dashboard with status badges (`Paper Mode`, `HITL Safe`), Cookie Consent Banner, and Privacy/Disclaimer Footer.

---

## Quick Start (100% Local — Zero External Services Needed)

### 1. Backend Setup
```bash
python3 -m venv .venv
source .venv/bin/activate       # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # Safe Paper + HITL defaults out of the box
```

### 2. Frontend Setup
```bash
cd frontend
npm install
```

### 3. Run Both (One Command)
- **Linux / macOS:** `./scripts/launch.sh`
- **Windows:** `scripts\launch.bat`

Services start at:
- **Frontend UI:** http://localhost:5173
- **Backend API & Swagger Docs:** http://127.0.0.1:55555/docs
- **Health & Safety Mode:** http://127.0.0.1:55555/health

*(Default local dev login is configured via `ADMIN_USERNAME` / `ADMIN_PASSWORD` in `.env` — change before exposing anywhere.)*

---

## Encrypting Secrets in `.env`

After adding real keys to `.env`, encrypt them at rest with Fernet AES-128-CBC + HMAC-SHA256:
```bash
curl -X POST http://127.0.0.1:55555/api/quant/security/encrypt-env
```
Or click **Encrypt Plaintext .env Keys** on the **Security Vault** page in the UI.

---

## Running Tests & Frontend Build

```bash
# Unified SmartTrade AI tests
python -m unittest discover -s tests -p "test_*.py" -v

# QuantPulse quantitative engine tests (58 tests)
python -m unittest discover -s indian_quant_platform/tests -p "test_*.py" -v

# Frontend production build
npm --prefix frontend run build
```

---

## Documentation

Full guides are available in [`docs/wiki/`](./docs/wiki/Home.md):
- [Architecture & Data Pipeline](./docs/wiki/Architecture-and-Data-Pipeline.md)
- [Zerodha Kite Read-Only Setup](./docs/wiki/Zerodha-Kite-ReadOnly-Setup.md)
- [Strategies, Scanner & Backtesting](./docs/wiki/Strategies-Scanner-and-Backtesting.md)
- [Security, Encryption & Risk Controls](./docs/wiki/Security-Encryption-and-Risk-Controls.md)
- [REST API Reference](./docs/wiki/API-Reference.md)

## License

© 2025–2027 Shuvam Das — All Rights Reserved.
