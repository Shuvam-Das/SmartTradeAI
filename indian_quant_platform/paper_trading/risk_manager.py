"""Pre-Trade and Real-Time Risk Management System.

Enforces institutional safety constraints:
1. Maximum risk per trade (default 1.0% of portfolio equity).
2. Maximum concurrent positions (default 5).
3. Daily simulated drawdown circuit breaker (default 2.5% loss halts new entries).
4. Maximum portfolio exposure (default 100% equity).
5. ATR-based volatility position sizing.
6. Extreme volatility and illiquidity guards.
7. Duplicate order and duplicate signal suppression.
8. Persistent audit trail for all risk events.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from indian_quant_platform.config.settings import SECTOR_MAP, settings
from indian_quant_platform.data.database import DatabaseManager, get_db
from indian_quant_platform.data.models import OrderSide, SignalType, TradeSignal
from indian_quant_platform.paper_trading.portfolio import VirtualPortfolioManager

logger = logging.getLogger(__name__)


@dataclass
class RiskCheckResult:
    """Outcome of pre-trade risk evaluation."""
    is_approved: bool
    rejection_reason: Optional[str] = None
    approved_quantity: int = 0
    estimated_risk_amount: float = 0.0
    risk_notes: List[str] = None


class RiskManager:
    """Institutional risk engine evaluating all orders and portfolio limits."""

    def __init__(
        self,
        portfolio: VirtualPortfolioManager,
        db: Optional[DatabaseManager] = None,
    ) -> None:
        self.portfolio = portfolio
        self.db = db or get_db()
        self.cfg = settings.risk
        self.pending_orders_symbols: set = set()

    def record_risk_event(
        self,
        event_type: str,
        severity: str,
        symbol: Optional[str],
        details: Dict[str, Any],
    ) -> None:
        """Persists risk breaches and alerts to database."""
        try:
            query = """
            INSERT INTO risk_events (timestamp, event_type, severity, symbol, details_json, resolved)
            VALUES (?, ?, ?, ?, ?, 0);
            """
            now_iso = datetime.now().isoformat()
            with self.db.transaction() as cur:
                cur.execute(query, (now_iso, event_type, severity, symbol, json.dumps(details)))
        except Exception as e:
            logger.error(f"Failed to record risk event: {e}")

    def evaluate_signal_pre_trade(
        self,
        signal: TradeSignal,
        atr: float,
    ) -> RiskCheckResult:
        """Executes mandatory pre-trade checks before simulated execution."""
        notes: List[str] = []

        # 0. Check NO_TRADE signals
        if signal.signal_type == SignalType.NO_TRADE:
            return RiskCheckResult(False, "Signal type is NO_TRADE", 0, 0.0, ["Signal is NO_TRADE"])

        eq = self.portfolio.total_equity

        # 1. Daily Simulated Drawdown Circuit Breaker
        daily_dd = self.portfolio.daily_drawdown_pct
        if daily_dd >= self.cfg.daily_drawdown_limit_pct:
            msg = (
                f"Daily Drawdown Circuit Breaker Active: Today's loss is {daily_dd:.2f}% "
                f"(limit: {self.cfg.daily_drawdown_limit_pct:.2f}%). All new entries halted."
            )
            self.record_risk_event("DAILY_DRAWDOWN_BREACH", "CRITICAL", signal.symbol, {"daily_dd": daily_dd})
            return RiskCheckResult(False, msg, 0, 0.0, [msg])

        # 2. Maximum Concurrent Positions Check
        current_positions = len(self.portfolio.positions)
        if current_positions >= self.cfg.max_open_positions:
            msg = f"Maximum positions limit reached ({current_positions}/{self.cfg.max_open_positions})."
            self.record_risk_event("MAX_POSITIONS_REACHED", "WARNING", signal.symbol, {"open_count": current_positions})
            return RiskCheckResult(False, msg, 0, 0.0, [msg])

        # 2b. Cash-Equity Delivery Short-Selling Guard
        if signal.signal_type == SignalType.SELL and not self.cfg.allow_delivery_short:
            msg = f"Delivery Short Blocked: Overnight shorting disabled for {signal.symbol}; treat SELL as exit/avoid-entry."
            self.record_risk_event("DELIVERY_SHORT_BLOCKED", "INFO", signal.symbol, {"signal": "SELL"})
            return RiskCheckResult(False, msg, 0, 0.0, [msg])

        # 2c. Sector Concentration Limit
        target_sector = SECTOR_MAP.get(signal.symbol, "OTHER")
        if target_sector != "OTHER":
            sector_count = sum(
                1 for sym in self.portfolio.positions.keys()
                if SECTOR_MAP.get(sym, "OTHER") == target_sector
            )
            if sector_count >= self.cfg.max_positions_per_sector:
                msg = f"Sector Concentration Limit: Already holding {sector_count}/{self.cfg.max_positions_per_sector} positions in {target_sector}."
                self.record_risk_event("SECTOR_CONCENTRATION_LIMIT", "WARNING", signal.symbol, {"sector": target_sector, "count": sector_count})
                return RiskCheckResult(False, msg, 0, 0.0, [msg])

        # 3. Duplicate Position / Order Check
        if signal.symbol in self.portfolio.positions:
            msg = f"Duplicate Position Suppression: Open position already exists for {signal.symbol}."
            return RiskCheckResult(False, msg, 0, 0.0, [msg])

        if signal.symbol in self.pending_orders_symbols:
            msg = f"Duplicate Order Suppression: Pending order already queued for {signal.symbol}."
            return RiskCheckResult(False, msg, 0, 0.0, [msg])

        # 4. Volatility / ATR Sanity Check
        price = signal.current_price
        if price <= 0:
            return RiskCheckResult(False, "Invalid current price <= 0", 0, 0.0)

        atr_pct = (atr / price) * 100.0
        if atr_pct > 6.0:  # Extreme volatility or flash crash condition
            msg = f"Extreme Volatility: ATR is {atr_pct:.2f}% of price (> 6.0%). Order blocked for capital protection."
            self.record_risk_event("EXTREME_VOLATILITY_GUARD", "WARNING", signal.symbol, {"atr_pct": atr_pct})
            return RiskCheckResult(False, msg, 0, 0.0, [msg])

        # 5. Position Sizing: Risk Budgeting
        # Risk amount = 1.0% of portfolio equity
        tot_dd_now = self.portfolio.total_drawdown_pct
        eff_risk_pct = (self.cfg.max_risk_per_trade_pct * 0.5) if tot_dd_now >= 5.0 else self.cfg.max_risk_per_trade_pct
        if tot_dd_now >= 5.0:
            notes.append(f"Drawdown Risk Step-Down Active ({tot_dd_now:.1f}% DD >= 5.0%): risk halved to {eff_risk_pct:.2f}%.")
        risk_budget = eq * (eff_risk_pct / 100.0)
        stop_dist = abs(price - signal.suggested_stop_loss)
        min_stop_dist = price * 0.005  # Minimum 0.5% buffer

        effective_stop_dist = max(stop_dist, min_stop_dist)
        calculated_quantity = int(risk_budget / effective_stop_dist)

        # 6. Available Cash & Portfolio Exposure Cap
        available_cash = self.portfolio.cash_balance
        max_shares_by_cash = int(available_cash / price)

        # Max exposure constraint
        remaining_exposure = (eq * (self.cfg.max_portfolio_exposure_pct / 100.0)) - self.portfolio.margin_utilized
        max_shares_by_exposure = int(remaining_exposure / price) if remaining_exposure > 0 else 0

        final_quantity = min(calculated_quantity, max_shares_by_cash, max_shares_by_exposure)

        if final_quantity < 1:
            msg = (
                f"Insufficient capital or exposure room: Risk budgeted {calculated_quantity} shares, "
                f"cash allows {max_shares_by_cash}, exposure cap allows {max_shares_by_exposure}."
            )
            return RiskCheckResult(False, msg, 0, 0.0, [msg])

        actual_risk = final_quantity * effective_stop_dist
        notes.append(f"Approved quantity: {final_quantity} shares (Risk: ₹{actual_risk:.2f} / {self.cfg.max_risk_per_trade_pct}% limit).")
        notes.append(f"Stop-Loss: ₹{signal.suggested_stop_loss:.2f} ({effective_stop_dist:.2f} pts), Target: ₹{signal.suggested_target:.2f}.")

        # 7. Check Trailing Maximum Drawdown Alert
        tot_dd = self.portfolio.total_drawdown_pct
        if tot_dd >= self.cfg.trailing_max_drawdown_alert_pct:
            notes.append(f"WARNING: Cumulative portfolio drawdown alert ({tot_dd:.1f}% >= {self.cfg.trailing_max_drawdown_alert_pct}%).")
            self.record_risk_event("CUMULATIVE_DRAWDOWN_ALERT", "WARNING", None, {"tot_dd": tot_dd})

        return RiskCheckResult(
            is_approved=True,
            rejection_reason=None,
            approved_quantity=final_quantity,
            estimated_risk_amount=round(actual_risk, 2),
            risk_notes=notes,
        )

    def get_risk_dashboard_data(self) -> Dict[str, Any]:
        """Provides status and warnings for the risk management dashboard."""
        query = """
        SELECT id, timestamp, event_type, severity, symbol, details_json, resolved
        FROM risk_events
        ORDER BY timestamp DESC
        LIMIT 20;
        """
        recent_events = self.db.fetch_all(query)
        daily_dd = self.portfolio.daily_drawdown_pct
        tot_dd = self.portfolio.total_drawdown_pct

        is_circuit_breaker_active = daily_dd >= self.cfg.daily_drawdown_limit_pct

        return {
            "daily_drawdown_pct": round(daily_dd, 2),
            "daily_drawdown_limit_pct": self.cfg.daily_drawdown_limit_pct,
            "is_circuit_breaker_active": is_circuit_breaker_active,
            "total_drawdown_pct": round(tot_dd, 2),
            "trailing_drawdown_alert_pct": self.cfg.trailing_max_drawdown_alert_pct,
            "open_positions": len(self.portfolio.positions),
            "max_open_positions": self.cfg.max_open_positions,
            "portfolio_exposure_pct": round(self.portfolio.exposure_pct, 1),
            "max_exposure_pct": self.cfg.max_portfolio_exposure_pct,
            "risk_per_trade_pct": self.cfg.max_risk_per_trade_pct,
            "recent_risk_events": recent_events,
        }
