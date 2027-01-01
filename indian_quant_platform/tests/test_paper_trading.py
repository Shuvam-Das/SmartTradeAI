"""Unit tests for Paper-Trading Execution Engine and Position Lifecycle."""

import unittest
from datetime import datetime
from indian_quant_platform.data.models import MarketRegime, OrderSide, SignalType, TradeSignal
from indian_quant_platform.paper_trading.execution_engine import EngineState, PaperExecutionEngine


class TestPaperTrading(unittest.TestCase):

    def setUp(self):
        self.engine = PaperExecutionEngine()
        # Reset portfolio
        self.engine.portfolio.positions.clear()
        self.engine.portfolio.cash_balance = 1000000.0
        self.engine.portfolio.realized_pnl = 0.0
        self.engine.set_state(EngineState.RUNNING)

    def test_open_position_and_balance_deduction(self):
        initial_cash = self.engine.portfolio.cash_balance
        sig = TradeSignal(
            symbol="TITAN.NS",
            strategy_name="breakout",
            timestamp=datetime.now(),
            signal_type=SignalType.BUY,
            confidence_score=85.0,
            current_price=3000.0,
            suggested_entry=3000.0,
            suggested_stop_loss=2900.0,
            suggested_target=3200.0,
            reason="Test breakout",
            market_regime=MarketRegime.BULLISH_TREND,
        )
        order = self.engine.process_signal(sig, atr=40.0)
        self.assertIsNotNone(order)
        self.assertEqual(order.status.value, "FILLED")
        self.assertIn("TITAN.NS", self.engine.portfolio.positions)
        self.assertLess(self.engine.portfolio.cash_balance, initial_cash)

    def test_emergency_stop_liquidates_all(self):
        # Open a position first
        sig = TradeSignal(
            symbol="SBIN.NS",
            strategy_name="trend_following",
            timestamp=datetime.now(),
            signal_type=SignalType.BUY,
            confidence_score=90.0,
            current_price=800.0,
            suggested_entry=800.0,
            suggested_stop_loss=760.0,
            suggested_target=880.0,
            reason="Test trend",
            market_regime=MarketRegime.BULLISH_TREND,
        )
        self.engine.process_signal(sig, atr=20.0)
        self.assertGreater(len(self.engine.portfolio.positions), 0)

        res = self.engine.emergency_stop()
        self.assertEqual(res["status"], "EMERGENCY_STOPPED")
        self.assertEqual(len(self.engine.portfolio.positions), 0)
        self.assertEqual(self.engine.state, EngineState.EMERGENCY_STOPPED)



    def test_trailing_stop_tightens_and_never_widens(self):
        sig = TradeSignal(
            symbol="TCS.NS",
            strategy_name="momentum",
            timestamp=datetime.now(),
            signal_type=SignalType.BUY,
            confidence_score=85.0,
            current_price=4000.0,
            suggested_entry=4000.0,
            suggested_stop_loss=3900.0,
            suggested_target=4200.0,
            reason="Test trailing stop",
            market_regime=MarketRegime.BULLISH_TREND,
        )
        self.engine.process_signal(sig, atr=40.0)
        new_sl = self.engine.update_trailing_stop("TCS.NS", 4150.0, trail_pct=0.015)
        self.assertIsNotNone(new_sl)
        self.assertGreater(new_sl, 3900.0)
        widen_sl = self.engine.update_trailing_stop("TCS.NS", 4100.0, trail_pct=0.015)
        self.assertIsNone(widen_sl)
        self.assertEqual(self.engine.portfolio.positions["TCS.NS"].stop_loss, new_sl)


if __name__ == "__main__":
    unittest.main()
