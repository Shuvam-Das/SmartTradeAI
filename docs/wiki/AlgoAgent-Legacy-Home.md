# AlgoTrading RAG Agentic System v2.0

Welcome to the **AlgoTrading RAG System** Wiki! This document serves as the central hub for understanding the architecture, features, configuration, and deployment processes of your sovereign autonomous trading application.

---

## 📖 Overview

The **AlgoTrading RAG System v2.0** is an intelligent, agent-driven algorithmic trading platform built natively on **Zerodha Kite Connect**. It uses **Gemini 1.5 Flash** integrated with a **ChromaDB Vector Store (RAG)** to intelligently ingest market knowledge, synthesize sentiment, and propose fully realized trading strategies via its **LangChain** MCP interface.

Unlike standard deterministic algo-traders, this system dynamically creates strategies based on NLP prompts and acts as your personalized remote analyst.

---

## ✨ Core Features

*   **🤖 Intelligent Trading Agent**: Driven by LangChain ReAct patterns, it parses human-language goals (e.g., *"Find a swing trade on INFY"*), searches its local Vector DB for past contexts, and constructs actionable JSON directives.
*   **🛡️ Human-in-the-Loop Workflow**: Never risk capital blindly! The agent automatically runs local Monte Carlo/historical backtests (`pandas-ta-classic`) and places the setup in a **Review Queue**. The user has the final say to click `Approve & Trade Live`.
*   **📊 Comprehensive Dashboard**: A React + TailwindCSS dashboard loaded with real-time portfolio tracking, Options analytics, custom screeners, and a trade journal with visual performance charting.
*   **⚡ Fully Automated Orchestrator**: The backend uses `APScheduler` to run predefined cron jobs (Morning pre-market prep, 5-minute position monitors, and 3:15 PM Intraday auto-squaring).
*   **🔐 Local-First Privacy**: Market data dependencies and SQLite execution stores run completely locally. Only the abstracted strategy texts are processed by Gemini.

---

## 🏛️ System Architecture

```mermaid
graph TD
    User([Trader/User]) -->|Views Dashboard| ReactFrontend[React UI Dashboard]
    ReactFrontend -->|API & WebSocket| FastAPIBackend(FastAPI Orchestrator)
    
    FastAPIBackend -->|Strategy Prompts| RAGAgent[Gemini RAG Agent]
    RAGAgent <-->|Embeddings & Recall| ChromaDB[(ChromaDB Vector Store)]
    
    FastAPIBackend -->|Historical/Live Klines| ZerodhaAPI[Zerodha Kite API]
    FastAPIBackend -->|Signal Intercept| RiskManager[Risk & Constraints Engine]
    
    RiskManager -->|Human-in-Loop| SQLiteDB[(Local SQLite DB)]
    SQLiteDB -->|Pending Approval| ReactFrontend
    
    ReactFrontend -->|Approve Action| ZerodhaAPI
```

---

## ⚙️ Configuration & Environment

The platform expects a properly formatted `.env` file located in the root directory. 

> [!WARNING]
> Keep your `.env` securely ignored via `.gitignore`. Never commit these secrets!

```ini
# Core Configuration
ENV="production"
SECRET_KEY="<Auto_Generated_64_Char_Key>"
DATABASE_URL="sqlite+aiosqlite:///./data/trading.db"

# API & Brokers
KITE_API_KEY="<Your_Zerodha_Key>"
KITE_API_SECRET="<Your_Zerodha_Secret>"
ZERODHA_USER_ID="<Your_Zerodha_ID>"
ZERODHA_TOTP_SECRET="<Your_Base32_TOTP>"

# LLM Providers
GEMINI_API_KEY="<Your_Gemini_Key>"
GEMINI_MODEL="gemini-1.5-flash"
```

---

## 🚀 Installation & Deployment

### 1. Local Deployment (Windows)
The repository contains an automated `.bat` bootstrap sequence. Simply double-click or run:
```powershell
.\scripts\start.bat
```
This script intelligently detects Python/Node paths, auto-generates your database schemas, creates a randomized `SECRET_KEY`, and boots the frontend/backend servers concurrently.

**Access locally:**
*   Frontend: `http://localhost:5173`
*   Backend API Docs: `http://localhost:8000/docs`

### 2. CI/CD & GitHub Actions
The repository is armed with an automated `.github/workflows/ci-cd.yml` pipeline that performs:
1. Python Code Linting (`flake8`, `mypy`).
2. Security Vulnerability Scanning (`bandit`).
3. Automated React Native Build verification (`npm run build`).

If configured via GitHub Secrets, a successful push to `main` can automatically push documentation to GitHub Pages.

---

## 🚦 Human in the Loop Workflow

To maintain absolute fiscal safety, if `REQUIRE_USER_APPROVAL` is `True` in `backend/app/core/config.py` (Default):
1. **Request:** You ask the agent on the Dashboard for an intraday bank setup.
2. **Analysis:** The Agent triggers the `simulate_and_cross_validate` tool, reviewing historical win rates locally.
3. **Queue:** The agent creates the strategy ticket (Status: `PENDING_APPROVAL`).
4. **Approval:** Go to the `Review Queue` tab on your UI. Review the Win Rate, Max Drawdown, and AI Reasoning. Click **Approve** to authorize the backend to transmit the `PLACE_ORDER` POST request to Zerodha.

---

## 🔒 Security Best Practices
- **Auto-Logout:** Frontend local storage tokens expire based on the backend FastApi access configuration (default 60m).
- **SQLite Drive Sync:** The system utilizes standard SQLite locking. Avoid opening the `.db` file manually in database browsers *while* the broker algorithms are actively writing tick data, as it can induce `DATABASE_LOCKED` faults.
- **Panic Stop:** Accessible within the Settings UI, the **Panic Button** securely dumps all open MIS day-trade positions to market value directly overriding all trailing constraints, minimizing downside in a flash crash.
