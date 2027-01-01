"""Unit tests for Strategy Lab and 9 research strategies."""

import unittest
from indian_quant_platform.data.market_engine import MarketDataEngine
from indian_quant_platform.data.models import SignalType
from indian_quant_platform.strategies.strategy_lab import StrategyLab


class TestStrategies(unittest.TestCase):

    def setUp(self):
        self.engine = MarketDataEngine()
        self.engine.set_active_adapter("mock")
        self.df = self.engine.get_historical_dataframe("RELIANCE.NS", lookback_days=180)
        self.lab = StrategyLab()

    def test_all_nine_strategies_registered(self):
        names = self.lab.list_strategy_names()
        expected = [
            "trend_following",
            "ema_crossover",
            "momentum",
            "breakout",
            "mean_reversion",
            "rsi_research",
            "volume_confirmed",
            "volatility_adjusted",
            "regime_based",
        ]
        self.assertGreaterEqual(len(names), 10)
        self.assertIn("custom_builder", names)
        for exp in expected:
            self.assertIn(exp, names)

    def test_strategy_signal_structure(self):
        for name in self.lab.list_strategy_names():
            strat = self.lab.get_strategy(name)
            sig = strat.generate_latest_signal(self.df, "RELIANCE.NS")
            self.assertIn(sig.signal_type, [SignalType.BUY, SignalType.SELL, SignalType.NO_TRADE])
            self.assertGreaterEqual(sig.confidence_score, 0.0)
            self.assertLessEqual(sig.confidence_score, 100.0)
            self.assertGreater(sig.current_price, 0.0)
            self.assertIsNotNone(sig.reason)



    def test_custom_strategy_builder_api(self):
        from fastapi.testclient import TestClient
        from indian_quant_platform.web.api import app, market_engine

        market_engine.set_active_adapter("mock")
        client = TestClient(app)
        res = client.post("/api/strategies/custom", json={
            "trend_ema": 50,
            "min_rsi": 40.0,
            "max_rsi": 75.0,
            "min_rvol": 0.5,
            "min_adx": 10.0,
            "require_macd_positive": False,
            "atr_mult_sl": 2.0,
            "atr_mult_tp": 3.5
        })
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], "UPDATED")
        self.assertIn("results", res.json())
        if res.json()["results"]:
            first = res.json()["results"][0]
            self.assertIn("stop_loss", first)
            self.assertIn("risk_reward", first)
            self.assertIn("suggested_qty", first)
            self.assertIn("max_risk_inr", first)



    def test_auto_generate_strategy_endpoint(self):
        from fastapi.testclient import TestClient
        from indian_quant_platform.web.api import app, market_engine
        market_engine.set_active_adapter("mock")
        client = TestClient(app)
        resp = client.post("/api/strategies/auto-generate", json={"symbol": "RELIANCE.NS", "lookback_days": 365})
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertIn("selected_profile", body)
        self.assertIn("parameters", body)
        self.assertIn("rationale", body)
        self.assertIn("latest_context", body)
        self.assertIn("supertrend", body["latest_context"])
        self.assertIn("pivot_s1", body["latest_context"])
        self.assertIn("dist_52w_high_pct", body["latest_context"])

if __name__ == "__main__":
    unittest.main()
