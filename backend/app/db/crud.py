"""Database CRUD operations for all models."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.logger import setup_logger
from backend.app.db.models import (
    AsyncSessionLocal,
    KiteSession,
    Order,
    PortfolioSnapshot,
    Signal,
    Strategy,
    Trade,
    User,
    AgentLog,
    BacktestResult,
    SystemConfig,
)

logger = setup_logger("db")

# ── Dependency helper ──────────────────────────────────────────────────────────


async def _session() -> AsyncSession:
    async with AsyncSessionLocal() as s:
        return s


# ── Users ─────────────────────────────────────────────────────────────────────


async def get_user_by_username(username: str) -> Optional[User]:
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(User).where(User.username == username))
        return result.scalar_one_or_none()


async def create_user(username: str, password_hash: str, email: Optional[str] = None, role: str = "user") -> User:
    async with AsyncSessionLocal() as db:
        user = User(username=username, password_hash=password_hash, email=email, role=role)
        db.add(user)
        await db.commit()
        await db.refresh(user)
        return user


async def ensure_admin_exists():
    """Create default admin on first run."""
    from passlib.context import CryptContext
    from backend.app.core.config import settings

    if await get_user_by_username(settings.ADMIN_USERNAME):
        return

    from sqlalchemy.exc import IntegrityError

    pwd_ctx = CryptContext(schemes=["bcrypt"])
    pwd_hash = pwd_ctx.hash(settings.ADMIN_PASSWORD)
    try:
        await create_user(settings.ADMIN_USERNAME, pwd_hash, role="admin")
    except IntegrityError:
        logger.info("Admin user already exists (handled conflict).")


# ── Kite Session ───────────────────────────────────────────────────────────────


async def save_kite_session(access_token: str, kite_user_id: Optional[str] = None):
    async with AsyncSessionLocal() as db:
        # Invalidate old sessions
        await db.execute(update(KiteSession).values(is_valid=False))
        session = KiteSession(access_token=access_token, user_id=kite_user_id, is_valid=True)
        db.add(session)
        await db.commit()


async def get_active_kite_token() -> Optional[str]:
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(KiteSession).where(KiteSession.is_valid.is_(True)).order_by(KiteSession.login_time.desc())
        )
        session = result.scalar_one_or_none()
        return session.access_token if session else None


# ── Orders ────────────────────────────────────────────────────────────────────


async def save_order(order_data: Dict[str, Any]) -> Order:
    async with AsyncSessionLocal() as db:
        order = Order(**order_data)
        db.add(order)
        await db.commit()
        await db.refresh(order)
        return order


async def get_orders(limit: int = 100, status: Optional[str] = None) -> List[Order]:
    async with AsyncSessionLocal() as db:
        query = select(Order).order_by(Order.created_at.desc()).limit(limit)
        if status:
            query = query.where(Order.status == status)
        result = await db.execute(query)
        return result.scalars().all()


async def update_order_status(order_id: str, kite_order_id: str, status: str, avg_price: Optional[float] = None):
    async with AsyncSessionLocal() as db:
        values = {"kite_order_id": kite_order_id, "status": status}
        if avg_price:
            values["average_price"] = avg_price
        await db.execute(update(Order).where(Order.id == order_id).values(**values))
        await db.commit()


# ── Signals ───────────────────────────────────────────────────────────────────


async def save_signal(signal_data: Dict[str, Any]) -> Signal:
    async with AsyncSessionLocal() as db:
        signal = Signal(**signal_data)
        db.add(signal)
        await db.commit()
        await db.refresh(signal)
        return signal


async def get_recent_signals(limit: int = 50) -> List[Signal]:
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Signal).order_by(Signal.created_at.desc()).limit(limit))
        return result.scalars().all()


# ── Strategies ────────────────────────────────────────────────────────────────


async def get_strategies(active_only: bool = False) -> List[Strategy]:
    async with AsyncSessionLocal() as db:
        query = select(Strategy)
        if active_only:
            query = query.where(Strategy.is_active.is_(True))
        result = await db.execute(query)
        return result.scalars().all()


async def create_strategy(data: Dict[str, Any]) -> Strategy:
    async with AsyncSessionLocal() as db:
        strategy = Strategy(**data)
        db.add(strategy)
        await db.commit()
        await db.refresh(strategy)
        return strategy


async def update_strategy(strategy_id: str, data: Dict[str, Any]):
    async with AsyncSessionLocal() as db:
        await db.execute(update(Strategy).where(Strategy.id == strategy_id).values(**data))
        await db.commit()


# ── Trades ────────────────────────────────────────────────────────────────────


async def save_trade(trade_data: Dict[str, Any]) -> Trade:
    async with AsyncSessionLocal() as db:
        trade = Trade(**trade_data)
        db.add(trade)
        await db.commit()
        await db.refresh(trade)
        return trade


async def get_trades(limit: int = 200) -> List[Trade]:
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Trade).order_by(Trade.opened_at.desc()).limit(limit))
        return result.scalars().all()


# ── Portfolio Snapshots ───────────────────────────────────────────────────────


async def create_portfolio_snapshot(
    cash: float,
    realized_pnl: float = 0.0,
    num_trades: int = 0,
    invested: float = 0.0,
    unrealized_pnl: float = 0.0,
):
    """Persist daily portfolio snapshot — upserts by date so only one row per day."""
    async with AsyncSessionLocal() as db:
        today = datetime.now().strftime("%Y-%m-%d")
        existing = await db.execute(select(PortfolioSnapshot).where(PortfolioSnapshot.date == today))
        snap = existing.scalar_one_or_none()
        total_value = cash + invested
        pnl_pct = (realized_pnl / total_value * 100) if total_value > 0 else 0.0

        if snap:
            snap.realized_pnl_today = realized_pnl
            snap.unrealized_pnl = unrealized_pnl
            snap.cash = cash
            snap.invested = invested
            snap.total_value = total_value
            snap.total_pnl = realized_pnl + unrealized_pnl
            snap.pnl_pct = pnl_pct
            snap.num_trades_today = num_trades
        else:
            snap = PortfolioSnapshot(
                date=today,
                total_value=total_value,
                cash=cash,
                invested=invested,
                realized_pnl_today=realized_pnl,
                unrealized_pnl=unrealized_pnl,
                total_pnl=realized_pnl + unrealized_pnl,
                pnl_pct=pnl_pct,
                num_trades_today=num_trades,
            )
            db.add(snap)
        await db.commit()


async def get_portfolio_history(limit: int = 90) -> List[PortfolioSnapshot]:
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(PortfolioSnapshot).order_by(PortfolioSnapshot.date.desc()).limit(limit))
        return result.scalars().all()


# ── Agent Logs ────────────────────────────────────────────────────────────────


async def log_agent_call(
    query: str,
    response: str,
    tools_used: Optional[List] = None,
    duration_ms: Optional[float] = None,
):
    async with AsyncSessionLocal() as db:
        log = AgentLog(
            query=query,
            response=response,
            tools_used=tools_used,
            duration_ms=duration_ms,
        )
        db.add(log)
        await db.commit()


async def get_agent_logs(limit: int = 50) -> List[AgentLog]:
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(AgentLog).order_by(AgentLog.created_at.desc()).limit(limit))
        return result.scalars().all()


# ── Backtest Results ──────────────────────────────────────────────────────────


async def save_backtest_result(data: Dict[str, Any]) -> BacktestResult:
    async with AsyncSessionLocal() as db:
        bt = BacktestResult(**data)
        db.add(bt)
        await db.commit()
        await db.refresh(bt)
        return bt


async def get_backtest_results(limit: int = 20) -> List[BacktestResult]:
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(BacktestResult).order_by(BacktestResult.created_at.desc()).limit(limit))
        return result.scalars().all()
