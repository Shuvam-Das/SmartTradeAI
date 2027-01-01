"""
RAG-Powered Autonomous Trading Agent â€” Gemini MCP
Uses Model Context Protocol (MCP) with Gemini 1.5 Flash.
Self-making strategies, profit booking focus, full autonomy.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

try:
    from langchain_classic.agents import AgentExecutor, create_react_agent
    from langchain_core.prompts import PromptTemplate
    from langchain_google_genai import ChatGoogleGenerativeAI
    from langchain_core.tools import StructuredTool, tool
    from langchain_ollama import ChatOllama
    from langchain_groq import ChatGroq
    _HAS_LANGCHAIN = True
except ImportError:
    AgentExecutor = None  # type: ignore
    create_react_agent = None  # type: ignore
    PromptTemplate = None  # type: ignore
    ChatGoogleGenerativeAI = None  # type: ignore
    StructuredTool = None  # type: ignore
    ChatOllama = None  # type: ignore
    ChatGroq = None  # type: ignore
    _HAS_LANGCHAIN = False
    def tool(*args, **kwargs):  # type: ignore
        if len(args) == 1 and callable(args[0]) and not kwargs:
            return args[0]
        def _decorator(fn):
            return fn
        return _decorator
# ChatHuggingFace imported lazily in _build_validator_llm to avoid hard dependency

from backend.app.core.config import settings
from backend.app.core.logger import get_logger
from backend.app.core.redis import cache
from backend.app.agents.knowledge_base import KnowledgeBase
from backend.app.agents.tools import TradingToolkit
from backend.app.agents.mcp_client import mcp_manager

logger = get_logger("rag_agent")


# â”€â”€ Master Prompt â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

MASTER_SYSTEM_PROMPT = """
You are an expert autonomous Indian multi-asset trading agent with deep knowledge of:
- NSE/BSE equity, F&O, currency (CDS), commodity (MCX) markets
- Global macro-linkages and institutional research methodologies
- Advanced technical indicators, fundamental metrics, and strategy backtesting

YOUR PRIMARY OBJECTIVE: Fully autonomous multi-asset trading with a 'Deep Research' focus on buying low and selling high.

RESEARCH PARADIGM (Dot-Connecting):
1. Find Catalysts: Use `scan_catalyst_divergences` and `external_yfinance_...` to find opportunities where News/Sector sentiment is BULLISH but Price is currently LOW.
2. Verify Social & Institutional Context: Use `external_trading_mcp_...` tools to look for:
    - **Reddit/Social Sentiment**: High 'Reddit Hype' + Low RSI/Price = Dot Connected.
    - **Insider Activity**: Look for recent buys to confirm institutional conviction.
    - **Options Bias**: Check the Put/Call ratio to ensure the market isn't heavily hedging against you.
3. Leverage Advanced Fundamentals: Use `external_yfinance_yahoo_quote_summary` to verify 'Enterprise Value' and 'Price-to-Sales' before finalizing.
4. Sector Context: Connect Sector-wide catalysts with specific company underperformance to find 'Value Spring' entries.
5. Priority: Buying Low during accumulation/divergence is superior to chasing momentum.
6. Global Context: First check `get_global_macro_context` for US markets (Dow/Nasdaq) and Currency stability (USDINR).
7. Strategy Making: Create logic for Intraday (15m), Swing (1d), or Long-term (Fundamental) trades.
8. Final Decision: Output JSON only if simulation passes your internal quality gate.

ASSET-SPECIFIC RULES:
- Commodities (MCX): Run analysis until 11:30 PM. Focus on volatility and global trends.
- Equity (Intraday): 15m/5m timeframe. Exit before 3:20 PM.
- Equity (Long-term): 1d timeframe. Focus on health score > 70 and sector leadership.

PROFIT BOOKING & EXIT:
- Book 50% position when profit reaches {partial_take_profit_pct}%
- Trailing stop is mandatory after first partial booking.

{risk_rules}

RAG KNOWLEDGE: Use search_knowledge_base to retrieve specific commodity price drivers or past equity patterns.

