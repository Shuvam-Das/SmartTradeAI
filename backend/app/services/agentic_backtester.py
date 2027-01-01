import asyncio
import logging
from typing import Dict, Any, List
import pandas as pd
from datetime import datetime

from backend.app.core.config import settings
from backend.app.services.zerodha_service import zerodha_service

logger = logging.getLogger("agentic_backtester")


class AgenticBacktester:
    def __init__(self):
        # We use a lightweight LLM instance to avoid importing the heavy global RAG agent
        from langchain_google_genai import ChatGoogleGenerativeAI

        self.llm = ChatGoogleGenerativeAI(
            model=settings.GEMINI_MODEL,
            temperature=0.2,
            google_api_key=settings.GEMINI_API_KEY,
        )

    async def run_simulation(
        self,
        symbol: str,
        from_date: str,
        to_date: str,
        initial_capital: float = 100000.0,
    ) -> Dict[str, Any]:
        """Run an AI agent simulation over historical data. Max 30 days."""
        logger.info(
            "[SANDBOX] Starting Agentic Backtest for %s (%s to %s)",
            symbol,
            from_date,
            to_date,
        )

        # 1. Fetch Historical Data
        token = zerodha_service.get_instrument_token(symbol, "NSE")
        if token:
            raw = zerodha_service.get_historical_data(token, from_date, to_date, "day")
            df = pd.DataFrame(raw)
        else:
            import yfinance as yf

            df = yf.download(f"{symbol}.NS", start=from_date, end=to_date, progress=False)
            df.columns = [c.lower() for c in df.columns]

        if df is None or df.empty:
            return {"error": "No historical data found for backtest"}

        # Limit to 30 days to prevent API limit breach
        if len(df) > 30:
            df = df.iloc[-30:]
            logger.warning("[SANDBOX] Truncated backtest to 30 days to protect API limits.")

        close_prices = df["close"] if "close" in df.columns else df.iloc[:, 3]

        cash = initial_capital
        holdings = 0
        entry_price = 0.0
        trades = []

        # 2. Daily Simulation Loop
        for i in range(5, len(df)):
            current_date = str(df.index[i].date()) if hasattr(df.index[i], "date") else str(df.index[i][:10])
            price = float(close_prices.iloc[i])

            # Simple context slice for the LLM
            recent_prices = close_prices.iloc[i - 5 : i + 1].tolist()
            trend = "UP" if recent_prices[-1] > recent_prices[0] else "DOWN"

            prompt = f"""
            You are an algorithmic trading AI. Today is {current_date}.
            The stock {symbol} closed at {price}.
            The last 5 days closing prices are: {recent_prices}. The short term trend is {trend}.
            Your current position: {holdings} shares.

            Analyze this price action. Should we BUY, SELL, or HOLD?
            Respond strictly in JSON format: {{"action": "BUY" | "SELL" | "HOLD", "reasoning": "your brief reason"}}
            """

            try:
                from langchain_core.messages import HumanMessage
                import json
                import re

                # Call Gemini
                response = await asyncio.to_thread(self.llm.invoke, [HumanMessage(content=prompt)])
                content = response.content if hasattr(response, "content") else str(response)

                # Parse JSON
                match = re.search(r"\{.*\}", content, re.DOTALL)
                decision = json.loads(match.group()) if match else {"action": "HOLD"}
                action = decision.get("action", "HOLD").upper()
                reasoning = decision.get("reasoning", "No reason provided")

                logger.info(
                    "[SANDBOX] %s - AI Decision: %s (Price: %s)",
                    current_date,
                    action,
                    price,
                )

                # Execute logic
                if action == "BUY" and holdings == 0:
                    qty = int(cash / price)
                    if qty > 0:
                        holdings = qty
                        entry_price = price
                        cash -= qty * price
                        trades.append(
                            {
                                "date": current_date,
                                "type": "BUY",
                                "price": price,
                                "qty": qty,
                                "reasoning": reasoning,
                            }
                        )

                elif action == "SELL" and holdings > 0:
                    pnl = (price - entry_price) * holdings
                    cash += holdings * price
                    trades.append(
                        {
                            "date": current_date,
                            "type": "SELL",
                            "price": price,
                            "qty": holdings,
                            "pnl": pnl,
                            "reasoning": reasoning,
                        }
                    )
                    holdings = 0

                # Rate Limit Protection
                await asyncio.sleep(3)

            except Exception as e:
                logger.error("[SANDBOX] Error on day %s: %s", current_date, e)
                await asyncio.sleep(3)
                continue

        # 3. Finalize Metrics
        final_val = cash + (holdings * float(close_prices.iloc[-1]))
        total_return = ((final_val - initial_capital) / initial_capital) * 100
        win_trades = [t for t in trades if t.get("pnl", 0) > 0]
        win_rate = len(win_trades) / (len([t for t in trades if t["type"] == "SELL"]) or 1)

        return {
            "symbol": symbol,
            "days_simulated": len(df) - 5,
            "initial_capital": initial_capital,
            "final_capital": round(final_val, 2),
            "total_return_pct": round(total_return, 2),
            "win_rate_pct": round(win_rate * 100, 2),
            "total_trades": len(trades),
            "trade_log": trades,
        }


agentic_backtester = AgenticBacktester()
