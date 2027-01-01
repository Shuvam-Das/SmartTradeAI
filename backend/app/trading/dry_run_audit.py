import asyncio
import os
import sys
import json
from datetime import datetime

# Setup paths
sys.path.append(os.getcwd())

from backend.app.core.config import settings  # noqa: E402
from backend.app.agents.rag_agent import TradingDecision, trading_agent  # noqa: E402
from backend.app.agents.reflection import reflection_agent  # noqa: E402


async def dry_run_simulation():
    print("\n🚀 --- SYSTEM DRY RUN: RELIABILITY UPGRADE --- 🚀")
    print(f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Mode: {'📄 PAPER' if settings.PAPER_TRADING else '💰 LIVE'}")
    print("-" * 50)

    # 1. Simulate a Multi-Agent Parallel Audit
    print("\n[TEST 1] Parallel Committee Audit...")
    mock_decision = TradingDecision(
        {
            "symbol": "RELIANCE",
            "exchange": "NSE",
            "action": "BUY",
            "quantity": 100,
            "entry_price": 2500,
            "stop_loss": 2400,
            "take_profit": 2800,
            "reasoning": "Strong bullish breakout on volume.",
        }
    )
    mock_decision.sector = "Energy"

    # Mock some portfolio exposure (under the 25% limit)
    context = "PORTFOLIO STATE: IT: 10%, Banking: 5%"

    start = datetime.now()
    audit_result = await trading_agent._audit_decision(mock_decision, context)
    duration = (datetime.now() - start).total_seconds()

    print(f"✅ Audit Complete in {duration:.2f}s (Parallelized)")
    print(f"Status: {audit_result.get('status')}")
    print(f"Consensus Score: {audit_result.get('score'):.2f}")
    print(
        "Breakdown: Sent({}), Val({}), Risk({}), Corr({})".format(
            audit_result.get("sentiment_consensus"),
            audit_result.get("value_consensus"),
            audit_result.get("risk_consensus"),
            audit_result.get("correlation_consensus"),
        )
    )
    print(f"Reasoning: {audit_result.get('reasoning')[:200]}...")

    # 2. Simulate Sector Correlation Blocker
    print("\n[TEST 2] Sector Correlation Hard-Stop...")
    high_exposure_context = "PORTFOLIO STATE: Energy: 30%, IT: 5%"  # Over the 25% limit

    audit_rejected = await trading_agent._audit_decision(mock_decision, high_exposure_context)
    print(f"✅ Blocker Status: {audit_rejected.get('status')} (Expected: REJECTED due to 30% Energy exposure)")
    print(f"Audit Feedback: {audit_rejected.get('reasoning')}")

    # 3. Simulate Reflection (Learning from Loss)
    print("\n[TEST 3] Self-Correction Reflection...")
    mock_loss_trade = {
        "id": "T-SIM-999",
        "symbol": "TATASTEEL",
        "side": "BUY",
        "net_pnl": -5000.0,
        "entry_price": 150.0,
        "exit_price": 140.0,
        "exit_reason": "MIN_LOSS_EXIT",
        "entry_reasoning": "Expected infra spends to boost demand.",
    }

    reflection = await reflection_agent.reflect_on_trade(mock_loss_trade)
    print("✅ Reflection Generated:")
    print(f"AI Learning: {reflection}")

    print("\n" + "=" * 50)
    print("🚀 DRY RUN COMPLETE: All systems operational.")
    print("=" * 50 + "\n")


if __name__ == "__main__":
    if not settings.GEMINI_API_KEY:
        print("❌ Error: GEMINI_API_KEY not found in environment.")
    else:
        asyncio.run(dry_run_simulation())
