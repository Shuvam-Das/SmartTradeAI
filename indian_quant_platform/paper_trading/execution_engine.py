"""Paper-Trading Execution Engine.

Simulates autonomous order routing, fill execution with Indian regulatory taxes
and slippage, position lifecycle management, automated stop-loss/target triggers,
and manual pause/resume/emergency-stop controls.

SAFETY GUARANTEE:
All orders are strictly simulated within virtual memory and local database.
Zero live-broker connectivity or real-money execution exists in this codebase.
"""

from __future__ import annotations

import enum
import logging
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from indian_quant_platform.config.settings import settings
from indian_quant_platform.data.database import DatabaseManager, get_db
from indian_quant_platform.data.models import (
    OrderSide,
    OrderStatus,
    OrderType,
    SignalType,
    TradeSignal,
    VirtualOrder,
    VirtualPosition,
)
from indian_quant_platform.paper_trading.brokerage import IndianBrokerageCalculator
from indian_quant_platform.paper_trading.portfolio import VirtualPortfolioManager
from indian_quant_platform.paper_trading.risk_manager import RiskManager

logger = logging.getLogger(__name__)


class EngineState(str, enum.Enum):
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    EMERGENCY_STOPPED = "EMERGENCY_STOPPED"


class PaperExecutionEngine:
    """Coordinates signal ingestion, risk filtering, order creation, and simulated execution."""

    def __init__(
        self,
        portfolio: Optional[VirtualPortfolioManager] = None,
        risk_manager: Optional[RiskManager] = None,
        db: Optional[DatabaseManager] = None,
    ) -> None:
        self.db = db or get_db()
        self.portfolio = portfolio or VirtualPortfolioManager(db=self.db)
        self.risk_manager = risk_manager or RiskManager(portfolio=self.portfolio, db=self.db)
        self.fee_calculator = IndianBrokerageCalculator(is_intraday=False)
        self.state = EngineState.RUNNING
        self._execution_history: List[VirtualOrder] = []

    def set_state(self, new_state: EngineState) -> None:
        """Updates operational state (RUNNING, PAUSED, EMERGENCY_STOPPED)."""
        old_state = self.state
        self.state = new_state
        logger.info(f"Execution Engine state changed from {old_state.value} to {new_state.value}")
        self.db.log_system_event(
            "INFO",
            "PaperExecutionEngine",
            f"Engine state changed: {old_state.value} -> {new_state.value}",
        )

    def emergency_stop(self) -> Dict[str, Any]:
        """Liquidates all open simulated positions immediately and enters EMERGENCY_STOPPED state."""
        self.set_state(EngineState.EMERGENCY_STOPPED)
        closed_positions: List[str] = []
        
        # Liquidate each open position at current price
        symbols = list(self.portfolio.positions.keys())
        for sym in symbols:
            pos = self.portfolio.positions.get(sym)
            if pos:
                exit_price = pos.current_price
                fees = self.fee_calculator.calculate_fees(
                    exit_price,
                    pos.quantity,
                    OrderSide.SELL if pos.side == OrderSide.BUY else OrderSide.BUY,
                )
                self.portfolio.close_position(sym, exit_price, fees.total_cost)
                closed_positions.append(sym)

        msg = f"EMERGENCY STOP TRIGGERED: Liquidated {len(closed_positions)} positions: {closed_positions}."
        self.risk_manager.record_risk_event(
            "EMERGENCY_STOP_EXECUTED",
            "CRITICAL",
            None,
            {"closed_symbols": closed_positions},
        )
        return {"status": "EMERGENCY_STOPPED", "liquidated_positions": closed_positions, "message": msg}

    def process_signal(self, signal: TradeSignal, atr: float) -> Optional[VirtualOrder]:
        """Ingests a trade signal, runs risk checks, and executes simulated paper trade."""
        if self.state != EngineState.RUNNING:
            logger.info(f"Signal for {signal.symbol} rejected: Engine is in {self.state.value} state.")
            return None

        if signal.signal_type == SignalType.NO_TRADE:
            return None

        # 1. Run Pre-Trade Risk Evaluation
        risk_res = self.risk_manager.evaluate_signal_pre_trade(signal, atr)
        if not risk_res.is_approved:
            # Audit rejected order
            order_id = str(uuid.uuid4())
            rejected_order = VirtualOrder(
                id=order_id,
                symbol=signal.symbol,
                side=OrderSide.BUY if signal.signal_type == SignalType.BUY else OrderSide.SELL,
                order_type=OrderType.MARKET,
                quantity=0,
                requested_price=signal.current_price,
                status=OrderStatus.REJECTED,
                rejection_reason=risk_res.rejection_reason,
                created_at=datetime.now(),
            )
            self._save_order_to_db(rejected_order)
            logger.info(f"Order for {signal.symbol} rejected by risk manager: {risk_res.rejection_reason}")
            return rejected_order

        # 2. Construct Virtual Order
        side = OrderSide.BUY if signal.signal_type == SignalType.BUY else OrderSide.SELL
        qty = risk_res.approved_quantity
        order_id = str(uuid.uuid4())
        req_price = signal.current_price

        # Model Execution Slippage
        slip_pct = settings.risk.slippage_pct
        if side == OrderSide.BUY:
            fill_price = round(req_price * (1.0 + slip_pct), 2)
            slip_amount = round(fill_price - req_price, 2)
        else:
            fill_price = round(req_price * (1.0 - slip_pct), 2)
            slip_amount = round(req_price - fill_price, 2)

        # 3. Calculate Indian Regulatory Fees
        fee_breakdown = self.fee_calculator.calculate_fees(fill_price, qty, side, slippage_pct=0.0)
        total_commission = fee_breakdown.total_cost

        now = datetime.now()
        order = VirtualOrder(
            id=order_id,
            symbol=signal.symbol,
            side=side,
            order_type=OrderType.MARKET,
            quantity=qty,
            requested_price=req_price,
            status=OrderStatus.FILLED,
            filled_price=fill_price,
            filled_quantity=qty,
            commission=total_commission,
            slippage=slip_amount * qty,
            created_at=now,
            filled_at=now,
        )

        # 4. Open position in portfolio
        self.portfolio.open_position(
            symbol=signal.symbol,
            side=side,
            quantity=qty,
            fill_price=fill_price,
            stop_loss=signal.suggested_stop_loss,
            target_price=signal.suggested_target,
            commission=total_commission,
        )

        self._save_order_to_db(order)
        self._execution_history.append(order)
        logger.info(
            f"Simulated Paper Execution: {side.value} {qty} {signal.symbol} @ ₹{fill_price:.2f} "
            f"(Fees: ₹{total_commission:.2f}, SL: ₹{signal.suggested_stop_loss:.2f}, Target: ₹{signal.suggested_target:.2f})"
        )
        return order

    def update_trailing_stop(self, symbol: str, current_price: float, trail_pct: float = 0.015) -> Optional[float]:
        """Tightens stop-loss to lock in favorable price movement without widening risk."""
        pos = self.portfolio.positions.get(symbol)
        if not pos or current_price <= 0:
            return None

        updated_sl = None
        if pos.side == OrderSide.BUY and current_price > pos.average_price:
            candidate_sl = round(current_price * (1.0 - trail_pct), 2)
            if candidate_sl > pos.stop_loss:
                pos.stop_loss = candidate_sl
                pos.updated_at = datetime.now()
                self.portfolio._save_position_to_db(pos)
                updated_sl = candidate_sl
        elif pos.side == OrderSide.SELL and current_price < pos.average_price:
            candidate_sl = round(current_price * (1.0 + trail_pct), 2)
            if candidate_sl < pos.stop_loss:
                pos.stop_loss = candidate_sl
                pos.updated_at = datetime.now()
                self.portfolio._save_position_to_db(pos)
                updated_sl = candidate_sl

        if updated_sl is not None:
            logger.info(f"Trailing Stop-Loss updated for {symbol} -> ₹{updated_sl:.2f}")
        return updated_sl

    def check_position_stops_and_targets(self, symbol: str, current_price: float) -> Optional[VirtualOrder]:
        """Monitors active simulated positions against Stop-Loss and Take-Profit bounds."""
        pos = self.portfolio.positions.get(symbol)
        if not pos:
            return None

        is_hit = False
        exit_reason = ""
        if pos.side == OrderSide.BUY:
            if current_price <= pos.stop_loss:
                is_hit = True
                exit_reason = f"Stop-Loss hit at ₹{current_price:.2f} (SL: ₹{pos.stop_loss:.2f})"
            elif current_price >= pos.target_price:
                is_hit = True
                exit_reason = f"Take-Profit hit at ₹{current_price:.2f} (Target: ₹{pos.target_price:.2f})"
        elif pos.side == OrderSide.SELL:
            if current_price >= pos.stop_loss:
                is_hit = True
                exit_reason = f"Stop-Loss hit at ₹{current_price:.2f} (SL: ₹{pos.stop_loss:.2f})"
            elif current_price <= pos.target_price:
                is_hit = True
                exit_reason = f"Take-Profit hit at ₹{current_price:.2f} (Target: ₹{pos.target_price:.2f})"

        if is_hit:
            exit_side = OrderSide.SELL if pos.side == OrderSide.BUY else OrderSide.BUY
            fees = self.fee_calculator.calculate_fees(current_price, pos.quantity, exit_side)
            closed_pos = self.portfolio.close_position(symbol, current_price, fees.total_cost)

            order_id = str(uuid.uuid4())
            now = datetime.now()
            exit_order = VirtualOrder(
                id=order_id,
                symbol=symbol,
                side=exit_side,
                order_type=OrderType.STOP_LOSS,
                quantity=pos.quantity,
                requested_price=current_price,
                status=OrderStatus.FILLED,
                filled_price=current_price,
                filled_quantity=pos.quantity,
                commission=fees.total_cost,
                slippage=0.0,
                created_at=now,
                filled_at=now,
            )
            self._save_order_to_db(exit_order)
            self._execution_history.append(exit_order)
            logger.info(f"Position exit triggered for {symbol}: {exit_reason} (Net Realized PnL: ₹{closed_pos.realized_pnl:.2f})")
            return exit_order

        return None

    def _save_order_to_db(self, order: VirtualOrder) -> None:
        query = """
        INSERT INTO virtual_orders (
            id, symbol, side, order_type, quantity, requested_price, stop_price,
            status, filled_price, filled_quantity, commission, slippage, rejection_reason,
            created_at, filled_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """
        with self.db.transaction() as cur:
            cur.execute(
                query,
                (
                    order.id,
                    order.symbol,
                    order.side.value,
                    order.order_type.value,
                    order.quantity,
                    order.requested_price,
                    order.stop_price,
                    order.status.value,
                    order.filled_price,
                    order.filled_quantity,
                    order.commission,
                    order.slippage,
                    order.rejection_reason,
                    order.created_at.isoformat(),
                    order.filled_at.isoformat() if order.filled_at else None,
                ),
            )

    def get_recent_orders(self, limit: int = 50) -> List[Dict[str, Any]]:
        query = """
        SELECT id, symbol, side, order_type, quantity, requested_price, status,
               filled_price, filled_quantity, commission, slippage, rejection_reason,
               created_at, filled_at
        FROM virtual_orders
        ORDER BY created_at DESC
        LIMIT ?;
        """
        return self.db.fetch_all(query, (limit,))
