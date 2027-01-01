"""Virtual Portfolio Manager for Paper-Trading.

Maintains virtual cash balances, active simulated positions, margin utilization,
mark-to-market valuations, realized/unrealized P&L, and persists snapshots to database.
All balances are strictly virtual / simulated INR.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Dict, List, Optional
import pandas as pd

from indian_quant_platform.config.settings import settings
from indian_quant_platform.data.database import DatabaseManager, get_db
from indian_quant_platform.data.models import (
    OrderSide,
    PortfolioSnapshot,
    PositionStatus,
    VirtualPosition,
)

logger = logging.getLogger(__name__)


class VirtualPortfolioManager:
    """Tracks simulated capital, positions, and mark-to-market performance."""

    def __init__(self, db: Optional[DatabaseManager] = None, initial_capital: Optional[float] = None) -> None:
        self.db = db or get_db()
        self.initial_capital = initial_capital or settings.initial_virtual_capital
        self.cash_balance = self.initial_capital
        self.positions: Dict[str, VirtualPosition] = {}
        self.realized_pnl = 0.0
        self.day_start_equity = self.initial_capital
        self.current_trading_day: date = datetime.now().date()
        self.peak_equity = self.initial_capital
        self._load_positions_from_db()

    def _load_positions_from_db(self) -> None:
        """Loads open virtual positions from database on startup."""
        query = """
        SELECT symbol, side, quantity, average_price, current_price, stop_loss, target_price,
               unrealized_pnl, realized_pnl, max_favorable_excursion, max_adverse_excursion,
               opened_at, updated_at, closed_at, status
        FROM virtual_positions
        WHERE status = 'OPEN';
        """
        rows = self.db.fetch_all(query)
        for r in rows:
            pos = VirtualPosition(
                symbol=r["symbol"],
                side=OrderSide(r["side"]),
                quantity=int(r["quantity"]),
                average_price=float(r["average_price"]),
                current_price=float(r["current_price"]),
                stop_loss=float(r["stop_loss"]),
                target_price=float(r["target_price"]),
                unrealized_pnl=float(r["unrealized_pnl"]),
                realized_pnl=float(r["realized_pnl"]),
                max_favorable_excursion=float(r["max_favorable_excursion"]),
                max_adverse_excursion=float(r["max_adverse_excursion"]),
                opened_at=datetime.fromisoformat(r["opened_at"]),
                updated_at=datetime.fromisoformat(r["updated_at"]),
                closed_at=datetime.fromisoformat(r["closed_at"]) if r["closed_at"] else None,
                status=PositionStatus(r["status"]),
            )
            self.positions[pos.symbol] = pos

        margin_used = sum(p.quantity * p.average_price for p in self.positions.values() if p)
        self.cash_balance = max(0.0, self.initial_capital - margin_used + self.realized_pnl)

    @property
    def total_equity(self) -> float:
        """Total portfolio equity = cash + cost basis of open positions + unrealized P&L."""
        unrealized = sum(p.unrealized_pnl for p in self.positions.values() if p)
        cost_basis = sum(p.quantity * p.average_price for p in self.positions.values() if p)
        return self.cash_balance + cost_basis + unrealized

    @property
    def margin_utilized(self) -> float:
        return sum(p.quantity * p.average_price for p in self.positions.values() if p)

    @property
    def exposure_pct(self) -> float:
        eq = self.total_equity
        return (self.margin_utilized / eq * 100.0) if eq > 0 else 0.0

    @property
    def daily_drawdown_pct(self) -> float:
        today = datetime.now().date()
        if today != self.current_trading_day:
            self.day_start_equity = self.total_equity
            self.current_trading_day = today

        if self.day_start_equity <= 0:
            return 0.0
        dd = (self.day_start_equity - self.total_equity) / self.day_start_equity * 100.0
        return max(0.0, dd)

    @property
    def total_drawdown_pct(self) -> float:
        eq = self.total_equity
        if eq > self.peak_equity:
            self.peak_equity = eq
        if self.peak_equity <= 0:
            return 0.0
        return (self.peak_equity - eq) / self.peak_equity * 100.0

    def open_position(
        self,
        symbol: str,
        side: OrderSide,
        quantity: int,
        fill_price: float,
        stop_loss: float,
        target_price: float,
        commission: float,
    ) -> VirtualPosition:
        """Adds a newly executed simulated position."""
        cost = quantity * fill_price + commission
        self.cash_balance -= cost

        now = datetime.now()
        pos = VirtualPosition(
            symbol=symbol,
            side=side,
            quantity=quantity,
            average_price=fill_price,
            current_price=fill_price,
            stop_loss=stop_loss,
            target_price=target_price,
            unrealized_pnl=-commission,
            realized_pnl=0.0,
            max_favorable_excursion=0.0,
            max_adverse_excursion=0.0,
            opened_at=now,
            updated_at=now,
            status=PositionStatus.OPEN,
        )
        self.positions[symbol] = pos
        self._save_position_to_db(pos)
        self.record_snapshot()
        return pos

    def close_position(
        self,
        symbol: str,
        exit_price: float,
        commission: float,
    ) -> Optional[VirtualPosition]:
        """Closes an open position and updates balances."""
        pos = self.positions.get(symbol)
        if not pos:
            return None

        proceeds = pos.quantity * exit_price - commission
        if pos.side == OrderSide.BUY:
            pnl = (exit_price - pos.average_price) * pos.quantity - commission
        else:
            pnl = (pos.average_price - exit_price) * pos.quantity - commission

        self.cash_balance += proceeds
        self.realized_pnl += pnl

        now = datetime.now()
        pos.current_price = exit_price
        pos.realized_pnl = pnl
        pos.unrealized_pnl = 0.0
        pos.closed_at = now
        pos.updated_at = now
        pos.status = PositionStatus.CLOSED

        del self.positions[symbol]
        self._save_position_to_db(pos)
        self.record_snapshot()
        return pos

    def update_prices(self, price_map: Dict[str, float]) -> None:
        """Mark-to-market updates for all active open positions."""
        now = datetime.now()
        for sym, pos in self.positions.items():
            if pos and sym in price_map:
                curr_p = price_map[sym]
                pos.current_price = curr_p
                pos.updated_at = now

                if pos.side == OrderSide.BUY:
                    unrealized = (curr_p - pos.average_price) * pos.quantity
                else:
                    unrealized = (pos.average_price - curr_p) * pos.quantity

                pos.unrealized_pnl = round(unrealized, 2)
                pos.max_favorable_excursion = max(pos.max_favorable_excursion, unrealized)
                pos.max_adverse_excursion = min(pos.max_adverse_excursion, unrealized)
                self._save_position_to_db(pos)

    def _save_position_to_db(self, pos: VirtualPosition) -> None:
        query = """
        INSERT INTO virtual_positions (
            symbol, side, quantity, average_price, current_price, stop_loss, target_price,
            unrealized_pnl, realized_pnl, max_favorable_excursion, max_adverse_excursion,
            opened_at, updated_at, closed_at, status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(symbol) DO UPDATE SET
            quantity=excluded.quantity,
            average_price=excluded.average_price,
            current_price=excluded.current_price,
            stop_loss=excluded.stop_loss,
            target_price=excluded.target_price,
            unrealized_pnl=excluded.unrealized_pnl,
            realized_pnl=excluded.realized_pnl,
            max_favorable_excursion=excluded.max_favorable_excursion,
            max_adverse_excursion=excluded.max_adverse_excursion,
            updated_at=excluded.updated_at,
            closed_at=excluded.closed_at,
            status=excluded.status;
        """
        with self.db.transaction() as cur:
            cur.execute(
                query,
                (
                    pos.symbol,
                    pos.side.value,
                    pos.quantity,
                    pos.average_price,
                    pos.current_price,
                    pos.stop_loss,
                    pos.target_price,
                    pos.unrealized_pnl,
                    pos.realized_pnl,
                    pos.max_favorable_excursion,
                    pos.max_adverse_excursion,
                    pos.opened_at.isoformat(),
                    pos.updated_at.isoformat(),
                    pos.closed_at.isoformat() if pos.closed_at else None,
                    pos.status.value,
                ),
            )

    def record_snapshot(self) -> None:
        """Saves current portfolio metrics snapshot into database."""
        try:
            query = """
            INSERT INTO portfolio_snapshots (
                timestamp, total_equity, cash_balance, margin_utilized, unrealized_pnl,
                realized_pnl, open_positions_count, daily_drawdown_pct, total_drawdown_pct
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
            """
            now_iso = datetime.now().isoformat()
            unrealized = sum(p.unrealized_pnl for p in self.positions.values() if p)
            with self.db.transaction() as cur:
                cur.execute(
                    query,
                    (
                        now_iso,
                        round(self.total_equity, 2),
                        round(self.cash_balance, 2),
                        round(self.margin_utilized, 2),
                        round(unrealized, 2),
                        round(self.realized_pnl, 2),
                        len(self.positions),
                        round(self.daily_drawdown_pct, 2),
                        round(self.total_drawdown_pct, 2),
                    ),
                )
        except Exception as e:
            logger.error(f"Failed to record portfolio snapshot: {e}")

    def get_summary(self) -> Dict[str, Any]:
        """Returns instantaneous summary dict for UI display."""
        unrealized = sum(p.unrealized_pnl for p in self.positions.values() if p)
        return {
            "initial_capital": self.initial_capital,
            "total_equity": round(self.total_equity, 2),
            "cash_balance": round(self.cash_balance, 2),
            "margin_utilized": round(self.margin_utilized, 2),
            "unrealized_pnl": round(unrealized, 2),
            "realized_pnl": round(self.realized_pnl, 2),
            "open_positions_count": len(self.positions),
            "exposure_pct": round(self.exposure_pct, 1),
            "daily_drawdown_pct": round(self.daily_drawdown_pct, 2),
            "total_drawdown_pct": round(self.total_drawdown_pct, 2),
            "currency": settings.currency_symbol,
        }
