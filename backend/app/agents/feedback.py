"""
Agent Feedback Loop — Trade outcome logging to improve future decisions.
Appends completed trades to ChromaDB knowledge base so agent learns
from its own successes and failures.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Dict, List, Optional

from backend.app.core.logger import get_logger

logger = get_logger("feedback")


class TradeFeedbackLoop:
    """
    After every closed trade, this service:
    1. Computes outcome (win/loss, P&L%, hold period)
    2. Generates a 'lesson' text
    3. Ingests into ChromaDB knowledge base
    4. Updates strategy stats in DB
    """

    async def record_outcome(self, trade: Dict) -> None:
        """Record a completed trade outcome into the knowledge base."""
        try:
            symbol = trade.get("symbol", "")
            entry = float(trade.get("entry_price", 0))
            exit_ = float(trade.get("exit_price") or 0)
            qty = int(trade.get("quantity", 1))
            side = trade.get("side", "BUY")
            pnl = float(trade.get("net_pnl", 0))
            reason = trade.get("agent_reasoning", "")
            strategy = trade.get("strategy_name", "AI_AGENT")

            if exit_ == 0 or entry == 0:
                return

            pnl_pct = (exit_ - entry) / entry * 100 if side == "BUY" else (entry - exit_) / entry * 100
            hold_days = self._calc_hold_days(trade.get("opened_at"), trade.get("closed_at"))
            outcome = "WIN" if pnl > 0 else "LOSS"

            lesson = self._generate_lesson(
                symbol=symbol,
                side=side,
                entry=entry,
                exit_=exit_,
                pnl=pnl,
                pnl_pct=pnl_pct,
                hold_days=hold_days,
                outcome=outcome,
                reason=reason,
                strategy=strategy,
            )

            # Add to ChromaDB knowledge base
            try:
                from backend.app.agents.knowledge_base import knowledge_base

                doc_id = f"trade_outcome_{trade.get('id', datetime.now().isoformat())}"
                knowledge_base.add_document(
                    doc_id=doc_id,
                    text=lesson,
                    metadata={
                        "type": "trade_outcome",
                        "symbol": symbol,
                        "outcome": outcome,
                        "pnl_pct": round(pnl_pct, 2),
                        "strategy": strategy,
                        "date": datetime.now().isoformat()[:10],
                    },
                )
                logger.info(
                    "Ingested trade outcome → KB: %s %s +%.2f%%",
                    outcome,
                    symbol,
                    pnl_pct,
                )
            except Exception as kb_err:
                logger.warning("KB ingest failed: %s", kb_err)

        except Exception as e:
            logger.error("Feedback record error: %s", e)

    def _generate_lesson(
        self,
        symbol: str,
        side: str,
        entry: float,
        exit_: float,
        pnl: float,
        pnl_pct: float,
        hold_days: int,
        outcome: str,
        reason: str,
        strategy: str,
    ) -> str:
        """Generate a rich textual lesson for the knowledge base."""
        if outcome == "WIN":
            summary = (
                f"TRADE WIN: {side} {symbol} at ₹{entry:.2f}, exited at ₹{exit_:.2f}. "
                f"Profit: ₹{pnl:.2f} ({pnl_pct:.2f}%). Hold: {hold_days} days. "
                f"Strategy: {strategy}. "
                f"What worked: The trade was entered correctly and the exit was timed well. "
            )
        else:
            summary = (
                f"TRADE LOSS: {side} {symbol} at ₹{entry:.2f}, exited at ₹{exit_:.2f}. "
                f"Loss: ₹{abs(pnl):.2f} ({abs(pnl_pct):.2f}%). Hold: {hold_days} days. "
                f"Strategy: {strategy}. "
                f"Lesson: Review entry conditions for {symbol}. "
                f"Consider tighter stop-loss or waiting for stronger confirmation. "
            )
        if reason:
            summary += f"Original reasoning: {reason[:300]}"
        return summary

    def _calc_hold_days(self, opened_at, closed_at) -> int:
        try:
            if not opened_at or not closed_at:
                return 0
            start = datetime.fromisoformat(str(opened_at)[:19])
            end = datetime.fromisoformat(str(closed_at)[:19])
            return (end - start).days
        except Exception:
            return 0

    async def analyze_performance_pattern(self, trades: List[Dict]) -> str:
        """Use agent to summarize performance patterns and suggest improvements."""
        if len(trades) < 5:
            return "Need at least 5 trades for pattern analysis."
        try:
            wins = [t for t in trades if float(t.get("net_pnl", 0)) > 0]
            losses = [t for t in trades if float(t.get("net_pnl", 0)) <= 0]
            win_symbols = [t["symbol"] for t in wins]
            loss_symbols = [t["symbol"] for t in losses]

            analysis = (
                f"Performance Analysis:\n"
                f"Total: {len(trades)} | Wins: {len(wins)} | Losses: {len(losses)}\n"
                f"Win rate: {len(wins)/len(trades)*100:.1f}%\n"
                f"Best symbols: {', '.join(set(win_symbols[:5]))}\n"
                f"Worst symbols: {', '.join(set(loss_symbols[:5]))}\n"
            )

            from backend.app.agents.rag_agent import trading_agent

            prompt = f"{analysis}\nBased on this trading history, what patterns do you see and how should I improve my strategy?"
            return await trading_agent.chat(prompt)
        except Exception as e:
            return f"Analysis unavailable: {e}"


trade_feedback = TradeFeedbackLoop()
