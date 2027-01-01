# Architecture & Data Pipeline

## System Overview
```
Browser UI (HTML5 / Plotly.js / Lucide / Web Audio) — http://127.0.0.1:8501
        │  (REST + 5s/15s polling + Bearer Auth when API_AUTH_TOKEN is set)
        ▼
FastAPI Server (indian_quant_platform/web/api.py)
  ├── MarketDataEngine (strict_live_data=True, corporate split >35% guard)
  │     ├── KiteReadOnlyDataAdapter (NSE, BSE, NFO, BFO, MCX, CDS)
  │     ├── KiteTickStreamManager (WebSocket binary tick stream)
  │     ├── YahooFinanceAdapter (India & Global fallback)
  │     ├── CSVLocalAdapter & OfflineMockAdapter (explicitly selected only)
  ├── StockScanner (parallel ThreadPoolExecutor, 0–100 score, HTF confluence)
  ├── StrategyLab (9 built-in + CustomRuleStrategy + Auto-Strategy Synthesizer)
  ├── BacktestEngine & WalkForwardValidator (Monte Carlo + 2D sensitivity)
  ├── PaperExecutionEngine & RiskManager (drawdown step-down, sector caps)
  ├── QuantScheduler (09:00 Morning Brief, 15:35 EOD Digest & DB Backup)
  └── SQLite WAL Database (14 tables in storage/quant_platform.db)
```

## Multi-Exchange & Region Support
- **Supported Indian Exchanges**: `NSE` (`.NS`), `BSE` (`.BO`), `NFO`, `BFO`, `MCX`, `CDS`.
- **Market Regions**: `MARKET_REGION=INDIA` (default, NSE calendar + Indian STT/GST/SEBI/Stamp Duty) or `US` / `GLOBAL`.
- **Intraday Charting**: `5m` (5-day lookback), `15m` (15-day lookback), `1h` (45-day lookback) with `YYYY-MM-DD HH:MM` timestamps and `NaN`/`Inf` JSON sanitization.
