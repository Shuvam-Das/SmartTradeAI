import asyncio
import os
import sys

# Add backend to path
sys.path.append(os.getcwd())


async def test_consensus():
    # Set dummy keys to avoid auth errors during initialization
    os.environ["GEMINI_API_KEY"] = "mock_key"
    os.environ["USE_MULTI_AGENT_CONSENSUS"] = "True"
    os.environ["VALIDATOR_PROVIDER"] = "GEMMA_OLLAMA"

    from backend.app.agents.rag_agent import trading_agent
    from backend.app.agents.rag_agent import TradingDecision

    print("--- Initializing Trading Agent ---")
    await trading_agent.initialize()

    # Mock a decision
    mock_decision = TradingDecision(
        {
            "action": "BUY",
            "symbol": "RELIANCE",
            "exchange": "NSE",
            "confidence": 0.8,
            "reasoning": "Strong breakout on weekly charts.",
        }
    )

    print("--- Testing Audit Logic (Expected to fail/skip if Ollama not running) ---")
    audit_context = "Current price 2500, previous close 2450. Nifty is bullish."
    result = await trading_agent._audit_decision(mock_decision, audit_context)

    print(f"Audit Result: {result}")

    if result["status"] == "ERROR":
        print("Note: Audit failed as expected (Connection refused for Ollama)")
    else:
        print("Audit logic executed successfully")


if __name__ == "__main__":
    asyncio.run(test_consensus())
