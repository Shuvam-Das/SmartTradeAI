"""Background Job Scheduler and Market Session Orchestrator.

Handles:
- Periodic market analysis intervals (5-minute, 15-minute, 1-day)
- NSE market-hours and trading holiday awareness
- Re-entrancy prevention and duplicate job avoidance
- Safe recovery across restarts
- Continuous mark-to-market and stop/target evaluation
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

from indian_quant_platform.alerts.notifier import AlertManager, AlertSeverity
from indian_quant_platform.config.nse_calendar import get_current_ist_time, is_market_open, is_trading_day, get_market_session_status
from indian_quant_platform.config.settings import settings
from indian_quant_platform.data.market_engine import MarketDataEngine
from indian_quant_platform.data.models import SignalType
from indian_quant_platform.paper_trading.execution_engine import PaperExecutionEngine
from indian_quant_platform.scanner.stock_scanner import StockScanner

logger = logging.getLogger(__name__)


class QuantScheduler:
    """Thread-safe background runner orchestrating market data sync, scans, and paper execution."""

    def __init__(
        self,
        market_engine: Optional[MarketDataEngine] = None,
        scanner: Optional[StockScanner] = None,
        execution_engine: Optional[PaperExecutionEngine] = None,
        alert_manager: Optional[AlertManager] = None,
    ) -> None:
        self.market_engine = market_engine or MarketDataEngine()
        self.scanner = scanner or StockScanner(market_engine=self.market_engine)
        self.execution_engine = execution_engine or PaperExecutionEngine()
        self.alert_manager = alert_manager or AlertManager()

        self.interval_seconds = max(30, settings.scheduler_interval_minutes * 60)
        self.only_market_hours = settings.only_market_hours

        self._thread: Optional[threading.Thread] = None
        self._is_running = False
        self._lock = threading.Lock()
        self.last_run_time: Optional[datetime] = None
        self.last_run_status: str = "IDLE"
        self.run_count = 0
        self._last_morning_brief_date = None
        self._last_eod_backup_date = None

    def start(self) -> None:
        """Starts background worker thread."""
        with self._lock:
            if self._is_running:
                logger.warning("Scheduler is already running.")
                return
            self._is_running = True
            self._thread = threading.Thread(target=self._run_loop, daemon=True, name="QuantSchedulerThread")
            self._thread.start()
            logger.info("Quant background scheduler started.")
            self.alert_manager.notify(
                "Scheduler Started",
                f"Automated background scan scheduled every {self.interval_seconds // 60} minutes.",
                AlertSeverity.INFO,
                "SYSTEM",
            )

    def stop(self) -> None:
        """Stops background worker thread."""
        with self._lock:
            if not self._is_running:
                return
            self._is_running = False
            logger.info("Quant background scheduler stopping.")

    def run_cycle_now(self) -> Dict[str, Any]:
        """Manually triggers a single complete market analysis and execution cycle."""
        if not self._lock.acquire(blocking=False):
            return {"status": "SKIPPED", "reason": "Another analysis cycle is currently running"}

        try:
            return self._execute_cycle()
        finally:
            self._lock.release()

    def _execute_cycle(self) -> Dict[str, Any]:
        """Core analysis pipeline execution."""
        self.run_count += 1
        now = datetime.now()
        self.last_run_time = now
        session = get_market_session_status()

        # 09:00-09:14 IST Morning Briefing & 15:35+ IST EOD Backup/Digest
        ist_now = get_current_ist_time()
        today_d = ist_now.date()
        if is_trading_day(today_d):
            if ist_now.hour == 9 and ist_now.minute < 15 and self._last_morning_brief_date != today_d:
                from indian_quant_platform.scheduler.assistant_routines import generate_morning_briefing
                brief = generate_morning_briefing(self.market_engine, self.scanner)
                self._last_morning_brief_date = today_d
                self.alert_manager.notify(
                    "Morning Briefing Ready",
                    f"Scanned {brief['stocks_scanned']} stocks | {len(brief['top_picks'])} top setups | {brief['vix_risk_profile']['note']}",
                    AlertSeverity.INFO,
                    "SYSTEM",
                    desktop_toast=True,
                )
            elif (ist_now.hour > 15 or (ist_now.hour == 15 and ist_now.minute >= 35)) and self._last_eod_backup_date != today_d:
                from indian_quant_platform.scheduler.assistant_routines import backup_database, generate_eod_digest
                backup_database()
                digest = generate_eod_digest(self.execution_engine.db)
                self._last_eod_backup_date = today_d
                self.alert_manager.notify(
                    "EOD Digest & DB Backup Complete",
                    f"Signals today: {digest['signals_count']} | Journal P&L: ₹{digest['journal_realized_pnl_inr']:.2f}",
                    AlertSeverity.INFO,
                    "SYSTEM",
                    desktop_toast=True,
                )

        # Check market hours condition if enabled
        if self.only_market_hours and not session["is_open"]:
            self.last_run_status = f"SKIPPED_MARKET_CLOSED ({session['session']})"
            logger.info(f"Scheduled cycle skipped: Market is {session['session']}.")
            return {
                "status": self.last_run_status,
                "timestamp": now.isoformat(),
                "session": session,
            }

        self.last_run_status = "RUNNING"
        logger.info(f"Starting analysis cycle #{self.run_count} across {len(settings.watchlist)} stocks...")

        # 1. Update prices & check SL/TP on all open positions
        price_map: Dict[str, float] = {}
        for sym in list(self.execution_engine.portfolio.positions.keys()):
            quote = self.market_engine.get_latest_quote(sym)
            if quote:
                price = quote["price"]
                price_map[sym] = price
                # Tighten trailing stop-loss if position moved favorably
                new_sl = self.execution_engine.update_trailing_stop(sym, price)
                if new_sl is not None:
                    self.alert_manager.notify(
                        f"Trailing Stop Updated: {sym}",
                        f"Stop-loss trailed to ₹{new_sl:.2f} to lock in gains (LTP: ₹{price:.2f}).",
                        AlertSeverity.INFO,
                        "TRADE",
                    )
                # Check stop-loss / target
                exit_order = self.execution_engine.check_position_stops_and_targets(sym, price)
                if exit_order:
                    self.alert_manager.notify(
                        f"Position Closed: {sym}",
                        f"Order filled at ₹{price:.2f} ({exit_order.order_type.value})",
                        AlertSeverity.WARNING,
                        "TRADE",
                    )

        if price_map:
            self.execution_engine.portfolio.update_prices(price_map)

        # 2. Run Scanner across watchlist
        scan_results = self.scanner.scan_universe(settings.watchlist, timeframe=settings.scan_timeframe)
        candidates_found = 0
        executed_orders = 0

        for r in scan_results:
            if r.candidate_signal in (SignalType.BUY, SignalType.SELL):
                candidates_found += 1
                from indian_quant_platform.data.models import TradeSignal
                sig = TradeSignal(
                    symbol=r.symbol,
                    strategy_name="regime_based",
                    timestamp=r.timestamp,
                    signal_type=r.candidate_signal,
                    confidence_score=r.composite_score,
                    current_price=r.current_price,
                    suggested_entry=r.suggested_entry,
                    suggested_stop_loss=r.suggested_stop_loss,
                    suggested_target=r.suggested_target,
                    reason=r.explanation,
                    market_regime=r.regime,
                )

                # Emit immediate BUY/SELL signal indication alert (dashboard + Windows toast)
                self.alert_manager.notify(
                    f"Signal Indication: {r.candidate_signal.value} {r.symbol}",
                    f"Entry ₹{r.suggested_entry:.2f} | SL ₹{r.suggested_stop_loss:.2f} | Target ₹{r.suggested_target:.2f} (Score: {r.composite_score:.1f}/100)",
                    AlertSeverity.INFO,
                    "SIGNAL",
                    desktop_toast=True,
                    dedup_key=f"SIGNAL:{r.symbol}:{r.candidate_signal.value}",
                )

                # Process through risk manager into simulated paper order
                order = self.execution_engine.process_signal(sig, atr=r.atr14)
                if order and order.status.value == "FILLED":
                    executed_orders += 1
                    self.alert_manager.notify(
                        f"Paper Trade Executed: {order.side.value} {order.symbol}",
                        f"{order.filled_quantity} shares @ ₹{order.filled_price:.2f} (SL: ₹{sig.suggested_stop_loss:.2f})",
                        AlertSeverity.SUCCESS,
                        "TRADE",
                        desktop_toast=True,
                    )

        # 3. Monitor synced Zerodha positions for short-term Profit-Booking / Stop alerts (Read-Only)
        kite = self.market_engine.adapters.get("kite")
        if kite is not None and kite.is_configured():
            for zp in kite.fetch_positions():
                qty = int(zp.get("quantity", 0))
                if qty == 0:
                    continue
                sym_z = str(zp.get("tradingsymbol", ""))
                exch_z = str(zp.get("exchange", "NSE"))
                avg_p = float(zp.get("average_price", 0.0))
                ltp_p = float(zp.get("last_price", 0.0))
                if avg_p > 0 and ltp_p > 0:
                    move_pct = ((ltp_p - avg_p) / avg_p) * 100.0 * (1 if qty > 0 else -1)
                    if move_pct >= 1.5:
                        self.alert_manager.notify(
                            f"Profit-Book Indication: {exch_z}:{sym_z}",
                            f"Up +{move_pct:.2f}% (Avg ₹{avg_p:.2f} -> LTP ₹{ltp_p:.2f}). Consider booking profit or trailing SL.",
                            AlertSeverity.SUCCESS,
                            "TRADE",
                            desktop_toast=True,
                            dedup_key=f"PROFIT:{sym_z}",
                        )
                    elif move_pct <= -1.0:
                        self.alert_manager.notify(
                            f"Stop-Loss Alert: {exch_z}:{sym_z}",
                            f"Down {move_pct:.2f}% (Avg ₹{avg_p:.2f} -> LTP ₹{ltp_p:.2f}). Review exit risk.",
                            AlertSeverity.WARNING,
                            "RISK",
                            desktop_toast=True,
                            dedup_key=f"RISK:{sym_z}",
                        )

            for zh in kite.fetch_holdings():
                qty_h = int(zh.get("quantity", 0))
                if qty_h <= 0:
                    continue
                sym_h = str(zh.get("tradingsymbol", ""))
                exch_h = str(zh.get("exchange", "NSE"))
                avg_h = float(zh.get("average_price", 0.0))
                ltp_h = float(zh.get("last_price", 0.0))
                if avg_h > 0 and ltp_h > 0:
                    move_h = ((ltp_h - avg_h) / avg_h) * 100.0
                    if move_h >= 5.0:
                        self.alert_manager.notify(
                            f"Long-Term Profit-Book: {exch_h}:{sym_h}",
                            f"Holding up +{move_h:.2f}% (Avg ₹{avg_h:.2f} -> LTP ₹{ltp_h:.2f}). Consider partial profit booking.",
                            AlertSeverity.SUCCESS,
                            "TRADE",
                            desktop_toast=True,
                        )
                    elif move_h <= -3.0:
                        self.alert_manager.notify(
                            f"Long-Term Holding Alert: {exch_h}:{sym_h}",
                            f"Holding down {move_h:.2f}% (Avg ₹{avg_h:.2f} -> LTP ₹{ltp_h:.2f}). Review stop/exit.",
                            AlertSeverity.WARNING,
                            "RISK",
                            desktop_toast=True,
                        )

        self.last_run_status = "COMPLETED"
        summary = {
            "status": "COMPLETED",
            "cycle_number": self.run_count,
            "timestamp": now.isoformat(),
            "stocks_scanned": len(scan_results),
            "candidates_found": candidates_found,
            "executed_orders": executed_orders,
            "open_positions": len(self.execution_engine.portfolio.positions),
            "total_equity": self.execution_engine.portfolio.total_equity,
        }
        logger.info(f"Analysis cycle #{self.run_count} completed: {summary}")
        return summary

    def _run_loop(self) -> None:
        """Continuous execution loop."""
        while self._is_running:
            try:
                self.run_cycle_now()
            except Exception as e:
                self.last_run_status = f"ERROR: {str(e)}"
                logger.error(f"Error in scheduler execution cycle: {e}", exc_info=True)
                self.alert_manager.notify("Scheduler Error", str(e), AlertSeverity.DANGER, "SYSTEM")

            # Sleep in 1-second chunks to respond quickly to stop signals
            for _ in range(self.interval_seconds):
                if not self._is_running:
                    break
                time.sleep(1)

    def get_status(self) -> Dict[str, Any]:
        """Returns scheduler state for dashboard."""
        return {
            "is_running": self._is_running,
            "interval_seconds": self.interval_seconds,
            "interval_minutes": self.interval_seconds // 60,
            "only_market_hours": self.only_market_hours,
            "last_run_time": self.last_run_time.strftime("%Y-%m-%d %H:%M:%S") if self.last_run_time else None,
            "last_run_status": self.last_run_status,
            "run_count": self.run_count,
            "market_session": get_market_session_status(),
        }
