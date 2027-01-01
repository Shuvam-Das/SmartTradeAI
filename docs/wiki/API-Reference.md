# REST API Reference

Base URL: `http://127.0.0.1:8501`

## Health, Market & Watchlist
- `GET /api/health` — Engine status, active provider, NSE session state, and VIX status.
- `GET /api/market/pulse` — NIFTY 50, SENSEX, and INDIA VIX live snapshot.
- `GET /api/watchlist` | `POST /api/watchlist` | `DELETE /api/watchlist/{symbol}` — Manage active symbols.
- `GET /api/quote/{symbol}` — Live quote with 5-level Kite bid/ask depth when available.

## Zerodha Read-Only & WebSocket
- `GET /api/zerodha/login-url` — Generates OAuth login URL with CSRF `state` nonce.
- `GET /api/zerodha/callback` — Exchanges `request_token` and stores encrypted `KITE_ACCESS_TOKEN`.
- `GET /api/zerodha/sync` — Returns holdings, positions (with `current_state`, `assistant_action`, `best_price`, `target_price`, `stop_loss_price`), `orders`, `trades`, and equity margins.
- `GET /api/stream/status` | `POST /api/stream/start` | `POST /api/stream/stop` — Manage Kite WebSocket tick stream.

## Scanner, Charts & Strategies
- `GET /api/scanner?timeframe=1d` — Multi-factor scan (`1d`, `1h`, `15m`, `5m`).
- `GET /api/stock/{symbol}/candles?timeframe=1d` — OHLCV + indicators + `BUY`/`SELL` markers.
- `GET /api/strategies/rank?symbol=RELIANCE.NS` — Walk-forward out-of-sample strategy ranking.
- `POST /api/strategies/custom` — Save & screen custom rules.
- `POST /api/strategies/auto-generate` — Auto-synthesize optimal strategy from market data & backtest Sharpe.

## Backtesting, Risk, F&O & Security
- `POST /api/backtest/run` | `POST /api/backtest/sensitivity` — Backtest, Monte Carlo, and 2D Sharpe heatmap.
- `POST /api/portfolio/allocate` | `GET /api/portfolio/rebalance` — Smart budget allocator & rebalance advisor.
- `POST /api/trade-ticket` — Prepare risk-sized manual trade ticket.
- `GET /api/risk/analytics` — 95% VaR & correlation matrix.
- `GET /api/fno/option-chain` — Black-Scholes Greeks, PCR, and Max Pain.
- `GET /api/journal` | `POST /api/journal` | `GET /api/journal/export` — Trade journal CRUD & CSV export.
- `GET /api/security/status` | `POST /api/security/encrypt-env` — Secret encryption status & in-place `.env` encryption.
