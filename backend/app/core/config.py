"""
Application Configuration
All settings loaded from environment variables with secure defaults.
"""

import os
from typing import List, Optional
from pydantic import field_validator, AnyHttpUrl
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # ── App ──────────────────────────────────────────────────
    APP_NAME: str = "SmartTrade AI"
    VERSION: str = "3.0.0"
    ENV: str = "development"
    DEBUG: bool = True
    LOG_LEVEL: str = "INFO"

    # ── Security ──────────────────────────────────────────────
    SECRET_KEY: str = "CHANGE_ME_TO_RANDOM_64_CHAR_STRING"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # ── Database (Auto-switches to PostgreSQL in Docker) ──
    DATABASE_URL: str = "sqlite+aiosqlite:///./data/trading.db"

    # Cache & Metrics
    REDIS_URL: str = "redis://redis:6379/0"
    PROMETHEUS_ENABLED: bool = True

    # ── CORS ──────────────────────────────────────────────────
    ALLOWED_ORIGINS: str = (
        "http://localhost:3000,http://127.0.0.1:3000,"
        "http://localhost:5173,http://127.0.0.1:5173,"
        "https://localhost:3000,https://localhost:5173"
    )
    NGROK_URL: Optional[str] = None  # set when running ngrok

    @field_validator("ALLOWED_ORIGINS", mode="before")
    @classmethod
    def parse_origins(cls, v):
        if isinstance(v, list):
            return ",".join(str(i).strip() for i in v if str(i).strip())
        if isinstance(v, str):
            raw = v.strip()
            if raw.startswith("["):
                import json
                try:
                    parsed = json.loads(raw)
                    if isinstance(parsed, list):
                        return ",".join(str(i).strip() for i in parsed if str(i).strip())
                except Exception:
                    pass
            return raw
        return v

    # ── Zerodha / Kite ────────────────────────────────────────
    KITE_API_KEY: str = ""
    KITE_API_SECRET: str = ""
    KITE_ACCESS_TOKEN: str = ""
    KITE_REDIRECT_URL: str = "http://127.0.0.1:55555/api/kite/callback"
    ZERODHA_USER_ID: str = ""
    ZERODHA_PASSWORD: str = ""
    ZERODHA_TOTP_SECRET: str = ""  # For automated daily login

    # ── AI / Gemini (MCP) ─────────────────────────────────────
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-flash-latest"
    GEMINI_TEMPERATURE: float = 0.1  # Low temp for consistent trading decisions

    # ── AI / Social Sentiment (Reddit/OpenAI) ──────────────────
    OPENAI_API_KEY: str = ""
    REDDIT_CLIENT_ID: str = ""
    REDDIT_CLIENT_SECRET: str = ""
    REDDIT_USERNAME: str = ""
    REDDIT_PASSWORD: str = ""

    # ── AI / Gemma 4 (Consensus Auditor) ──────────────────────
    USE_MULTI_AGENT_CONSENSUS: bool = True
    COMMITTEE_AUDIT: bool = True  # Run multiple specialized sub-agents
    DYNAMIC_RISK_SCALING: bool = True  # Scale position size based on consensus
    VALIDATOR_PROVIDER: str = "GEMMA_OLLAMA"  # Options: GEMMA_OLLAMA, GEMMA_GROQ, GEMMA_HF
    VALIDATOR_MODEL: str = "gemma4:26b"
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    GROQ_API_KEY: str = ""  # For lightning fast Gemma 4 validation
    HUGGINGFACE_API_KEY: str = ""

    # ── News & Sentiment ──────────────────────────────────────
    NEWS_API_KEY: str = ""
    NEWS_SOURCES: str = "economic-times,moneycontrol,livemint"

    # ── ChromaDB (RAG Vector Store) ───────────────────────────
    CHROMADB_PATH: str = "./data/chromadb"
    CHROMADB_COLLECTION: str = "trading_knowledge"
    EMBEDDING_MODEL: str = "all-MiniLM-L6-v2"  # Local, free, SOTA

    # ── Notifications ─────────────────────────────────────────
    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_CHAT_ID: str = ""
    SMTP_SERVER: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASS: str = ""
    EMAIL_RECIPIENT: str = ""

    # ── Trading Parameters (Hybrid Safe Defaults) ─────────────
    PAPER_TRADING: bool = True  # SAFETY: Always start with paper trading
    LIVE_EXECUTION_ENABLED: bool = False  # SECOND LOCK: must be True + PAPER_TRADING=False for live orders
    REQUIRE_USER_APPROVAL: bool = True  # Human-in-the-Loop Workflow
    STRICT_LIVE_DATA: bool = False  # Set True in live mode to disable synthetic fallback data
    MARKET_REGION: str = "INDIA"  # INDIA | US | GLOBAL
    MAX_POSITIONS: int = 10
    MAX_POSITION_PCT: float = 0.10  # Max 10% of portfolio per position
    MAX_DAILY_LOSS_PCT: float = 0.03  # Stop trading if daily loss > 3%
    RISK_PER_TRADE_PCT: float = 0.02  # Risk max 2% per trade
    DEFAULT_STOP_LOSS_PCT: float = 0.05  # 5% stop loss
    DEFAULT_TAKE_PROFIT_PCT: float = 0.15  # 15% take profit
    TRAILING_STOP_PCT: float = 0.05  # 5% trailing stop after profit
    PROFIT_PARTIAL_BOOK_PCT: float = 0.10  # Book 50% profit at 10% gain
    MAX_SECTOR_EXPOSURE_PCT: float = 0.30  # Max 30% of portfolio per sector
    MAX_PORTFOLIO_HEAT_PCT: float = 0.06  # Max 6% total portfolio risk (Heat)
    MIN_CONFIDENCE_TO_TRADE: float = 0.65  # Min agent confidence to execute

    # ── Profit First Engine ───────────────────────────────────
    DEFAULT_TRADING_MODE: str = "COLLABORATIVE"  # AUTONOMOUS or COLLABORATIVE
    SCALE_OUT_LEVEL_1_PCT: float = 0.05  # Book 30% at 5% profit
    SCALE_OUT_LEVEL_2_PCT: float = 0.10  # Book 40% at 10% profit
    ATR_STOP_MULTIPLIER: float = 2.0  # Multiplier for Volatility-Aware stops
    AUTO_MODE_SAFETY_RESET_PCT: float = 0.5  # Revert to Manual if 50% of loss limit hit

    TRADING_START_HOUR: int = 9
    TRADING_START_MINUTE: int = 15
    TRADING_END_HOUR: int = 15
    TRADING_END_MINUTE: int = 15

    # ── Strategy ──────────────────────────────────────────────
    WATCHLIST: str = (
        "INFY,RELIANCE,TCS,HDFCBANK,ICICIBANK,SBIN,WIPRO,LT,BAJFINANCE,TATAMOTORS,"
        "GOLD,CRUDEOIL,SILVER,NATURALGAS,CRUDEOILM,"
        "USDINR,GBPINR"
    )
    DEFAULT_EXCHANGE: str = "NSE"
    WATCHLIST_EXCHANGES: str = "NSE,MCX,CDS"
    DEFAULT_PRODUCT_INTRADAY: str = "MIS"
    DEFAULT_PRODUCT_DELIVERY: str = "CNC"
    DEFAULT_PRODUCT_COMMODITY: str = "NRML"

    # ── Market Hours ──────────────────────────────────────────
    EQUITY_START_HOUR: int = 9
    EQUITY_START_MINUTE: int = 15
    EQUITY_END_HOUR: int = 15
    EQUITY_END_MINUTE: int = 30

    COMMODITY_START_HOUR: int = 9
    COMMODITY_START_MINUTE: int = 0
    COMMODITY_END_HOUR: int = 23
    COMMODITY_END_MINUTE: int = 30

    # Limit-Chase & Execution settings
    LIMIT_CHASE_MAX_STEPS: int = 3
    LIMIT_CHASE_INTERVAL: int = 5  # seconds

    # Intelligence settings
    REFLECT_ON_WINS: bool = False  # Set to True to analyze logic even for profitable trades
    CONSECUTIVE_FAILURE_CAUTION_THRESHOLD: int = 3

    # ── MCP (Model Context Protocol — optional) ───────────────
    USE_EXTERNAL_MCP: bool = False
    # Format: name|command|arg1,arg2;...
    EXTERNAL_MCP_SERVERS: str = (
        "yfinance|node|backend/mcp_servers/node_modules/@szemeng76/yfinance-mcp-server/build/index.js;"
        "trading_mcp|node|backend/mcp_servers/trading-mcp/dist/server.js"
    )

    # ── Agent ─────────────────────────────────────────────────
    AGENT_SCAN_INTERVAL_MINUTES: int = 5
    MAX_AGENT_ITERATIONS: int = 20
    AGENT_VERBOSE: bool = False

    # ── Admin ─────────────────────────────────────────────────
    ADMIN_USERNAME: str = "admin"
    ADMIN_PASSWORD: str = "admin123"
    ADMIN_PASSWORD_HASH: str = ""  # Set via setup script

    # ── TradingView Webhook ────────────────────────────────────
    WEBHOOK_SECRET: str = "change_me_strong_secret"  # Must match Pine Script JSON

    # ── Dashboard 2FA (optional TOTP) ─────────────────────────
    DASHBOARD_2FA_SECRET: str = ""  # base32 TOTP secret; empty = disabled

    # ── Multi-Telegram chat ───────────────────────────────────
    TELEGRAM_EXTRA_CHAT_IDS: str = ""  # comma-separated extra chat IDs

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "extra": "ignore",
        "case_sensitive": True,
    }

    @property
    def watchlist_symbols(self) -> List[str]:
        return [s.strip().upper() for s in self.WATCHLIST.split(",") if s.strip()]

    @property
    def all_origins(self) -> List[str]:
        origins = [i.strip() for i in self.ALLOWED_ORIGINS.split(",") if i.strip()]
        if self.NGROK_URL:
            origins.append(self.NGROK_URL)
        return origins

    def get_database_url(self) -> str:
        return self.DATABASE_URL

    def validate_security(self) -> None:
        """
        Startup security audit — warn loudly if insecure defaults are still set.
        Raises RuntimeError if LIVE trading is active with critical security flaws.
        """
        import logging

        sec_logger = logging.getLogger("security")

        warnings = []
        critical = []

        if self.SECRET_KEY in ("CHANGE_ME_TO_RANDOM_64_CHAR_STRING", ""):
            warnings.append("SECRET_KEY is using the default insecure value — JWT tokens can be forged!")

        if self.WEBHOOK_SECRET in ("change_me_strong_secret", ""):
            warnings.append("WEBHOOK_SECRET is using the default value — TradingView webhook is unprotected!")

        if self.ADMIN_PASSWORD in ("admin123", "admin", "password", ""):
            warnings.append("ADMIN_PASSWORD is using a trivially guessable default!")

        if not self.KITE_API_KEY or not self.KITE_API_SECRET:
            critical.append("KITE_API_KEY / KITE_API_SECRET are not set — Zerodha will not work!")

        if not self.GEMINI_API_KEY:
            warnings.append("GEMINI_API_KEY is not set — AI agent will fail to initialize!")

        for w in warnings:
            sec_logger.warning("⚠️  SECURITY WARNING: %s", w)

        # In LIVE trading mode, critical misconfigs are fatal
        if not self.PAPER_TRADING and self.LIVE_EXECUTION_ENABLED and critical:
            for c in critical:
                sec_logger.critical("CRITICAL MISCONFIGURATION: %s", c)
            raise RuntimeError(f"LIVE trading blocked due to critical misconfigurations: {critical}")

        for c in critical:
            sec_logger.info("Broker not configured (safe paper/research mode): %s", c)

    def resolve_encrypted_secrets(self) -> None:
        """Transparently decrypt Fernet-encrypted ENC:... values using QuantPulse crypto_vault."""
        try:
            from indian_quant_platform.config.crypto_vault import decrypt_secret, is_encrypted
        except Exception:
            return
        for field_name in (
            "KITE_API_KEY",
            "KITE_API_SECRET",
            "KITE_ACCESS_TOKEN",
            "ZERODHA_PASSWORD",
            "ZERODHA_TOTP_SECRET",
            "GEMINI_API_KEY",
            "OPENAI_API_KEY",
            "GROQ_API_KEY",
            "TELEGRAM_BOT_TOKEN",
            "TELEGRAM_CHAT_ID",
            "SECRET_KEY",
        ):
            val = getattr(self, field_name, "")
            if isinstance(val, str) and is_encrypted(val):
                try:
                    object.__setattr__(self, field_name, decrypt_secret(val))
                except Exception:
                    pass

    @property
    def is_live_execution_allowed(self) -> bool:
        """True only when BOTH PAPER_TRADING=False AND LIVE_EXECUTION_ENABLED=True."""
        return (not self.PAPER_TRADING) and self.LIVE_EXECUTION_ENABLED

    @property
    def execution_mode(self) -> str:
        if self.is_live_execution_allowed:
            return "LIVE"
        if self.PAPER_TRADING:
            return "PAPER"
        return "READ_ONLY"


settings = Settings()
settings.resolve_encrypted_secrets()
settings.validate_security()
