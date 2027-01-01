# QuantPulse India Wiki

Welcome to the **QuantPulse India** documentation! This platform is a local, privacy-first **Indian Stock Market Quantitative Research & Human-in-the-Loop Trading Assistant** built with Python, FastAPI, SQLite WAL, and Plotly.

## Safety & Design Philosophy
- **Human-in-the-Loop Only**: All broker integrations (`KiteReadOnlyDataAdapter`, `KiteTickStreamManager`) are strictly **read-only**. The platform never places, modifies, or cancels live orders.
- **Strict Real-Data Mode**: `STRICT_LIVE_DATA=true` prevents silent fallback to synthetic mock data when live market feeds are unavailable.
- **Encrypted Secrets at Rest**: All API keys, access tokens, and bot tokens are protected with **Fernet (AES-128-CBC + HMAC-SHA256)** and **Windows DPAPI / PBKDF2-HMAC-SHA256**.

## Wiki Navigation
1. [[Architecture & Data Pipeline|Architecture-and-Data-Pipeline]]
2. [[Zerodha Kite Read-Only Setup|Zerodha-Kite-ReadOnly-Setup]]
3. [[Strategies, Scanner & Backtesting|Strategies-Scanner-and-Backtesting]]
4. [[Security, Encryption & Risk Controls|Security-Encryption-and-Risk-Controls]]
5. [[REST API Reference|API-Reference]]
