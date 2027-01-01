"""
SQLAlchemy async database models — SQLite backend.
File is stored locally, can be placed in a Google Drive synced folder.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import AsyncGenerator

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    Enum,
    Index,
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, relationship
from sqlalchemy.sql import func
import enum

from backend.app.core.config import settings

# ── Engine & Session ─────────────────────────────────────────
engine_args = {
    "echo": settings.DEBUG,
    "future": True,
}

# Handle SQLite specific arguments
if "sqlite" in settings.DATABASE_URL:
    engine_args["connect_args"] = {"check_same_thread": False}

engine = create_async_engine(settings.DATABASE_URL, **engine_args)

AsyncSessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency — yields async DB session."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def init_db():
    """Create all tables on startup."""
    import logging

    logger = logging.getLogger("uvicorn.error")
    logger.info("Initializing database (via Alembic). Ensure migrations are run!")
    # async with engine.begin() as conn:
    #     await conn.run_sync(Base.metadata.create_all)


class Base(DeclarativeBase):
    pass


# ── Enums ────────────────────────────────────────────────────
class OrderSide(str, enum.Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(str, enum.Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    SL = "SL"
    SL_M = "SL-M"


class OrderProduct(str, enum.Enum):
    MIS = "MIS"  # Intraday
    CNC = "CNC"  # Delivery
    NRML = "NRML"  # F&O Normal
    CO = "CO"  # Cover Order
    BO = "BO"  # Bracket Order


class OrderStatus(str, enum.Enum):
    PENDING = "PENDING"
    OPEN = "OPEN"
    COMPLETE = "COMPLETE"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    PAPER = "PAPER"


class OrderVariety(str, enum.Enum):
    REGULAR = "regular"
    AMO = "amo"
    CO = "co"
    BO = "bo"
    AUCTION = "auction"


class Exchange(str, enum.Enum):
    NSE = "NSE"
    BSE = "BSE"
    NFO = "NFO"
    CDS = "CDS"
    MCX = "MCX"
    BFO = "BFO"


class SignalAction(str, enum.Enum):
    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"
    EXIT_LONG = "EXIT_LONG"
    EXIT_SHORT = "EXIT_SHORT"


class ApprovalStatus(str, enum.Enum):
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXECUTED = "EXECUTED"


class StrategyType(str, enum.Enum):
    MA_CROSSOVER = "MA_CROSSOVER"
    RSI = "RSI"
    MACD = "MACD"
    BOLLINGER = "BOLLINGER"
    BREAKOUT = "BREAKOUT"
    MOMENTUM = "MOMENTUM"
    MEAN_REVERSION = "MEAN_REVERSION"
    AI_AGENT = "AI_AGENT"
    CUSTOM = "CUSTOM"


# ── Models ───────────────────────────────────────────────────


class User(Base):
    __tablename__ = "users"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    username = Column(String(50), unique=True, nullable=False, index=True)
    email = Column(String(120), unique=True, nullable=True)
    password_hash = Column(String(256), nullable=False)
    role = Column(String(20), default="user")  # admin, user, readonly
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    last_login = Column(DateTime(timezone=True), nullable=True)


class KiteSession(Base):
    __tablename__ = "kite_sessions"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    access_token = Column(Text, nullable=False)
    user_id = Column(String, nullable=True)
    login_time = Column(DateTime(timezone=True), server_default=func.now())
    expires_at = Column(DateTime(timezone=True), nullable=True)
    is_valid = Column(Boolean, default=True)


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        Index("ix_orders_symbol", "symbol"),
        Index("ix_orders_status", "status"),
        Index("ix_orders_created_at", "created_at"),
    )

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    kite_order_id = Column(String(50), nullable=True, index=True)
    kite_parent_order_id = Column(String(50), nullable=True)

    symbol = Column(String(50), nullable=False)
    exchange = Column(String(10), default="NSE")
    variety = Column(String(20), default="regular")
    product = Column(String(10), nullable=False)
    order_type = Column(String(10), nullable=False)
    side = Column(String(10), nullable=False)
    quantity = Column(Integer, nullable=False)
    price = Column(Float, nullable=True)
    trigger_price = Column(Float, nullable=True)
    average_price = Column(Float, nullable=True)
    filled_quantity = Column(Integer, default=0)

    status = Column(String(20), default="PENDING")
    status_message = Column(Text, nullable=True)
    is_paper = Column(Boolean, default=True)

    signal_id = Column(String, ForeignKey("signals.id"), nullable=True)
    strategy_id = Column(String, ForeignKey("strategies.id"), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    exchange_timestamp = Column(DateTime(timezone=True), nullable=True)


class Trade(Base):
    """Completed round-trip trades (buy + sell pair)."""

    __tablename__ = "trades"
    __table_args__ = (
        Index("ix_trades_symbol", "symbol"),
        Index("ix_trades_closed_at", "closed_at"),
    )

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    symbol = Column(String(50), nullable=False)
    exchange = Column(String(10), default="NSE")
    product = Column(String(10), nullable=False)

    entry_order_id = Column(String, ForeignKey("orders.id"), nullable=True)
    exit_order_id = Column(String, ForeignKey("orders.id"), nullable=True)

    side = Column(String(10), nullable=False)  # BUY (long) or SELL (short)
    quantity = Column(Integer, nullable=False)
    entry_price = Column(Float, nullable=False)
    exit_price = Column(Float, nullable=True)
    avg_entry_price = Column(Float, nullable=True)
    avg_exit_price = Column(Float, nullable=True)

    gross_pnl = Column(Float, default=0.0)
    fees = Column(Float, default=0.0)  # Brokerage + STT + GST
    net_pnl = Column(Float, default=0.0)

    is_paper = Column(Boolean, default=True)
    sector = Column(String(50), nullable=True)
    opened_at = Column(DateTime(timezone=True), server_default=func.now())
    closed_at = Column(DateTime(timezone=True), nullable=True)

    strategy_id = Column(String, ForeignKey("strategies.id"), nullable=True)


class Position(Base):
    """Current open positions (live view)."""

    __tablename__ = "positions"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    symbol = Column(String(50), nullable=False, unique=True, index=True)
    exchange = Column(String(10), default="NSE")
    product = Column(String(10), nullable=False)

    quantity = Column(Integer, default=0)
    overnight_quantity = Column(Integer, default=0)
    avg_price = Column(Float, default=0.0)
    current_price = Column(Float, default=0.0)

    unrealized_pnl = Column(Float, default=0.0)
    realized_pnl = Column(Float, default=0.0)
    sector = Column(String(50), nullable=True)

    stop_loss = Column(Float, nullable=True)
    take_profit = Column(Float, nullable=True)
    trailing_stop = Column(Float, nullable=True)

    opened_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    strategy_id = Column(String, ForeignKey("strategies.id"), nullable=True)


class Strategy(Base):
    __tablename__ = "strategies"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String(100), nullable=False)
    description = Column(Text, nullable=True)
    strategy_type = Column(String(50), nullable=False)
    params = Column(JSON, nullable=True)  # Strategy-specific parameters
    is_active = Column(Boolean, default=False)
    is_ai_generated = Column(Boolean, default=False)

    # Performance tracking
    total_trades = Column(Integer, default=0)
    winning_trades = Column(Integer, default=0)
    total_pnl = Column(Float, default=0.0)
    sharpe_ratio = Column(Float, nullable=True)
    max_drawdown = Column(Float, nullable=True)
    win_rate = Column(Float, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    last_signal_at = Column(DateTime(timezone=True), nullable=True)


class Signal(Base):
    """Trading signals generated by agent or strategies."""

    __tablename__ = "signals"
    __table_args__ = (
        Index("ix_signals_symbol", "symbol"),
        Index("ix_signals_created_at", "created_at"),
    )

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    symbol = Column(String(50), nullable=False)
    exchange = Column(String(10), default="NSE")
    action = Column(String(20), nullable=False)  # BUY, SELL, HOLD

    confidence = Column(Float, default=0.5)
    price_at_signal = Column(Float, nullable=True)
    suggested_entry = Column(Float, nullable=True)
    suggested_sl = Column(Float, nullable=True)
    suggested_tp = Column(Float, nullable=True)
    suggested_qty = Column(Integer, nullable=True)

    # Signal sources + reasoning
    ta_signal = Column(String(10), nullable=True)
    ta_confidence = Column(Float, nullable=True)
    fa_signal = Column(String(10), nullable=True)
    fa_confidence = Column(Float, nullable=True)
    sentiment_signal = Column(String(10), nullable=True)
    sentiment_score = Column(Float, nullable=True)
    agent_reasoning = Column(Text, nullable=True)  # Agent's full reasoning

    source = Column(String(50), default="AI_AGENT")  # AI_AGENT, STRATEGY, MANUAL
    strategy_id = Column(String, ForeignKey("strategies.id"), nullable=True)

    is_executed = Column(Boolean, default=False)
    order_id = Column(String, nullable=True)

    # Human-in-the-loop strategy approval tracking
    approval_status = Column(String(20), default="APPROVED")
    is_proposal = Column(Boolean, default=False)
    sim_win_rate_pct = Column(Float, nullable=True)
    sim_max_drawdown_pct = Column(Float, nullable=True)

    # Validation / Consensus results
    validation_status = Column(String(20), nullable=True)  # APPROVED, REJECTED, NEUTRAL
    auditor_reasoning = Column(Text, nullable=True)
    consensus_score = Column(Float, nullable=True)

    # Committee Breakdown
    sentiment_consensus = Column(Float, nullable=True)
    value_consensus = Column(Float, nullable=True)
    risk_consensus = Column(Float, nullable=True)
    correlation_consensus = Column(Float, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    expires_at = Column(DateTime(timezone=True), nullable=True)


class PortfolioSnapshot(Base):
    """Daily portfolio value snapshots."""

    __tablename__ = "portfolio_snapshots"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    date = Column(String(10), nullable=False, unique=True)  # YYYY-MM-DD
    total_value = Column(Float, nullable=False)
    cash = Column(Float, nullable=False)
    invested = Column(Float, nullable=False)
    unrealized_pnl = Column(Float, default=0.0)
    realized_pnl_today = Column(Float, default=0.0)
    total_pnl = Column(Float, default=0.0)
    pnl_pct = Column(Float, default=0.0)
    num_positions = Column(Integer, default=0)
    num_trades_today = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class GTTOrder(Base):
    """Good Till Triggered orders (persistent conditional orders)."""

    __tablename__ = "gtt_orders"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    kite_gtt_id = Column(Integer, nullable=True)
    symbol = Column(String(50), nullable=False)
    exchange = Column(String(10), default="NSE")
    trigger_type = Column(String(20), nullable=False)  # single, two-leg
    condition = Column(JSON, nullable=False)  # trigger values
    orders = Column(JSON, nullable=False)  # order config
    status = Column(String(20), default="active")
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class SystemConfig(Base):
    """Runtime configuration key-value store."""

    __tablename__ = "system_config"

    key = Column(String(100), primary_key=True)
    value = Column(Text, nullable=True)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())


class AgentLog(Base):
    """Agent decision audit trail for explainability."""

    __tablename__ = "agent_logs"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    session_id = Column(String(50), nullable=True)
    query = Column(Text, nullable=False)
    response = Column(Text, nullable=False)
    tools_used = Column(JSON, nullable=True)
    tokens_used = Column(Integer, nullable=True)
    duration_ms = Column(Float, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class BacktestResult(Base):
    """Backtest run results storage."""

    __tablename__ = "backtest_results"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    strategy_name = Column(String(100), nullable=False)
    symbol = Column(String(50), nullable=False)
    from_date = Column(String(10), nullable=False)
    to_date = Column(String(10), nullable=False)
    initial_capital = Column(Float, nullable=False)
    final_capital = Column(Float, nullable=False)
    total_return_pct = Column(Float, nullable=False)
    cagr = Column(Float, nullable=True)
    sharpe_ratio = Column(Float, nullable=True)
    sortino_ratio = Column(Float, nullable=True)
    max_drawdown_pct = Column(Float, nullable=True)
    win_rate = Column(Float, nullable=True)
    total_trades = Column(Integer, nullable=True)
    avg_trade_pnl = Column(Float, nullable=True)
    params = Column(JSON, nullable=True)
    trade_log = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
