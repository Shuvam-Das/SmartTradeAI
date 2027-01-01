"""
Reflection Agent â€” Post-Trade Analysis & Learning Loop.
Analyzes failed trades (losses) and stores 'Reflections' in the Knowledge Base
to improve future decision-making (Self-Correction).
"""

import json
import logging
from datetime import datetime
from typing import Dict, Any, Optional

from backend.app.core.config import settings
from backend.app.core.logger import get_logger
from backend.app.agents.knowledge_base import knowledge_base
from backend.app.db.models import Trade, AgentLog

logger = get_logger("reflection")


class ReflectionAgent:
    """
    Analyzes trade outcomes (especially losses) to extract patterns of failure.
    Feeds 'lessons learned' back into the RAG Knowledge Base.
    """

    def __init__(self):
        self._llm = None
        self._is_initialized = False

    def _init_llm(self):
        if self._llm:
            return
        from langchain_google_genai import ChatGoogleGenerativeAI

        self._llm = ChatGoogleGenerativeAI(
            model="gemini-1.5-flash",
            google_api_key=settings.GEMINI_API_KEY,
            temperature=0.2,
        )

    async def reflect_on_trade(self, trade_data: Dict[str, Any], agent_log: Optional[Dict] = None):
        """
        Analyzes a completed trade and generates a 'Reflection'.
        Specifically targets 'LEARNINGS' from losses.
        """
        self._init_llm()

        symbol = trade_data.get("symbol")
        pnl = float(trade_data.get("net_pnl", 0))
        outcome = "PROFIT" if pnl > 0 else "LOSS"

        # We focus reflections on LOSSES or unexpected outcomes
        if outcome == "PROFIT" and not settings.REFLECT_ON_WINS:
            return None

        logger.info("[REFLECTION] Analyzing %s trade for %s...", outcome, symbol)

        prompt = f"""
        You are the 'Trading Post-Mortem Agent'. Your goal is to find why a trade failed or succeeded.

        TRADE DATA:
        Symbol: {symbol}
        Action: {trade_data.get('side')}
        Entry: {trade_data.get('entry_price')}
        Exit: {trade_data.get('exit_price')}
        PnL: {pnl} ({outcome})
        Reason for Exit: {trade_data.get('exit_reason', 'Unknown')}

        AGENT REASONING AT ENTRY:
        {trade_data.get('entry_reasoning', 'Not provided')}

        TASK:
        1. Identify the 'Root Cause' of the loss (e.g., News shock, Bad technical entry, Volatility trap, Value trap).
        2. Provide a 'Lesson Learned' - a short rule to avoid this specifically in the future.
        3. Format as a 1-paragraph summary for our RAG knowledge base.
        """

        try:
            response = await self._llm.ainvoke(prompt)
            reflection_text = response.content.strip()

            # Save to Knowledge Base with high significance
            metadata = {
                "type": "reflection",
                "symbol": symbol,
                "outcome": outcome,
                "pnl": str(pnl),
                "date": datetime.now().strftime("%Y-%m-%d"),
                "source": "reflection_agent",
                "priority": "high",
            }

            knowledge_base.add_documents(
                docs=[f"REFLECTION - {symbol}: {reflection_text}"],
                metadatas=[metadata],
                ids=[f"refl-{trade_data.get('id', datetime.now().timestamp())}"],
            )

            logger.info("[OK] Reflection stored for %s", symbol)
            return reflection_text

        except Exception as e:
            logger.error("Reflection failed for %s: %s", symbol, e)
            return None


# Singleton
reflection_agent = ReflectionAgent()