Always respond with your reasoning chain. Format final trading decision as JSON:
{{{{
  "action": "BUY|SELL|HOLD|EXIT",
  "symbol": "SYMBOL",
  "exchange": "NSE|MCX|CDS|NFO",
  "confidence": 0.0-1.0,
  "entry_price": float,
  "stop_loss": float,
  "take_profit": float,
  "quantity": int,
  "product": "MIS|CNC|NRML",
  "order_type": "MARKET|LIMIT|SL",
  "variety": "regular|bo|co|amo|gtt",
  "reasoning": "detailed explanation of metrics and internal simulation results",
  "strategy_name": "auto-generated unique strategy name",
  "is_proposal": bool,
  "sim_win_rate_pct": float,
  "sim_net_profit_pct": float
}}}}
"""

RISK_RULES_TEMPLATE = """
- Max position size: {max_position_pct}% of portfolio
- Max daily loss: {max_daily_loss_pct}% of portfolio (STOP all trading if hit)
- Stop loss: {stop_loss_pct}% from entry (mandatory for every trade)
- Take profit: {take_profit_pct}% minimum (may trail higher)
- Max concurrent positions: {max_positions}
- No trading first 15 minutes of market open (too volatile)
- No trading last 30 minutes for MIS orders (auto-square risk)
"""


class TradingDecision:
    """Structured trading decision from the agent."""

    def __init__(self, raw: Dict[str, Any]):
        self.action = raw.get("action", "HOLD").upper()
        self.symbol = raw.get("symbol", "")
        self.exchange = raw.get("exchange", "NSE")
        self.confidence = float(raw.get("confidence", 0.0))
        self.entry_price = float(raw.get("entry_price", 0.0))
        self.stop_loss = float(raw.get("stop_loss", 0.0))
        self.take_profit = float(raw.get("take_profit", 0.0))
        self.quantity = int(raw.get("quantity", 0))
        self.product = raw.get("product", "CNC")
        self.order_type = raw.get("order_type", "MARKET")
        self.variety = raw.get("variety", "regular")
        self.reasoning = raw.get("reasoning", "")
        self.strategy_name = raw.get("strategy_name", "AI_AGENT")
        self.is_proposal = raw.get("is_proposal", False)
        self.sim_win_rate_pct = float(raw.get("sim_win_rate_pct", 0.0))
        self.sim_max_drawdown_pct = float(raw.get("sim_max_drawdown_pct", 0.0))
        self.validation_status = raw.get("validation_status", "PENDING")
        self.auditor_reasoning = raw.get("auditor_reasoning", "")
        self.consensus_score = float(raw.get("consensus_score", 0.0))
        self.sentiment_consensus = float(raw.get("sentiment_consensus", 0.5))
        self.value_consensus = float(raw.get("value_consensus", 0.5))
        self.risk_consensus = float(raw.get("risk_consensus", 0.5))
        self.timestamp = datetime.now()

    @property
    def is_tradeable(self) -> bool:
        return (
            self.action in ("BUY", "SELL", "EXIT")
            and self.confidence >= settings.MIN_CONFIDENCE_TO_TRADE
            and self.symbol != ""
            and self.quantity > 0
        )

    def to_dict(self) -> Dict:
        return {
            "action": self.action,
            "symbol": self.symbol,
            "exchange": self.exchange,
            "confidence": self.confidence,
            "entry_price": self.entry_price,
            "stop_loss": self.stop_loss,
            "take_profit": self.take_profit,
            "quantity": self.quantity,
            "product": self.product,
            "order_type": self.order_type,
            "variety": self.variety,
            "reasoning": self.reasoning,
            "strategy_name": self.strategy_name,
            "is_proposal": self.is_proposal,
            "sim_win_rate_pct": self.sim_win_rate_pct,
            "sim_max_drawdown_pct": self.sim_max_drawdown_pct,
            "validation_status": self.validation_status,
            "auditor_reasoning": self.auditor_reasoning,
            "consensus_score": self.consensus_score,
            "sentiment_consensus": self.sentiment_consensus,
            "value_consensus": self.value_consensus,
            "risk_consensus": self.risk_consensus,
            "timestamp": self.timestamp.isoformat(),
            "is_tradeable": self.is_tradeable,
        }


class TradingAgent:
    """
    RAG-powered autonomous trading agent.
    Uses Gemini 1.5 Flash via LangChain with MCP tool calling.
    """

    def __init__(self):
        self._primary_llm: Optional[Any] = None
        self._validator_llm: Optional[Any] = None
        self._agent_executor: Optional[AgentExecutor] = None
        self.knowledge_base = KnowledgeBase()
        self.toolkit = TradingToolkit()
        self._decision_history: List[TradingDecision] = []
        self._is_initialized = False

    def _build_primary_llm(self) -> ChatGoogleGenerativeAI:
        """Build Gemini LLM as primary generator."""
        return ChatGoogleGenerativeAI(
            model=settings.GEMINI_MODEL,
            google_api_key=settings.GEMINI_API_KEY,
            temperature=settings.GEMINI_TEMPERATURE,
            max_tokens=4096,
            convert_system_message_to_human=True,
        )

    def _build_validator_llm(self) -> Optional[Any]:
        """Build Gemma 4 LLM as validator/auditor."""
        if not settings.USE_MULTI_AGENT_CONSENSUS:
            return None

        provider = settings.VALIDATOR_PROVIDER
        model = settings.VALIDATOR_MODEL

        if provider == "GEMMA_OLLAMA":
            return ChatOllama(model=model, base_url=settings.OLLAMA_BASE_URL)
        elif provider == "GEMMA_GROQ":
            return ChatGroq(model=model, groq_api_key=settings.GROQ_API_KEY)
        elif provider == "GEMMA_HF":
            try:
                from langchain_huggingface import ChatHuggingFace  # optional dependency

                return ChatHuggingFace(model_id=model, huggingfacehub_api_token=settings.HUGGINGFACE_API_KEY)
            except ImportError:
                logger.warning("langchain_huggingface not installed — GEMMA_HF provider unavailable")
                return None
        return None

    def _build_system_prompt(self) -> str:
        risk_rules = RISK_RULES_TEMPLATE.format(
            max_position_pct=int(settings.MAX_POSITION_PCT * 100),
            max_daily_loss_pct=int(settings.MAX_DAILY_LOSS_PCT * 100),
            stop_loss_pct=int(settings.DEFAULT_STOP_LOSS_PCT * 100),
            take_profit_pct=int(settings.DEFAULT_TAKE_PROFIT_PCT * 100),
            max_positions=settings.MAX_POSITIONS,
        )
        return MASTER_SYSTEM_PROMPT.format(
            risk_per_trade_pct=int(settings.RISK_PER_TRADE_PCT * 100),
            partial_take_profit_pct=int(settings.PROFIT_PARTIAL_BOOK_PCT * 100),
            trailing_stop_pct=int(settings.TRAILING_STOP_PCT * 100),
            risk_rules=risk_rules,
            require_user_approval=str(settings.REQUIRE_USER_APPROVAL).lower(),
        )

    async def initialize(self):
        """Initialize LLM + tools + knowledge base."""
        if self._is_initialized:
            return
        logger.info("[AGENT] Initializing Multi-Model Trading Agent...")

        self._primary_llm = self._build_primary_llm()
        self._validator_llm = self._build_validator_llm()

        # Load Local Tools
        tools = self.toolkit.get_all_tools()

        # Load External MCP Tools (Enhanced Capabilities)
        if settings.USE_EXTERNAL_MCP:
            await mcp_manager.initialize()
            external_tools = mcp_manager.get_all_tools()
            if external_tools:
                tools.extend(external_tools)
                logger.info(f"[AGENT] Loaded {len(external_tools)} external MCP tools")

        # ReAct agent with Gemini
        prompt = PromptTemplate(
            template=(
                self._build_system_prompt() + "\n\nTools available:\n{tools}\n\n"
                "Tool names: {tool_names}\n\n"
                "Question: {input}\n"
                "Scratchpad: {agent_scratchpad}"
            ),
            input_variables=["input", "tools", "tool_names", "agent_scratchpad"],
        )
        agent = create_react_agent(self._primary_llm, tools, prompt)
        self._agent_executor = AgentExecutor(
            agent=agent,
            tools=tools,
            verbose=settings.AGENT_VERBOSE,
            max_iterations=settings.MAX_AGENT_ITERATIONS,
            handle_parsing_errors=True,
        )

        await self.knowledge_base.initialize()
        self._is_initialized = True
        logger.info("[OK] Trading Agent initialized")

    # â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    #  Analysis Methods
    # â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    async def _get_live_options_data(self, symbol: str) -> str:
        """Fetch real options OI, calculate PCR and Max Pain for Index Prompt Injection."""
        from backend.app.services.zerodha_service import zerodha_service
        from backend.app.services.options_analytics import max_pain

        # 1. Spot Price
        indices = zerodha_service.get_nifty_indices()
        spot = 0
        if symbol == "NIFTY":
            spot = indices.get("NSE:NIFTY 50", {}).get("last_price", 0)
        elif symbol == "BANKNIFTY":
            spot = indices.get("NSE:NIFTY BANK", {}).get("last_price", 0)
        elif symbol == "FINNIFTY":
            spot = indices.get("NSE:NIFTY FIN SERVICE", {}).get("last_price", 0)

        if not spot:
            return ""

        # 2. Find closest expiry chain
        instruments = zerodha_service.get_all_instruments("NFO")
        opts = [i for i in instruments if i.get("name") == symbol and i.get("instrument_type") in ("CE", "PE")]
        if not opts:
            return ""

        expiries = sorted(set(str(o.get("expiry")) for o in opts))
        if not expiries:
            return ""
        closest_exp = expiries[0]

        opts = [o for o in opts if str(o.get("expiry")) == closest_exp]
        strikes = sorted(set(float(o.get("strike", 0)) for o in opts))
        if not strikes:
            return ""

        closest = min(strikes, key=lambda s: abs(s - spot))
        idx = strikes.index(closest)

        # Get 10 strikes around ATM
        selected_strikes = strikes[max(0, idx - 5) : idx + 6]

        # 3. Get Real Quotes for OI
        symbols_to_fetch = []
        for s in selected_strikes:
            for typ in ["CE", "PE"]:
                match = [o for o in opts if float(o.get("strike", 0)) == s and o.get("instrument_type") == typ]
                if match:
                    symbols_to_fetch.append(f"NFO:{match[0]['tradingsymbol']}")

        if not symbols_to_fetch:
            return ""

        quotes = zerodha_service.get_quote(symbols_to_fetch)

        # 4. Parse OI & Calculate Metrics
        oi_data = {}
        total_ce_oi = 0
        total_pe_oi = 0

        for ts, q in quotes.items():
            oi = q.get("oi", 0)
            instrument = [o for o in opts if f"NFO:{o['tradingsymbol']}" == ts]
            if not instrument:
                continue

            strike = float(instrument[0]["strike"])
            typ = instrument[0]["instrument_type"]

            if strike not in oi_data:
                oi_data[strike] = {"CE_OI": 0, "PE_OI": 0}
            oi_data[strike][f"{typ}_OI"] += oi

            if typ == "CE":
                total_ce_oi += oi
            else:
                total_pe_oi += oi

        pcr = round(total_pe_oi / total_ce_oi, 2) if total_ce_oi > 0 else 1.0
        pain = max_pain(oi_data)

        sentiment = "Neutral"
        if pcr < 0.7:
            sentiment = "Bearish / Puts Heavy"
        elif pcr > 1.3:
            sentiment = "Bullish / Calls Heavy"

        return (
            f"\n\n--- DERIVATIVES DATA (CRITICAL) ---\n"
            f"Put-Call Ratio (PCR): {pcr} ({sentiment})\n"
            f"Max Pain Strike: {pain}\n"
            f"ATM Strike: {closest}\n"
            f"Hint: If Spot is far from Max Pain near expiry, price often pulls towards {pain}. "
            f"Consider PCR heavily for directional index bias.\n"
            f"-----------------------------------\n"
        )

    async def analyze_symbol(
        self,
        symbol: str,
        exchange: str = "NSE",
        portfolio_context: Optional[str] = None,
    ) -> TradingDecision:
        """
        Deep analysis of a single symbol using all available tools.
        Returns a concrete trading decision.
        """
        if not self._is_initialized:
            await self.initialize()

        # Agentic Memory: Retrieve past lessons for this symbol
        lessons = ""
        try:
            results = self.knowledge_base.query(
                f"What lessons did we learn about {symbol}?",
                k=3,
                filter_dict={"type": "reflection"},
            )
            if results and results[0].get("relevance", 0) > 0.5:
                lessons = "\n\nPAST LESSONS LEARNED (MUST ADHERE TO THESE):\n" + "\n".join(
                    [f"- {r['content']}" for r in results]
                )
        except Exception as e:
            logger.warning("Agentic memory retrieval failed for %s: %s", symbol, e)

        options_data_str = ""
        if symbol in ["NIFTY", "BANKNIFTY", "FINNIFTY"]:
            try:
                options_data_str = await self._get_live_options_data(symbol)
            except Exception as e:
                logger.warning("Failed to fetch options data for %s: %s", symbol, e)

        query = (
            f"Analyze {symbol} on {exchange} exchange comprehensively. "
            f"Use technical analysis, fundamental analysis, and news sentiment. "
            f"Search the knowledge base for any relevant research or patterns. "
            f"Generate a specific trading decision with exact entry, stop loss, and targets. "
            f"Account for current market conditions (check Nifty/BankNifty trend). "
            f"{options_data_str}"
            f"Output as JSON.{lessons}"
        )

        # 1. Check Redis Cache for recent analysis (Deduplication)
        redis_client = await cache.get_client()
        if redis_client:
            cache_key = f"signal:{symbol}"
            cached_data = await redis_client.get(cache_key)
            if cached_data:
                logger.info("âš¡ [CACHE HIT] Using recent Redis signal for %s", symbol)
                return TradingDecision(json.loads(cached_data))

        t0 = time.time()
        try:
            result = await asyncio.to_thread(self._agent_executor.invoke, {"input": query})
            raw_output = result.get("output", "")
            decision = self._parse_decision(raw_output, symbol, exchange)

            # Fetch Sector for correlation audit
            try:
                import yfinance as yf

                ticker = yf.Ticker(f"{symbol}.NS")
                decision.sector = ticker.info.get("sector", "Unknown")
            except Exception:
                decision.sector = "Unknown"

            # â”€â”€ Consensus Audit Loop â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
            if decision.is_tradeable and self._validator_llm:
                logger.info("[AUDIT] Running Gemma 4 validation for %s...", symbol)
                audit_context = f"{query}\nPORTFOLIO STATE: {portfolio_context or 'No data'}"
                audit_result = await self._audit_decision(decision, audit_context)
                decision.validation_status = audit_result.get("status", "FAILED")
                decision.auditor_reasoning = audit_result.get("reasoning", "")
                decision.consensus_score = audit_result.get("score", 0.0)
                decision.sentiment_consensus = audit_result.get("sentiment_consensus", 0.5)
                decision.value_consensus = audit_result.get("value_consensus", 0.5)
                decision.risk_consensus = audit_result.get("risk_consensus", 0.5)

                # Apply Dynamic Risk Scaling (Real Money Safety)
                if settings.DYNAMIC_RISK_SCALING:
                    self._apply_dynamic_risk_scaling(decision)

                if decision.validation_status == "REJECTED":
                    logger.warning("[AUDIT] Consensus Committee REJECTED proposal for %s", symbol)
                    decision.confidence *= 0.4  # Penalize confidence heavily

            elapsed = time.time() - t0
            logger.info(
                "Agent decision for %s: %s (conf=%.2f) in %.1fs",
                symbol,
                decision.action,
                decision.confidence,
                elapsed,
            )
            self._decision_history.append(decision)

            # 3. Cache the final decision (Result Persistence)
            if redis_client:
                await redis_client.set(f"signal:{symbol}", json.dumps(decision.to_dict()), ex=300)

            return decision
        except Exception as e:
            logger.error("Agent analysis failed for %s: %s", symbol, e)
            return TradingDecision(
                {
                    "action": "HOLD",
                    "symbol": symbol,
                    "confidence": 0.0,
                    "reasoning": f"Analysis failed: {e}",
                }
            )

    async def scan_watchlist(self, symbols: Optional[List[str]] = None) -> List[TradingDecision]:
        """Scan all watchlist symbols and return ranked trading decisions."""
        if not self._is_initialized:
            await self.initialize()

        symbols = symbols or settings.watchlist_symbols
        logger.info("[SCAN] Scanning %d symbols...", len(symbols))

        # First check overall market condition
        market_context = await self._get_market_context()

        # Batched analysis to avoid AI API rate limits (e.g., Gemini 15 RPM)
        decisions = []
        batch_size = 3
        for i in range(0, len(symbols), batch_size):
            batch_symbols = symbols[i : i + batch_size]
            logger.info("Processing scan batch: %s", batch_symbols)
            tasks = [self.analyze_symbol(sym) for sym in batch_symbols]

            batch_results = await asyncio.gather(*tasks, return_exceptions=True)
            decisions.extend(batch_results)

            if i + batch_size < len(symbols):
                await asyncio.sleep(3.0)
        valid = [d for d in decisions if isinstance(d, TradingDecision)]

        # Sort by confidence (highest first)
        valid.sort(key=lambda d: d.confidence, reverse=True)
        tradeable = [d for d in valid if d.is_tradeable]
        logger.info("[OK] Scan complete: %d/%d tradeable signals", len(tradeable), len(valid))
        return valid

    async def manage_positions(self, open_positions: List[Dict]) -> List[TradingDecision]:
        """
        Position management: check trailing stops, take partial profits, exit signals.
        The agent decides whether to hold, scale-out, or exit each position.
        """
        if not open_positions:
            return []

        if not self._is_initialized:
            await self.initialize()

        decisions = []
        for pos in open_positions:
            symbol = pos.get("tradingsymbol", "")
            qty = pos.get("quantity", 0)
            avg_price = pos.get("average_price", 0)
            ltp = pos.get("last_price", avg_price)
            pnl_pct = ((ltp - avg_price) / avg_price * 100) if avg_price else 0

            query = (
                f"I hold {qty} shares of {symbol} bought at â‚¹{avg_price:.2f}. "
                f"Current price is â‚¹{ltp:.2f} (P&L: {pnl_pct:+.2f}%). "
                f"Analyze if I should HOLD, book partial profit (EXIT_PARTIAL), or SELL all. "
                f"Check if any stop loss or trailing stop has been hit. "
                f"Consider technical reversal signals. Output JSON decision."
            )
            decision = await self.analyze_symbol(symbol)
            decision.symbol = symbol
            decision.quantity = qty
            decisions.append(decision)
        return decisions

    async def generate_intraday_plan(self) -> Dict[str, Any]:
        """
        Morning planning: Generate the day's trading plan based on
        pre-market data, overnight news, and market outlook.
        """
        if not self._is_initialized:
            await self.initialize()

        query = (
            "Generate today's intraday trading plan. "
            "1. First, call `get_global_macro_context` and analyze the US market bias (Dow & Nasdaq balanced). "
            "2. Analyze Nifty/BankNifty gap open and direction based on global cues. "
            "3. Identify top 3 stocks for intraday trading from the watchlist. "
            "4. For each: entry zone, target, and stop loss. "
            "5. Suggest overall market bias (bullish/bearish/sideways). "
            "6. Risk warning for the day. "
            "Output structured JSON plan including a `global_setup` summary."
        )
        result = await asyncio.to_thread(self._agent_executor.invoke, {"input": query})
        return {
            "plan": result.get("output", ""),
            "generated_at": datetime.now().isoformat(),
        }

    async def auto_create_strategy(self, market_condition: str) -> Dict[str, Any]:
        """
        Self-making strategy: Agent creates a new strategy based on
        current market conditions and recent performance data.
        """
        if not self._is_initialized:
            await self.initialize()

        query = (
            f"Market condition: {market_condition}. "
            f"Analyze recent trade history from knowledge base and identify patterns. "
            f"Design an optimal trading strategy specifically for current conditions. "
            f"Include: strategy name, type, parameters, entry/exit rules, "
            f"position sizing, risk management. Format as JSON strategy config."
        )
        result = await asyncio.to_thread(self._agent_executor.invoke, {"input": query})
        return {
            "strategy": result.get("output", ""),
            "market_condition": market_condition,
            "created_at": datetime.now().isoformat(),
        }

    async def chat(self, message: str, session_id: str = "") -> str:
        """Interactive RAG chat â€” user can ask about markets, positions, strategies."""
        if not self._is_initialized:
            await self.initialize()
        result = await asyncio.to_thread(self._agent_executor.invoke, {"input": message})
        return result.get("output", "I couldn't process that request.")

    # â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    #  Internal helpers
    # â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _parse_decision(self, raw_output: str, symbol: str, exchange: str) -> TradingDecision:
        """Extract JSON decision from LLM output."""
        import re

        # Try to find JSON block in output
        json_match = re.search(r'\{[^{}]*"action"[^{}]*\}', raw_output, re.DOTALL)
        if json_match:
            try:
                data = json.loads(json_match.group())
                return TradingDecision(data)
            except json.JSONDecodeError:
                pass
        # Fallback: parse action from text
        action = "HOLD"
        for kw in ["BUY", "SELL", "EXIT", "HOLD"]:
            if kw in raw_output.upper():
                action = kw
                break
        return TradingDecision(
            {
                "action": action,
                "symbol": symbol,
                "exchange": exchange,
                "confidence": 0.4,
                "reasoning": raw_output[:500],
            }
        )

    async def _get_market_context(self) -> str:
        """Get Nifty/BankNifty context for overall bias."""
        try:
            from backend.app.services.zerodha_service import zerodha_service

            indices = zerodha_service.get_nifty_indices()
            nifty = indices.get("NSE:NIFTY 50", {})
            bank = indices.get("NSE:NIFTY BANK", {})
            vix = indices.get("NSE:INDIA VIX", {})
            return (
                f"Nifty50: {nifty.get('last_price', 'N/A')} (change: {nifty.get('net_change', 'N/A')}), "
                f"BankNifty: {bank.get('last_price', 'N/A')}, "
                f"India VIX: {vix.get('last_price', 'N/A')}"
            )
        except Exception:
            return "Market indices unavailable"

    def get_decision_history(self, limit: int = 50) -> List[Dict]:
        return [d.to_dict() for d in self._decision_history[-limit:]]

    async def _audit_decision(self, decision: TradingDecision, context: str) -> Dict[str, Any]:
        """
        Consensus Committee: Runs multiple specialized sub-audits.
        - Sentiment Sentinel
        - Value Guardian
        - Risk Officer (Hard Stop)
        """
        if not self._validator_llm:
            return {
                "status": "SKIPPED",
                "reasoning": "No validator active",
                "score": 1.0,
            }

        if not settings.COMMITTEE_AUDIT:
            return await self._run_single_audit(decision, context)

        # Run specialized audits in Parallel (Latency Optimization)
        # We now add the CORRELATION specialist to check portfolio exposure.
        tasks = [
            self._run_specialist_audit("SENTIMENT", decision, context),
            self._run_specialist_audit("VALUE", decision, context),
            self._run_specialist_audit("RISK", decision, context),
            self._run_specialist_audit("CORRELATION", decision, context),
        ]

        sentiment, value, risk, correlation = await asyncio.gather(*tasks)

        # Consensus Logic
        scores = [
            sentiment["score"],
            value["score"],
            risk["score"],
            correlation["score"],
        ]
        avg_score = sum(scores) / len(scores)

        # Hard Stops: If Risk or Correlation reject, the trade is BLOCKED.
        status = "APPROVED" if avg_score > 0.7 else "NEUTRAL"

        blockers = []
        if risk["status"] == "REJECTED":
            blockers.append("RISK")
        if correlation["status"] == "REJECTED":
            blockers.append("CORRELATION")

        if blockers:
            status = "REJECTED"
            avg_score = min(avg_score, 0.4)
            logger.warning(
                "[AUDIT] Trade REJECTED by specialized blockers: %s",
                ", ".join(blockers),
            )

        reasoning = (
            f"Sent: {sentiment['reasoning']} | Val: {value['reasoning']} | "
            f"Risk: {risk['reasoning']} | Corr: {correlation['reasoning']}"
        )

        return {
            "status": status,
            "score": avg_score,
            "reasoning": reasoning,
            "sentiment_consensus": sentiment["score"],
            "value_consensus": value["score"],
            "risk_consensus": risk["score"],
            "correlation_consensus": correlation["score"],
        }

    async def _run_specialist_audit(self, role: str, decision: TradingDecision, context: str) -> Dict:
        """Run a single pass for a specialized auditor role."""
        prompts = {
            "SENTIMENT": "You are the 'News Sentinel'. Target: Maximize Profit by avoiding traps. Detect earnings/sentiment shifts. Respond ONLY as JSON.",
            "VALUE": "You are the 'Value Guardian'. Target: Minimize Loss. Check PE, ROE, Debt. Reject 'Value Traps'. Respond ONLY as JSON.",
            "RISK": f"You are the 'Risk Officer'. Target: Maximize Margin & Sanitize SL. MANDATORY: Ensure SL > 1.5x ATR ({settings.ATR_STOP_MULTIPLIER}x multiplier). Is Risk/Reward > 2? Respond ONLY as JSON.",
            "CORRELATION": "You are the 'Correlation Auditor'. Target: Prevent Sector Over-Concentration. Current Portfolio Exposure is provided in CONTEXT. REJECT if this trade puts us >25% in one sector. Respond ONLY as JSON.",
        }

        prompt = f"""{prompts.get(role)}
        PROPOSAL: {decision.action} {decision.symbol} on {decision.exchange}
        REASONING: {decision.reasoning}
        CONTEXT: {context[:800]}

        RESPOND ONLY AS JSON:
        {{
            "status": "APPROVED" | "REJECTED" | "NEUTRAL",
            "score": 0.0 to 1.0,
            "reasoning": "1-sentence finding"
        }}
        """
        try:
            from langchain_core.messages import HumanMessage

            response = await asyncio.to_thread(self._validator_llm.invoke, [HumanMessage(content=prompt)])
            import re

            content = response.content if hasattr(response, "content") else str(response)
            match = re.search(r"\{.*\}", content, re.DOTALL)
            if match:
                return json.loads(match.group())
            return {
                "status": "NEUTRAL",
                "reasoning": f"{role} audit failed parsing",
                "score": 0.5,
            }
        except Exception as e:
            return {"status": "ERROR", "reasoning": str(e), "score": 0.0}

    async def _run_single_audit(self, decision: TradingDecision, context: str) -> Dict:
        # Original single audit logic (kept for fallback)
        audit_prompt = f"""Review trade proposal for {decision.symbol}. Reasoning: {decision.reasoning}. Context: {context[:500]}
        RESPOND ONLY AS JSON: {{"status": "APPROVED" | "REJECTED", "score": 0.0-1.0, "reasoning": "..."}}"""
        from langchain.schema import HumanMessage

        response = await asyncio.to_thread(self._validator_llm.invoke, [HumanMessage(content=audit_prompt)])
        import re

        match = re.search(
            r"\{.*\}",
            response.content if hasattr(response, "content") else str(response),
            re.DOTALL,
        )
        return json.loads(match.group()) if match else {"status": "NEUTRAL", "reasoning": "failed", "score": 0.5}

    def _apply_dynamic_risk_scaling(self, decision: TradingDecision):
        """
        Scale position size using a Safe (Half) Kelly Criterion based on AI Consensus Score.
        Capped to prevent AI hallucination over-sizing.
        """
        score = decision.consensus_score

        if score < 0.6:
            multiplier = 0.0  # Committee Reject
            decision.is_proposal = True
        else:
            # Approximate Win Probability (W) using Consensus Score (capped 0.5 to 0.95)
            W = max(0.5, min(score, 0.95))
            # Assume base Risk/Reward (R) of 2.0 (enforced by Risk Auditor)
            R = 2.0

            # Kelly Formula: K = W - ((1 - W) / R)
            kelly_pct = W - ((1 - W) / R)

            # Use Half-Kelly for safety
            half_kelly = kelly_pct / 2.0

            # Map Half-Kelly (which maxes around 0.36) to a multiplier (0.0 to 1.0)
            # We scale it so a perfect score (K=0.36) equals 1.0x of the originally requested size.
            multiplier = min(1.0, max(0.1, half_kelly * 2.7))

        old_qty = decision.quantity
        decision.quantity = int(old_qty * multiplier) if multiplier > 0 else 0

        if multiplier < 1.0:
            decision.reasoning += f" [SAFE KELLY SCALED: {multiplier*100:.0f}% size (Score: {score:.2f})]"

        logger.info(
            "[RISK] Safe Kelly Scaling %s quantity: %d -> %d (committee_score=%.2f, mult=%.2f)",
            decision.symbol,
            old_qty,
            decision.quantity,
            score,
            multiplier,
        )

    async def perform_auto_diagnosis(self, trigger_reason: str = "Manual Check") -> str:
        """
        Runs the diagnostic toolkit and uses the LLM to explain the results.
        Proactively triggered by the orchestrator during trading failures.
        """
        logger.info("ðŸ› ï¸ Running AI Self-Diagnosis: %s", trigger_reason)

        try:
            # 1. Get raw technical diagnostics
            raw_report = self.toolkit.get_system_diagnostics()

            # 2. Use Gemini to analyze the report and logs
            prompt = f"""
            You are the AlgoAgent Self-Diagnosis system.

            UNEXPECTED BEHAVIOR TRIGGERED: {trigger_reason}

            SYSTEM DIAGNOSTIC DATA:
            {raw_report}

            TASK:
            Analyze the connectivity status, orchestrator state, and the RECENT LOGS provided.
            Identify the ROOT CAUSE of the failure/anomaly.
            Explain it in simple, human-friendly terms.
            Provide a step-by-step solution for the user to fix it (e.g., 'Re-login to Zerodha', 'Increase Margin', 'Check Internet').

            FORMAT:
            Keep it concise but detailed regarding the solution. Use emojis for clarity.
            """

            response = await self._agent_executor.ainvoke({"input": prompt})
            explanation = response.get("output", "Could not generate diagnostic explanation.")

            # Send to logs
            logger.warning(f"AI DIAGNOSTIC RESULT: {explanation}")

            return explanation

        except Exception as e:
            err_msg = f"Self-diagnosis failed: {str(e)}"
            logger.error(err_msg)
            return err_msg


# Singleton
trading_agent = TradingAgent()
