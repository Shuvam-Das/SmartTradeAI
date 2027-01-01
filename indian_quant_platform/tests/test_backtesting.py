"""Unit tests for Backtesting Engine and Walk-Forward Validator."""

import unittest
from indian_quant_platform.backtesting.engine import BacktestEngine
from indian_quant_platform.backtesting.walk_forward import WalkForwardValidator
from indian_quant_platform.data.market_engine import MarketDataEngine
from indian_quant_platform.strategies.strategy_lab import StrategyLab


class TestBacktesting(unittest.TestCase):

    def setUp(self):
        self.engine = MarketDataEngine()
        self.engine.set_active_adapter("mock")
        self.df = self.engine.get_historical_dataframe("RELIANCE.NS", lookback_days=300)
        self.lab = StrategyLab()
        self.strat = self.lab.get_strategy("trend_following")
        self.bt = BacktestEngine(initial_capital=1000000.0)

    def test_backtest_execution_and_metrics(self):
        res = self.bt.run_backtest(self.strat, self.df, "RELIANCE.NS")
        m = res.metrics
        self.assertEqual(m.initial_capital, 1000000.0)
        self.assertEqual(len(res.equity_curve), len(res.drawdown_curve))
        self.assertGreaterEqual(m.total_fees_paid, 0.0)
        self.assertGreaterEqual(m.win_rate_pct, 0.0)
        self.assertLessEqual(m.win_rate_pct, 100.0)

    def test_walk_forward_overfit_guardrail(self):
        wfv = WalkForwardValidator()
        card = wfv.validate_strategy(self.strat, self.df, "RELIANCE.NS")
        self.assertIsNotNone(card.verdict)
        self.assertGreaterEqual(card.overfit_penalty_score, 0.0)


if __name__ == "__main__":
    unittest.main()
