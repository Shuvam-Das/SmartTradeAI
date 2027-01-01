"""Global configuration and settings for Indian Stock Market Quant Platform.

Safe, read-only market data adapters and paper trading only.
All settings can be customized via environment variables or .env file.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass
from indian_quant_platform.config.crypto_vault import get_secret_env
from pathlib import Path
from typing import List

# Base platform directory
BASE_DIR = Path(__file__).resolve().parent.parent
STORAGE_DIR = BASE_DIR / "storage"
STORAGE_DIR.mkdir(exist_ok=True, parents=True)

# Default Indian Stock Universe (NIFTY 50 and high-liquidity stocks)
DEFAULT_NSE_UNIVERSE: List[str] = [
    "RELIANCE.NS",
    "TCS.NS",
    "HDFCBANK.NS",
    "INFY.NS",
    "ICICIBANK.NS",
    "HINDUNILVR.NS",
    "ITC.NS",
    "SBIN.NS",
    "BHARTIARTL.NS",
    "KOTAKBANK.NS",
    "LT.NS",
    "AXISBANK.NS",
    "ASIANPAINT.NS",
    "TITAN.NS",
    "BAJFINANCE.NS",
    "MARUTI.NS",
    "TATAMOTORS.NS",
    "SUNPHARMA.NS",
    "TATASTEEL.NS",
    "WIPRO.NS",
]

BENCHMARK_SYMBOL = "^NSEI"  # NIFTY 50 index benchmark

SECTOR_MAP: dict[str, str] = {
    "RELIANCE.NS": "ENERGY",
    "TCS.NS": "IT",
    "HDFCBANK.NS": "BANKING",
    "INFY.NS": "IT",
    "ICICIBANK.NS": "BANKING",
    "HINDUNILVR.NS": "FMCG",
    "ITC.NS": "FMCG",
    "SBIN.NS": "BANKING",
    "BHARTIARTL.NS": "TELECOM",
    "KOTAKBANK.NS": "BANKING",
    "LT.NS": "INFRA",
    "AXISBANK.NS": "BANKING",
    "ASIANPAINT.NS": "CONSUMER",
    "TITAN.NS": "CONSUMER",
    "BAJFINANCE.NS": "NBFC",
    "MARUTI.NS": "AUTO",
    "TATAMOTORS.NS": "AUTO",
    "SUNPHARMA.NS": "PHARMA",
    "TATASTEEL.NS": "METALS",
    "WIPRO.NS": "IT",
}



@dataclass
class RiskSettings:
    """Risk management limits and execution constraints."""
    max_risk_per_trade_pct: float = 1.0  # 1.0% maximum risk of portfolio equity per trade
    max_open_positions: int = 5  # Max concurrent active positions
    daily_drawdown_limit_pct: float = 2.5  # Halt new entries if daily simulated loss exceeds 2.5%
    max_portfolio_exposure_pct: float = 100.0  # Max exposure of total equity (1.0x leverage cap)
    trailing_max_drawdown_alert_pct: float = 8.0  # Alert when cumulative portfolio drawdown reaches 8%
    atr_stop_multiplier: float = 2.0  # Default ATR multiplier for volatility-adjusted stop-loss
    atr_profit_multiplier: float = 3.5  # Default ATR multiplier for take-profit target
    min_volume_threshold: int = 50_000  # Avoid illiquid stocks
    slippage_pct: float = 0.0005  # 0.05% estimated simulated execution slippage
    max_positions_per_sector: int = 2  # Prevent sector over-concentration
    allow_delivery_short: bool = False  # Indian cash-equity delivery prohibits overnight shorting


@dataclass
class BrokerageSettings:
    """Indian equity regulatory and brokerage fee structure (Zerodha / NSE model)."""
    brokerage_pct: float = 0.0003  # 0.03% or ₹20 per executed order, whichever is lower
    brokerage_flat_cap_inr: float = 20.0
    stt_delivery_buy_pct: float = 0.001  # 0.1% STT on delivery buy
    stt_delivery_sell_pct: float = 0.001  # 0.1% STT on delivery sell
    stt_intraday_sell_pct: float = 0.00025  # 0.025% STT on intraday sell
    exchange_turnover_fee_pct: float = 0.0000325  # 0.00325% NSE transaction charge
    sebi_turnover_fee_pct: float = 0.000001  # ₹10 per crore (0.0001%)
    stamp_duty_buy_pct: float = 0.00015  # 0.015% on buy turnover
    gst_pct: float = 0.18  # 18% GST on (Brokerage + Exchange fees + SEBI fees)


@dataclass
class PlatformSettings:
    """Master platform settings."""
    app_name: str = "Indian Stock Market Paper-Trading Platform"
    version: str = "1.0.0"
    environment: str = os.getenv("ENVIRONMENT", "development")
    db_path: Path = STORAGE_DIR / "quant_platform.db"
    log_file: Path = STORAGE_DIR / "platform.log"
    log_level: str = os.getenv("LOG_LEVEL", "INFO")
    
    # Capital configuration
    initial_virtual_capital: float = float(os.getenv("INITIAL_VIRTUAL_CAPITAL", "1000000.0"))  # ₹10 Lakh INR
    market_region: str = os.getenv("MARKET_REGION", "INDIA").strip().upper()
    currency_symbol: str = "$" if os.getenv("MARKET_REGION", "INDIA").strip().upper() == "US" else "₹"
    currency_code: str = "USD" if os.getenv("MARKET_REGION", "INDIA").strip().upper() == "US" else "INR"
    
    # Market data provider
    data_provider: str = os.getenv("DATA_PROVIDER", "yahoo")  # 'kite', 'yahoo', 'mock', 'csv'
    strict_live_data: bool = os.getenv("STRICT_LIVE_DATA", "true").lower() in ("true", "1", "yes")
    cache_ttl_minutes: int = 5
    historical_lookback_days: int = 730  # ~2 years default
    
    # Watchlist
    watchlist: List[str] = field(
        default_factory=lambda: (
            [s.strip() for s in os.getenv("WATCHLIST_SYMBOLS", "").split(",") if s.strip()]
            or list(DEFAULT_NSE_UNIVERSE)
        )
    )
    scan_timeframe: str = os.getenv("SCAN_TIMEFRAME", "1d")
    api_auth_token: str = field(default_factory=lambda: get_secret_env("API_AUTH_TOKEN", ""))
    telegram_bot_token: str = field(default_factory=lambda: get_secret_env("TELEGRAM_BOT_TOKEN", ""))
    telegram_chat_id: str = field(default_factory=lambda: get_secret_env("TELEGRAM_CHAT_ID", ""))
    kite_api_secret: str = field(default_factory=lambda: get_secret_env("KITE_API_SECRET", ""))
    benchmark_symbol: str = BENCHMARK_SYMBOL
    
    # Sub-components
    risk: RiskSettings = field(default_factory=RiskSettings)
    brokerage: BrokerageSettings = field(default_factory=BrokerageSettings)
    
    # Server / Dashboard
    host: str = os.getenv("HOST", "127.0.0.1")
    port: int = int(os.getenv("PORT", "8501"))
    
    # Scheduler
    scheduler_interval_minutes: int = int(os.getenv("SCHEDULER_INTERVAL_MINUTES", "5"))
    only_market_hours: bool = os.getenv("ONLY_MARKET_HOURS", "true").lower() in ("true", "1", "yes")


settings = PlatformSettings()
