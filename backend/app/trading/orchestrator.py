"""
Autonomous Trading Orchestrator
Runs the complete trading loop: scan → decide → risk-check → execute → monitor → report.
Integrated with APScheduler for market-hours automation.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from backend.app.core.config import settings
from backend.app.core.logger import get_logger
from backend.app.agents.rag_agent import TradingDecision, trading_agent
from backend.app.services.zerodha_service import zerodha_service
from backend.app.core.metrics import (
    METRIC_PORTFOLIO_VALUE,
    METRIC_AGENT_CONFIDENCE,
    METRIC_TRADE_COUNT,
)
from backend.app.agents.reflection import reflection_agent
from backend.app.trading.risk_manager import RiskManager
from backend.app.notifier import notifier
from backend.app.db.crud import save_order, save_signal, save_trade
from backend.app.services.portfolio_manager import portfolio_manager

logger = get_logger("orchestrator")


class TradingOrchestrator:
    """
    Fully autonomous trading orchestrator.
    Controls the entire trading lifecycle:
    Morning plan → Market scan → Order execution → Position monitoring
    → Profit booking → EOD report → Strategy optimization.
    """

    def __init__(self):
        self.risk_manager = RiskManager()
        self._is_running: bool = False
        self._is_paused: bool = False
        self._daily_pnl: float = 0.0
        self._orders_today: List[Dict] = []
        self._last_scan_time: Optional[datetime] = None
        self._consecutive_failures: int = 0
        self._global_bias: str = "NEUTRAL"
        self.status_messages: List[str] = []
        self._starting_capital: float = 100000.0
        # Symbol cooldown: tracks last loss-exit time per symbol to prevent re-entry
        self._symbol_cooldown: Dict[str, datetime] = {}
        self._COOLDOWN_MINUTES: int = 30  # 30-min cooldown after stop-loss

    # ──────────────────────────────────────────────────────────
    #  Control API (called by /api/control endpoints)
    # ──────────────────────────────────────────────────────────

    async def start(self):
        """Start autonomous trading."""
        if self._is_running:
            return {"status": "already_running"}
        self._is_running = True
        self._is_paused = False
        logger.info("🟢 Trading orchestrator STARTED")
        self._log("Trading system started")
        return {"status": "started", "paper_trading": settings.PAPER_TRADING}

    async def pause(self):
        """Pause new orders (keep monitoring open positions)."""
        self._is_paused = True
        logger.info("⏸️ Trading orchestrator PAUSED")
        self._log("Trading paused — monitoring open positions only")
        return {"status": "paused"}

    async def stop(self):
        """Stop trading and close all intraday (MIS) positions."""
        self._is_running = False
        self._is_paused = False
        logger.info("🔴 Trading orchestrator STOPPING")
        if zerodha_service.is_market_open:
            await self._close_all_mis_positions()
        self._log("Trading system stopped")
        return {"status": "stopped"}

    async def panic(self):
        """EMERGENCY: cancel all orders + close all positions immediately."""
        self._is_running = False
        self._is_paused = True
        logger.warning("🚨 PANIC MODE ACTIVATED")
        cancelled = zerodha_service.cancel_all_orders()
        exited = zerodha_service.exit_all_positions()
        msg = f"PANIC: Cancelled {len(cancelled)} orders, exited {len(exited)} positions"
        self._log(msg)
        return {"status": "panic", "cancelled": len(cancelled), "exited": len(exited)}

    async def get_status(self) -> Dict[str, Any]:
        # Build cooldown status: {symbol: minutes_remaining}
        cooldown_status = {}
        now = datetime.now()
        for sym, ts in list(self._symbol_cooldown.items()):
            remaining = self._COOLDOWN_MINUTES - (now - ts).total_seconds() / 60
            if remaining > 0:
                cooldown_status[sym] = round(remaining, 1)
            else:
                self._symbol_cooldown.pop(sym, None)  # cleanup expired

        return {
            "is_running": self._is_running,
            "is_paused": self._is_paused,
            "paper_trading": settings.PAPER_TRADING,
            "is_market_open": zerodha_service.is_market_open,
            "kite_connected": zerodha_service.is_token_valid(),
            "ticker_connected": zerodha_service.is_ticker_connected,
            "daily_pnl": round(self._daily_pnl, 2),
            "orders_today": len(self._orders_today),
            "last_scan": (self._last_scan_time.isoformat() if self._last_scan_time else None),
            "max_daily_loss_breached": self._is_daily_loss_limit_hit(),
            "trading_mode": await self._get_trading_mode(),
            "recent_logs": self.status_messages[-10:],
            "symbol_cooldowns": cooldown_status,
            "starting_capital": round(self._starting_capital, 2),
            "consecutive_failures": self._consecutive_failures,
        }

    async def _trigger_proactive_diagnosis(self, reason: str):
        """Triggers the AI Agent to analyze logs and explain the current failure."""
        try:
            explanation = await trading_agent.perform_auto_diagnosis(reason)
            await self._send_alert(f"🤖 *AI SELF-DIAGNOSIS*\n\n{explanation}", "warning")
        except Exception as dx_err:
            logger.error("Failed to run proactive diagnosis: %s", dx_err)

    async def _get_sector_exposure(self) -> Dict[str, float]:
        """Calculates current portfolio value percentage per sector."""
        from backend.app.db.models import AsyncSessionLocal, Position
        from sqlalchemy import select

        exposure = {}
        total_value = 0

        async with AsyncSessionLocal() as db:
            result = await db.execute(select(Position).where(Position.quantity != 0))
            positions = result.scalars().all()

            for pos in positions:
                val = abs(pos.quantity * pos.current_price)
                sector = pos.sector or "Unknown"
                exposure[sector] = exposure.get(sector, 0) + val
                total_value += val

        if total_value == 0:
            return {}

        # Convert to percentages
        return {s: (v / total_value) * 100 for s, v in exposure.items()}

    async def _execute_limit_chase_exit(
        self,
        symbol: str,
        exchange: str,
        side: str,
        quantity: int,
        product: str,
        tag: str = "CHASE_EXIT",
    ):
        """
        Smarter exit: Uses LIMIT orders and 'chases' the price to minimize slippage.
        Falls back to MARKET after 3 retries.
        """
        try:
            # 1. Get current LTP
            ltp_data = zerodha_service.get_ltp([f"{exchange}:{symbol}"])
            current_price = list(ltp_data.values())[0].get("last_price", 0)

            if not current_price:
                return zerodha_service.place_order(symbol, exchange, side, quantity, product, "MARKET", tag=tag)

            # 2. Place Initial Limit
            # For SELL, we want high (at bid/ltp). For BUY, we want low (at ask/ltp).
            order = zerodha_service.place_order(
                symbol=symbol,
                exchange=exchange,
                side=side,
                quantity=quantity,
                product=product,
                order_type="LIMIT",
                price=current_price,
                tag=tag,
            )
            order_id = order.get("order_id")
            if not order_id or order.get("status") == "PAPER":
                return order

            # 3. Chase Loop ( institucional grade execution )
            for attempt in range(3):
                await asyncio.sleep(5)  # Wait for fill

                # Check status
                history = zerodha_service.get_order_history(order_id)
                last_status = history[-1].get("status") if history else "UNKNOWN"

                if last_status == "COMPLETE":
                    logger.info(
                        "✅ Limit-Chase SUCCESS for %s on attempt %d",
                        symbol,
                        attempt + 1,
                    )
                    return order

                # Chase: Update to new LTP
                new_ltp_data = zerodha_service.get_ltp([f"{exchange}:{symbol}"])
                new_price = list(new_ltp_data.values())[0].get("last_price", 0)

                if new_price and abs(new_price - current_price) > 0.05:
                    zerodha_service.modify_order(order_id, price=new_price)
                    current_price = new_price
                    logger.info(
                        "🔄 Chase Order Updated: %s to ₹%.2f (Step %d)",
                        symbol,
                        new_price,
                        attempt + 1,
                    )

            # 4. Final Fallback: Market Exit
            logger.warning(
                "⚠️ Chase timed out for %s. Converting to MARKET for immediate exit.",
                symbol,
            )
            zerodha_service.modify_order(order_id, order_type="MARKET")
            return order

        except Exception as e:
            logger.error("Limit-Chase failed for %s: %s. Falling back to Market.", symbol, e)
            await self._trigger_proactive_diagnosis(f"Limit-Chase Exception for {symbol}: {str(e)}")
            return zerodha_service.place_order(symbol, exchange, side, quantity, product, "MARKET", tag=tag)

    # ──────────────────────────────────────────────────────────
    #  Scheduled Jobs (called by APScheduler)
    # ──────────────────────────────────────────────────────────

    async def pre_market_prep(self):
        """8:30 AM: Token refresh + validation + knowledge base update."""
        logger.info("[START] Pre-market preparation starting")
        self._log("Pre-market: refreshing Kite token and knowledge base")

        # 1. Refresh daily Zerodha token (CRITICAL: expires at 6 AM daily)
        if settings.ZERODHA_TOTP_SECRET:
            token = await zerodha_service.auto_login_totp()
            if token:
                self._log("[OK] Kite token refreshed automatically via TOTP")
            else:
                self._log("[WARN] TOTP login failed — manual login required")
                await self._send_alert(
                    "⚠️ *CRITICAL: Kite token refresh FAILED!*\n"
                    "Please login manually at kite.zerodha.com before market opens.",
                    "critical",
                )
        else:
            # No TOTP — validate existing token is still alive
            if not zerodha_service.is_token_valid():
                self._log("[WARN] Kite access token is INVALID or expired!")
                await self._send_alert(
                    "⚠️ *CRITICAL: Kite access token EXPIRED!*\n"
                    "Set ZERODHA_TOTP_SECRET in .env for auto-refresh, or login manually.",
                    "critical",
                )
            else:
                self._log("[OK] Kite access token is valid")

        # 2. Sync actual account capital from Zerodha for accurate risk sizing
        try:
            margins = zerodha_service.get_margins("equity")
            live_balance = float(margins.get("equity", {}).get("available", {}).get("live_balance", 100000))
            self._starting_capital = live_balance
            METRIC_PORTFOLIO_VALUE.set(live_balance)
            self._log(f"[OK] Capital synced: ₹{live_balance:,.2f}")
        except Exception as e:
            logger.warning("Failed to sync capital from Zerodha: %s", e)

        # 3. Clear symbol cooldowns from previous trading day
        self._symbol_cooldown.clear()

        # 4. Invalidate instrument RAM cache so fresh NFO chain is fetched today
        try:
            zerodha_service.invalidate_instrument_cache("NFO")
            zerodha_service.invalidate_instrument_cache("NSE")
            self._log("[OK] Instrument RAM cache cleared for new trading day")
        except Exception as e:
            logger.warning("Failed to clear instrument cache: %s", e)

        # 5. Refresh knowledge base
        from backend.app.agents.knowledge_base import knowledge_base

        await knowledge_base.refresh_daily()

    async def morning_scan(self):
        """9:15 AM: Market opens — full watchlist scan + intraday plan."""
        if not self._is_running or self._is_paused:
            return
        if self._is_daily_loss_limit_hit():
            self._log("[FAIL] Daily loss limit hit — no morning scan")
            return

        logger.info("[SCAN] Morning scan starting")
        self._log("[SCAN] Market open — starting morning analysis")

        # 0. Portfolio Rebalance Check
        try:
            await portfolio_manager.analyze_portfolio_holdings()
        except Exception as e:
            logger.warning(f"Portfolio check failed: {e}")

        try:
            # 1. Volatility Circuit Breaker Check
            try:
                indices = zerodha_service.get_nifty_indices()
                vix_data = indices.get("NSE:INDIA VIX", {})
                vix = float(vix_data.get("last_price", 0))
                if vix > 22.0:
                    logger.critical(
                        "🚨 CIRCUIT BREAKER: INDIA VIX at %.2f (>22). Skipping morning scan.",
                        vix,
                    )
                    await self.pause()
                    await self._send_alert(
                        f"🚨 CIRCUIT BREAKER TRIPPED! INDIA VIX is extremely high ({vix}). Morning scan aborted.",
                        "critical",
                    )
                    return
            except Exception as vix_err:
                logger.warning("Failed to check VIX for circuit breaker: %s", vix_err)

            # Generate day plan
            plan_data = await trading_agent.generate_intraday_plan()
            plan_text = plan_data.get("plan", "")
            self._log(f"[PLAN] Day plan: {plan_text[:200]}...")

            # Detect Global Bias for automated risk scaling
            if "BEARISH" in plan_text.upper():
                self._global_bias = "BEARISH"
                self._log("📉 Global Bias detected: BEARISH. Multi-factor risk scaling ACTIVE.")
            elif "BULLISH" in plan_text.upper():
                self._global_bias = "BULLISH"
                self._log("📈 Global Bias detected: BULLISH. High conviction enabled.")
            else:
                self._global_bias = "NEUTRAL"
                self._log("⚖️ Global Bias detected: NEUTRAL. Deploying Delta-Neutral Hedge.")
                await self._deploy_neutral_options_hedge()

            # Scan watchlist with Correlation context
            exposure = await self._get_sector_exposure()
            exposure_str = ", ".join([f"{s}: {v:.1f}%" for s, v in exposure.items()])

            # Scan watchlist with Correlation context (Batched to prevent AI rate limits)
            symbols = settings.watchlist_symbols
            decisions = []
            batch_size = 3

            for i in range(0, len(symbols), batch_size):
                batch_symbols = symbols[i : i + batch_size]
                logger.info("Morning scan batch: %s", batch_symbols)
                tasks = [trading_agent.analyze_symbol(sym, portfolio_context=exposure_str) for sym in batch_symbols]

                batch_results = await asyncio.gather(*tasks, return_exceptions=True)
                decisions.extend([d for d in batch_results if not isinstance(d, Exception)])

                if i + batch_size < len(symbols):
                    await asyncio.sleep(3.0)

            # Execute top signals
            executed = 0
            for decision in decisions:
                if not decision.is_tradeable:
                    continue
                if executed >= 3:  # Max 3 new positions at open
                    break
                success = await self._execute_decision(decision)
                if success:
                    executed += 1

            self._log(f"[OK] Morning: {executed} orders executed from {len(decisions)} signals")
            self._last_scan_time = datetime.now()
        except Exception as e:
            logger.error("Morning scan failed: %s", e)
            await self._trigger_proactive_diagnosis(f"Morning Scan Crash: {str(e)}")
            self._log(f"[FAIL] Morning scan error: {e}")

    async def position_monitor(self):
        """Every 5 min during market hours: monitor open positions."""
        if not self._is_running:
            return

        try:
            # 1. Volatility Circuit Breaker Check
            try:
                indices = zerodha_service.get_nifty_indices()
                vix_data = indices.get("NSE:INDIA VIX", {})
                vix = float(vix_data.get("last_price", 0))
                if vix > 22.0:
                    logger.critical(
                        "🚨 CIRCUIT BREAKER: INDIA VIX at %.2f (>22). Pausing trading.",
                        vix,
                    )
                    await self.pause()
                    await self._send_alert(
                        f"🚨 CIRCUIT BREAKER TRIPPED! INDIA VIX is extremely high ({vix}). Trading automatically paused to protect capital.",
                        "critical",
                    )
                    return
            except Exception as vix_err:
                logger.warning("Failed to check VIX for circuit breaker: %s", vix_err)

            positions_data = zerodha_service.get_positions()
            net_positions = [p for p in positions_data.get("net", []) if p.get("quantity", 0) != 0]

            if not net_positions:
                return

            # Check trailing stops and profit targets
            for pos in net_positions:
                symbol = pos.get("tradingsymbol", "")
                qty = int(pos.get("quantity", 0))
                avg_price = float(pos.get("average_price", 0))
                ltp = float(pos.get("last_price", avg_price))
                pnl_pct = ((ltp - avg_price) / avg_price * 100) if avg_price else 0

                # 1. Multi-Level Profit Extraction (Maximizes Margin)
                if pnl_pct >= settings.SCALE_OUT_LEVEL_1_PCT * 100 and "PARTIAL_1" not in pos.get("tag", ""):
                    partial_qty = int(abs(qty) * 0.3)
                    if partial_qty > 0:
                        self._log(f"📈 Profit Level 1 (+5%): Booking 30% of {symbol}")
                        zerodha_service.place_order(
                            symbol=symbol,
                            exchange=pos.get("exchange", "NSE"),
                            side="SELL" if qty > 0 else "BUY",
                            quantity=partial_qty,
                            product=pos.get("product", "CNC"),
                            order_type="MARKET",
                            tag="PARTIAL_1",
                        )

                if pnl_pct >= settings.SCALE_OUT_LEVEL_2_PCT * 100 and "PARTIAL_2" not in pos.get("tag", ""):
                    partial_qty = int(abs(qty) * 0.4)
                    if partial_qty > 0:
                        self._log(f"📈 Profit Level 2 (+10%): Booking 40% of {symbol}")
                        zerodha_service.place_order(
                            symbol=symbol,
                            exchange=pos.get("exchange", "NSE"),
                            side="SELL" if qty > 0 else "BUY",
                            quantity=partial_qty,
                            product=pos.get("product", "CNC"),
                            order_type="MARKET",
                            tag="PARTIAL_2",
                        )

                # 2. Break-even & Volatility-Aware Stops
                eff_stop_loss = avg_price * (1 - settings.DEFAULT_STOP_LOSS_PCT)

                # Move to Break-even after first profit booking
                if pnl_pct >= settings.SCALE_OUT_LEVEL_1_PCT * 100:
                    eff_stop_loss = avg_price

                # Trail to Level 1 Profit if Level 2 is hit
                if pnl_pct >= settings.SCALE_OUT_LEVEL_2_PCT * 100:
                    eff_stop_loss = avg_price * (1 + settings.SCALE_OUT_LEVEL_1_PCT)

                # 3. Continuous Dynamic Trailing (Max Profit)
                if pnl_pct >= 15:
                    trailed_sl = ltp * (1 - settings.TRAILING_STOP_PCT)
                    eff_stop_loss = max(eff_stop_loss, trailed_sl)

                # Final Execution of Exit if SL hit (Minimize Loss)
                if (qty > 0 and ltp <= eff_stop_loss) or (qty < 0 and ltp >= eff_stop_loss):
                    exit_reason = "PROFIT_SECURED" if eff_stop_loss >= avg_price else "MIN_LOSS_EXIT"
                    logger.warning("🛑 %s triggered: %s at ₹%.2f", exit_reason, symbol, ltp)
                    self._log(f"🛑 {exit_reason} triggered for {symbol} at ₹{ltp:.2f}")
                    result = await self._execute_limit_chase_exit(
                        symbol=symbol,
                        exchange=pos.get("exchange", "NSE"),
                        side="SELL" if qty > 0 else "BUY",
                        quantity=abs(qty),
                        product=pos.get("product", "CNC"),
                        tag=exit_reason,
                    )
                    self._orders_today.append(result)

                    # 4. Self-Correction Loop & Caution Mode
                    if exit_reason == "MIN_LOSS_EXIT":
                        self._consecutive_failures += 1
                        # Register cooldown to prevent immediate re-entry on same symbol
                        self._symbol_cooldown[symbol] = datetime.now()
                        logger.warning(
                            "📉 Consecutive Failure Count: %d | Cooldown set for %s (%d min)",
                            self._consecutive_failures,
                            symbol,
                            self._COOLDOWN_MINUTES,
                        )

                        # Trigger Reflection (Asynchronous)
                        trade_summary = {
                            "id": result.get("order_id"),
                            "symbol": symbol,
                            "side": "SELL" if qty > 0 else "BUY",
                            "net_pnl": (ltp - avg_price) * abs(qty),
                            "entry_price": avg_price,
                            "exit_price": ltp,
                            "exit_reason": exit_reason,
                            "entry_reasoning": "Determined by AI Agent Consensus",
                        }
                        asyncio.create_task(reflection_agent.reflect_on_trade(trade_summary))

                        if self._consecutive_failures >= settings.CONSECUTIVE_FAILURE_CAUTION_THRESHOLD:
                            msg = (
                                f"🛡️ CAUTION MODE: {self._consecutive_failures} "
                                "consecutive failures detected. Reverting to "
                                "COLLABORATIVE mode for safety."
                            )
                            await self.set_trading_mode("COLLABORATIVE")
                            await self._send_alert(msg, "critical")
                            self._log(msg)
                    else:
                        # Reset failure count on successful profit extraction
                        self._consecutive_failures = 0

            # Update daily P&L
            self._daily_pnl = sum(float(p.get("pnl", 0)) for p in net_positions)

            # Check daily loss limit
            if self._is_daily_loss_limit_hit():
                logger.warning(
                    "⛔ Daily loss limit reached: ₹%.2f. Pausing trading.",
                    self._daily_pnl,
                )
                await self.pause()
                await self._send_alert(
                    f"⛔ Daily loss limit hit: ₹{self._daily_pnl:.2f}. Trading paused.",
                    "critical",
                )

        except Exception as e:
            logger.error("Position monitor error: %s", e)
            await self._trigger_proactive_diagnosis(f"Position Monitor Failure: {str(e)}")

    async def catalyst_research_bout(self):
        """11:30 AM: Deep research session — hunt for 'Buy Low' catalyst divergences."""
        if not self._is_running or self._is_paused or self._is_daily_loss_limit_hit():
            return
        logger.info("🕵️ Starting Deep Catalyst Research Bout")
        self._log("🕵️ Mid-day: AI Agent hunting for Catalyst Divergences (Buy Low)")

        # This calls the specialized tool and uses reasoning to propose trades
        query = (
            "Run a deep catalyst research bout using `scan_catalyst_divergences`. "
            "Look for 'Strong' divergences where sentiment is high but price is low. "
            "Propose the best 1-2 trade ideas found. Focus on 'Dot-Connecting'."
        )

        result = await trading_agent.analyze_custom_query(query)
        if result:
            await self._send_alert(f"🕵️ *DEEP RESEARCH ALERT*\n\n{result}", "info")
            # If the agent decided on an action (output JSON), execute it
            # This is handled if result contains a valid TradingDecision JSON

        self._last_scan_time = datetime.now()

    async def mid_day_scan(self):
        """12:00 PM: Check for new opportunities."""
        if not self._is_running or self._is_paused or self._is_daily_loss_limit_hit():
            return
        logger.info("📊 Mid-day scan")
        self._log("📊 Mid-day opportunity scan")
        decisions = await trading_agent.scan_watchlist()
        executed = 0
        for d in decisions:
            if d.is_tradeable and executed < 2:
                success = await self._execute_decision(d)
                if success:
                    executed += 1
        self._last_scan_time = datetime.now()

    async def pre_close_review(self):
        """2:30 PM: Review positions, decide what to close for the day."""
        if not self._is_running:
            return
        logger.info("🕑 Pre-close review")
        self._log("🕑 Pre-close: reviewing positions for MIS squareoff")

        positions_data = zerodha_service.get_positions()
        mis_positions = [
            p for p in positions_data.get("net", []) if p.get("product") == "MIS" and abs(int(p.get("quantity", 0))) > 0
        ]

        # Get agent advice on each MIS position
        decisions = await trading_agent.manage_positions(mis_positions)
        for decision in decisions:
            if decision.action in ("SELL", "EXIT", "EXIT_LONG"):
                await self._execute_decision(decision)

    async def force_close_mis(self):
        """3:15 PM: Force close ALL MIS positions (Equity only)."""
        if not zerodha_service.is_market_open_for_segment("equity"):
            return
        logger.info("⚡ Force closing all MIS positions")
        self._log("⚡ 3:15 PM: Force closing all MIS positions")
        await self._close_all_mis_positions()

    async def evening_scan(self):
        """7:00 PM: Evening scan — focus on Commodities and Currencies."""
        if not self._is_running or self._is_paused or self._is_daily_loss_limit_hit():
            return
        logger.info("🌙 Evening commodity scan")
        self._log("🌙 Evening scan for Commodities (MCX)")

        # Only scan MCX symbols in the evening
        mcx_symbols = [
            s for s in settings.watchlist_symbols if any(x in s for x in ["GOLD", "CRUDE", "SILVER", "NATURAL"])
        ]
        if not mcx_symbols:
            return

        decisions = await trading_agent.scan_watchlist(symbols=mcx_symbols)
        for d in decisions:
            if d.is_tradeable:
                await self._execute_decision(d)
        self._last_scan_time = datetime.now()

    async def eod_report(self):
        """11:45 PM: Generate complete end-of-day report after MCX close."""
        logger.info("📊 Generating EOD report")
        report = {
            "date": datetime.now().strftime("%Y-%m-%d"),
            "daily_pnl": self._daily_pnl,
            "orders_today": len(self._orders_today),
            "status_log": self.status_messages,
        }
        self._log(f"📊 EOD: P&L ₹{self._daily_pnl:.2f}, Orders: {len(self._orders_today)}")

        # Save snapshot to DB
        await self._save_portfolio_snapshot()

        # Optimize strategy for next day
        market_condition = "trending" if self._daily_pnl > 0 else "volatile"
        strategy = await trading_agent.auto_create_strategy(market_condition)
        self._log(f"🤖 Next day strategy generated: {str(strategy)[:100]}")

        # Send telegram report (Profit Audit)
        partial_bookings = len([o for o in self._orders_today if "PARTIAL" in str(o.get("tag", ""))])
        loss_exits = len([o for o in self._orders_today if "MIN_LOSS" in str(o.get("tag", ""))])

        msg = (
            f"📊 *DAILY PROFIT AUDIT*\n"
            f"Date: {report['date']}\n"
            f"Net P&L: ₹{self._daily_pnl:+.2f}\n"
            f"Margin Booked: {partial_bookings} partial exits\n"
            f"Losses Mitigated: {loss_exits} active interventions\n"
            f"Total Orders: {len(self._orders_today)}\n"
            f"Mode: {'📄 Paper' if settings.PAPER_TRADING else '💰 Live'}"
        )
        await self._send_alert(msg, "info")

        # Reset daily counters
        self._daily_pnl = 0.0
        self._orders_today = []
        self.status_messages = []

    # ──────────────────────────────────────────────────────────
    #  Internal Helpers
    # ──────────────────────────────────────────────────────────

    async def _deploy_neutral_options_hedge(self):
        """Deploy an Iron Condor on NIFTY to collect Theta in a neutral market (LIVE EXECUTION)."""
        try:
            logger.info("Deploying neutral options hedge (Iron Condor) on NIFTY")

            # 1. Get NIFTY Spot Price
            indices = zerodha_service.get_nifty_indices()
            nifty_data = indices.get("NSE:NIFTY 50", {})
            spot = float(nifty_data.get("last_price", 0))
            if spot == 0:
                logger.error("Could not fetch NIFTY spot price for options hedge.")
                return

            # 2. Find Closest Expiry & Build Chain
            from backend.app.routes.options_routes import live_options_chain

            try:
                chain_resp = await live_options_chain("NIFTY", None, user=None)
            except Exception as e:
                logger.error("Failed to build options chain: %s", e)
                return

            chain = chain_resp.get("chain", [])
            expiry = chain_resp.get("expiry")
            if not chain or not expiry:
                logger.error("Empty options chain returned.")
                return

            atm_strike = min([c["strike"] for c in chain], key=lambda x: abs(x - spot))

            # 3. Build Iron Condor
            from backend.app.services.options_analytics import build_predefined_strategy

            dte = chain_resp.get("days_to_expiry", 7)
            legs, desc = build_predefined_strategy("iron_condor", spot, atm_strike, dte, 0.15, 25)  # NIFTY lot is 25

            # 4. Map legs to exact Zerodha NFO tradingsymbols
            instruments = zerodha_service.get_all_instruments("NFO")
            nifty_opts = [i for i in instruments if i.get("name") == "NIFTY" and str(i.get("expiry")) == expiry]

            placed_orders = []
            for leg in legs:
                matching = [
                    o
                    for o in nifty_opts
                    if float(o.get("strike", 0)) == leg.strike and o.get("instrument_type") == leg.option_type
                ]
                if not matching:
                    logger.error(
                        "Could not find NFO instrument for leg: %s %s",
                        leg.strike,
                        leg.option_type,
                    )
                    continue

                tradingsymbol = matching[0]["tradingsymbol"]

                # 5. Place order (skip in paper trading mode)
                if settings.PAPER_TRADING:
                    order_id = f"PAPER_HEDGE_{int(time.time())}"
                    logger.info("[PAPER] Skipping live Iron Condor leg: %s %s", leg.action, tradingsymbol)
                else:
                    order_id = zerodha_service.place_order(
                        symbol=tradingsymbol,
                        exchange="NFO",
                        transaction_type=leg.action,
                        quantity=leg.quantity * leg.lot_size,
                        order_type="MARKET",
                        product="MIS",
                    )
                placed_orders.append((leg.action, tradingsymbol, order_id))

            if placed_orders:
                mode_label = "PAPER" if settings.PAPER_TRADING else "LIVE"
                self._log(f"[HEDGE-{mode_label}] Deployed Iron Condor. Orders: {placed_orders}")
                await self._send_alert(
                    f"🛡️ *Delta-Neutral Hedge [{mode_label}]*\nMarket bias is NEUTRAL. Iron Condor:\n"
                    f"{chr(10).join([f'- {a} {s}' for a, s, _ in placed_orders])}",
                    "info",
                )

        except Exception as e:
            logger.error("Failed to deploy neutral options hedge: %s", e)

    async def _execute_decision(self, decision: TradingDecision) -> bool:
        """Execute a trading decision after validation."""
        METRIC_AGENT_CONFIDENCE.labels(symbol=decision.symbol).set(decision.consensus_score)

        try:
            if not decision.is_tradeable:
                return False

            # 0a. Symbol Cooldown Guard — prevent re-entry after stop-loss
            if decision.action == "BUY":
                cooldown_time = self._symbol_cooldown.get(decision.symbol)
                if cooldown_time:
                    elapsed = (datetime.now() - cooldown_time).total_seconds() / 60
                    if elapsed < self._COOLDOWN_MINUTES:
                        logger.info(
                            "⏳ COOLDOWN: Skipping %s — %d min remaining (SL hit recently)",
                            decision.symbol,
                            int(self._COOLDOWN_MINUTES - elapsed),
                        )
                        return False

            # 0b. Token validity guard — abort live trades if token expired
            if not settings.PAPER_TRADING and not zerodha_service.is_token_valid():
                logger.critical("🔑 Zerodha token INVALID — aborting trade execution!")
                await self._send_alert(
                    "🔑 *CRITICAL: Zerodha token expired!* Cannot execute trades. Please re-login.",
                    "critical",
                )
                return False

            # 1. Global Bias Risk Scaling
            if self._global_bias == "BEARISH" and decision.action == "BUY":
                old_qty = decision.quantity
                decision.quantity = int(old_qty * 0.5)
                decision.reasoning += " [MACRO-SCALED: 50% size due to BEARISH global setup]"
                logger.info(
                    "Scaling down %s buy order due to Bearish Global Bias: %d -> %d",
                    decision.symbol,
                    old_qty,
                    decision.quantity,
                )

            # 2. Final risk check (parameter names match RiskManager.validate_order signature)
            positions = zerodha_service.get_positions().get("net", [])
            risk = json.loads(
                self.risk_manager.validate_order(
                    symbol=decision.symbol,
                    side=decision.action,
                    quantity=decision.quantity,
                    entry_price=decision.entry_price or 0.0,
                    stop_loss=decision.stop_loss or 0.0,
                    product=decision.product,
                    current_positions=positions,
                )
            )

            if not risk.get("approved"):
                logger.warning(f"Order rejected by risk manager: {decision.symbol} - {risk.get('issues')}")
                return False

            # Check Runtime Mode (Autonomous vs Collaborative)
            trading_mode = await self._get_trading_mode()

            if trading_mode == "COLLABORATIVE":
                # Original Approval Queue logic
                try:
                    await save_signal(
                        {
                            "symbol": decision.symbol,
                            "exchange": decision.exchange,
                            "action": decision.action,
                            "confidence": decision.confidence,
                            "price_at_signal": decision.entry_price,
                            "suggested_sl": decision.stop_loss,
                            "suggested_tp": decision.take_profit,
                            "suggested_qty": decision.quantity,
                            "agent_reasoning": decision.reasoning[:500] if decision.reasoning else "",
                            "source": "AI_AGENT",
                            "is_executed": False,
                            "approval_status": "PENDING_APPROVAL",
                            "is_proposal": True,
                            "sim_win_rate_pct": getattr(decision, "sim_win_rate_pct", 0.0),
                            "sim_max_drawdown_pct": getattr(decision, "sim_max_drawdown_pct", 0.0),
                            "validation_status": getattr(decision, "validation_status", "PENDING"),
                            "auditor_reasoning": getattr(decision, "auditor_reasoning", ""),
                            "consensus_score": getattr(decision, "consensus_score", 0.0),
                            "sentiment_consensus": getattr(decision, "sentiment_consensus", 0.5),
                            "value_consensus": getattr(decision, "value_consensus", 0.5),
                            "risk_consensus": getattr(decision, "risk_consensus", 0.5),
                            "correlation_consensus": getattr(decision, "correlation_consensus", 0.5),
                            "sector": getattr(decision, "sector", "Unknown"),
                        }
                    )
                except Exception as db_err:
                    logger.warning("DB persist failed for proposal: %s", db_err)

                msg = f"AI Proposes: {decision.action} {decision.quantity}x {decision.symbol}. Waiting for human approval (Co-Pilot Mode)."
                self._log(msg)
                await self._send_alert(msg, "info")
                return True

            # AUTONOMOUS MODE: Execute Directly
            logger.info("AUTONOMOUS MODE: Executing decision for %s", decision.symbol)

            # Place live order
            result = zerodha_service.place_order(
                symbol=decision.symbol,
                exchange=decision.exchange,
                side=decision.action,
                quantity=decision.quantity,
                product=decision.product,
                order_type=decision.order_type,
                variety=decision.variety,
                price=decision.entry_price,
            )

            order_id = result.get("order_id", f"PAPER_{int(time.time())}")

            # ── P1: Order Fill Confirmation Loop ─────────────────────────
            # Poll until COMPLETE or REJECTED — do NOT assume fill on placement
            if not settings.PAPER_TRADING:
                fill_result = await zerodha_service.await_order_fill(order_id, timeout_seconds=30)
                fill_status = fill_result.get("status", "UNKNOWN")

                if fill_status in ("REJECTED", "CANCELLED"):
                    rejection_reason = fill_result.get("status_message", "Unknown")
                    msg = (
                        f"❌ Order REJECTED for {decision.symbol}: {rejection_reason}\n"
                        f"Action: {decision.action} | Qty: {decision.quantity}"
                    )
                    logger.error(msg)
                    self._log(msg)
                    await self._send_alert(msg, "critical")
                    METRIC_TRADE_COUNT.labels(status="rejected").inc()
                    return False  # Do NOT persist a rejected trade

                # Update fill price from actual execution
                actual_fill_price = fill_result.get("average_price", decision.entry_price)
                if actual_fill_price and actual_fill_price != decision.entry_price:
                    slippage = abs(actual_fill_price - decision.entry_price)
                    logger.info(
                        "Slippage detected for %s: expected ₹%.2f, filled ₹%.2f (slip: ₹%.2f)",
                        decision.symbol,
                        decision.entry_price,
                        actual_fill_price,
                        slippage,
                    )
                    decision.entry_price = actual_fill_price

            self._orders_today.append(result)

            # Persist order to database
            try:
                await save_order(
                    {
                        "kite_order_id": order_id,
                        "symbol": decision.symbol,
                        "exchange": decision.exchange,
                        "variety": decision.variety,
                        "product": decision.product,
                        "order_type": decision.order_type,
                        "side": decision.action,
                        "quantity": decision.quantity,
                        "price": decision.entry_price,
                        "status": result.get("status", "PENDING"),
                        "is_paper": result.get("is_paper", True),
                    }
                )
                # Persist signal
                await save_signal(
                    {
                        "symbol": decision.symbol,
                        "exchange": decision.exchange,
                        "action": decision.action,
                        "confidence": decision.confidence,
                        "price_at_signal": decision.entry_price,
                        "suggested_sl": decision.stop_loss,
                        "suggested_tp": decision.take_profit,
                        "suggested_qty": decision.quantity,
                        "agent_reasoning": decision.reasoning[:500] if decision.reasoning else "",
                        "source": "AI_AGENT",
                        "is_executed": True,
                        "validation_status": getattr(decision, "validation_status", "PENDING"),
                        "auditor_reasoning": getattr(decision, "auditor_reasoning", ""),
                        "consensus_score": getattr(decision, "consensus_score", 0.0),
                        "sentiment_consensus": getattr(decision, "sentiment_consensus", 0.5),
                        "value_consensus": getattr(decision, "value_consensus", 0.5),
                        "risk_consensus": getattr(decision, "risk_consensus", 0.5),
                    }
                )
            except Exception as db_err:
                logger.warning("DB persist failed: %s", db_err)

            # If CNC with SL/TP, place GTT
            if decision.product == "CNC" and decision.stop_loss > 0 and decision.take_profit > 0:
                try:
                    zerodha_service.place_gtt_oco(
                        symbol=decision.symbol,
                        exchange=decision.exchange,
                        quantity=decision.quantity,
                        last_price=decision.entry_price,
                        stop_loss_price=decision.stop_loss,
                        target_price=decision.take_profit,
                    )
                except Exception:
                    pass

            msg = (
                f"{'PAPER' if settings.PAPER_TRADING else 'LIVE'} "
                f"{decision.action} {decision.quantity}x {decision.symbol} "
                f"@ {decision.entry_price:.2f} | SL: {decision.stop_loss:.2f} | "
                f"TP: {decision.take_profit:.2f} | Conf: {decision.confidence:.0%}"
            )
            self._log(msg)
            await self._send_alert(msg, "trade")
            METRIC_TRADE_COUNT.labels(status="success").inc()
            return True

        except Exception as e:
            logger.error("Order execution failed for %s: %s", decision.symbol, e)
            self._log(f"Order failed for {decision.symbol}: {e}")
            METRIC_TRADE_COUNT.labels(status="failed").inc()
            return False

    async def _close_all_mis_positions(self):
        """Close all MIS positions at market price."""
        positions_data = zerodha_service.get_positions()
        for pos in positions_data.get("net", []):
            qty = int(pos.get("quantity", 0))
            if qty == 0 or pos.get("product") != "MIS":
                continue
            side = "SELL" if qty > 0 else "BUY"
            try:
                zerodha_service.place_order(
                    symbol=pos["tradingsymbol"],
                    exchange=pos["exchange"],
                    side=side,
                    quantity=abs(qty),
                    product="MIS",
                    order_type="MARKET",
                    tag="AUTO_SQUAREOFF",
                )
            except Exception as e:
                logger.error("Failed to close MIS position %s: %s", pos.get("tradingsymbol"), e)

    def _is_daily_loss_limit_hit(self) -> bool:
        """Check if daily loss limit has been breached."""
        try:
            margins = zerodha_service.get_margins("equity")
            total_cap = float(margins.get("equity", {}).get("net", {}).get("net", 100000))
            max_loss = total_cap * settings.MAX_DAILY_LOSS_PCT
            return self._daily_pnl < -max_loss
        except Exception:
            return self._daily_pnl < -5000  # Conservative fallback

    async def _save_portfolio_snapshot(self):
        """Save daily portfolio snapshot to database and update metrics."""
        try:
            from backend.app.db.crud import create_portfolio_snapshot

            margins = zerodha_service.get_margins("equity")
            cash = float(margins.get("equity", {}).get("available", {}).get("live_balance", 0))

            # Calculate invested value from open positions
            positions = zerodha_service.get_positions().get("net", [])
            invested = sum(
                abs(int(p.get("quantity", 0))) * float(p.get("average_price", 0))
                for p in positions
                if int(p.get("quantity", 0)) != 0
            )
            unrealized = sum(float(p.get("pnl", 0)) for p in positions)

            # Update Prometheus Gauge for real-time monitoring
            METRIC_PORTFOLIO_VALUE.set(cash + invested)

            await create_portfolio_snapshot(
                cash=cash,
                realized_pnl=self._daily_pnl,
                num_trades=len(self._orders_today),
                invested=invested,
                unrealized_pnl=unrealized,
            )
            logger.info(
                "📊 EOD snapshot saved: cash=₹%.0f invested=₹%.0f pnl=₹%.2f trades=%d",
                cash,
                invested,
                self._daily_pnl,
                len(self._orders_today),
            )
        except Exception as e:
            logger.error("Failed to save portfolio snapshot: %s", e)

    async def _send_alert(self, message: str, level: str = "info"):
        """Send notification via Telegram."""
        try:
            await notifier.send_telegram(message)
        except Exception as e:
            logger.debug("Alert failed: %s", e)

    async def _get_trading_mode(self) -> str:
        """Fetch current TRADING_MODE from database."""
        try:
            from backend.app.db.models import AsyncSessionLocal, SystemConfig
            from sqlalchemy import select

            async with AsyncSessionLocal() as db:
                result = await db.execute(select(SystemConfig).where(SystemConfig.key == "TRADING_MODE"))
                config = result.scalar_one_or_none()
                return config.value if config else settings.DEFAULT_TRADING_MODE
        except Exception:
            return settings.DEFAULT_TRADING_MODE

    def _log(self, msg: str):
        """Add to status log."""
        timestamped = f"[{datetime.now().strftime('%H:%M:%S')}] {msg}"
        self.status_messages.append(timestamped)
        if len(self.status_messages) > 200:
            self.status_messages = self.status_messages[-100:]
        logger.info(msg)


# Singleton
orchestrator = TradingOrchestrator()
