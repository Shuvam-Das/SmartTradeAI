"""Unit tests for Indian regulatory brokerage calculator and risk management."""

import unittest
from datetime import datetime

from indian_quant_platform.config.settings import settings
from indian_quant_platform.data.models import OrderSide, SignalType, TradeSignal, MarketRegime, VirtualPosition, PositionStatus
from indian_quant_platform.paper_trading.brokerage import IndianBrokerageCalculator
from indian_quant_platform.paper_trading.portfolio import VirtualPortfolioManager
from indian_quant_platform.paper_trading.risk_manager import RiskManager


class TestRiskAndBrokerage(unittest.TestCase):

    def setUp(self):
        self.calc_delivery = IndianBrokerageCalculator(is_intraday=False)
        self.calc_intraday = IndianBrokerageCalculator(is_intraday=True)
        self.portfolio = VirtualPortfolioManager()
        # Reset portfolio state for isolated test
        self.portfolio.positions.clear()
        self.portfolio.cash_balance = 1000000.0
        self.portfolio.initial_capital = 1000000.0
        self.portfolio.realized_pnl = 0.0
        self.portfolio.day_start_equity = 1000000.0
        self.portfolio.peak_equity = 1000000.0
        self.risk_mgr = RiskManager(portfolio=self.portfolio)

    def test_brokerage_cap_rule(self):
        # 0.03% on ₹1,00,000 is ₹30, which should be capped at ₹20
        fees = self.calc_delivery.calculate_fees(price=1000.0, quantity=100, side=OrderSide.BUY)
        self.assertEqual(fees.brokerage, 20.0)

        # 0.03% on ₹10,000 is ₹3, which is under ₹20 cap
        fees_small = self.calc_delivery.calculate_fees(price=100.0, quantity=100, side=OrderSide.BUY)
        self.assertEqual(fees_small.brokerage, 3.0)

    def test_stt_delivery_vs_intraday(self):
        price, qty = 2000.0, 50  # Turnover ₹1,00,000
        # Delivery: 0.1% on buy = ₹100
        fee_del = self.calc_delivery.calculate_fees(price, qty, OrderSide.BUY)
        self.assertEqual(fee_del.stt, 100.0)

        # Intraday: 0% STT on BUY
        fee_intra_buy = self.calc_intraday.calculate_fees(price, qty, OrderSide.BUY)
        self.assertEqual(fee_intra_buy.stt, 0.0)

        # Intraday: 0.025% STT on SELL = ₹25
        fee_intra_sell = self.calc_intraday.calculate_fees(price, qty, OrderSide.SELL)
        self.assertEqual(fee_intra_sell.stt, 25.0)

    def test_risk_rejection_no_trade_signal(self):
        sig = TradeSignal(
            symbol="TCS.NS",
            strategy_name="trend",
            timestamp=datetime.now(),
            signal_type=SignalType.NO_TRADE,
            confidence_score=0.0,
            current_price=3500.0,
            suggested_entry=3500.0,
            suggested_stop_loss=3500.0,
            suggested_target=3500.0,
            reason="No trade condition",
            market_regime=MarketRegime.SIDEWAYS,
        )
        res = self.risk_mgr.evaluate_signal_pre_trade(sig, atr=50.0)
        self.assertFalse(res.is_approved)
        self.assertEqual(res.approved_quantity, 0)

    def test_position_sizing_respects_risk_budget(self):
        price = 2000.0
        sl = 1950.0  # ₹50 stop distance
        sig = TradeSignal(
            symbol="INFY.NS",
            strategy_name="breakout",
            timestamp=datetime.now(),
            signal_type=SignalType.BUY,
            confidence_score=80.0,
            current_price=price,
            suggested_entry=price,
            suggested_stop_loss=sl,
            suggested_target=2150.0,
            reason="Breakout test",
            market_regime=MarketRegime.BULLISH_TREND,
        )
        # Risk 1.0% of ₹10,00,000 equity = ₹10,000.
        # Quantity = ₹10,000 / ₹50 = 200 shares.
        res = self.risk_mgr.evaluate_signal_pre_trade(sig, atr=30.0)
        self.assertTrue(res.is_approved)
        self.assertEqual(res.approved_quantity, 200)

    def test_duplicate_position_suppression(self):
        # Create a mock valid position object
        now = datetime.now()
        self.portfolio.positions["TCS.NS"] = VirtualPosition(
            symbol="TCS.NS",
            side=OrderSide.BUY,
            quantity=10,
            average_price=3500.0,
            current_price=3500.0,
            stop_loss=3400.0,
            target_price=3700.0,
            unrealized_pnl=0.0,
            realized_pnl=0.0,
            max_favorable_excursion=0.0,
            max_adverse_excursion=0.0,
            opened_at=now,
            updated_at=now,
            status=PositionStatus.OPEN,
        )
        sig = TradeSignal(
            symbol="TCS.NS",
            strategy_name="momentum",
            timestamp=datetime.now(),
            signal_type=SignalType.BUY,
            confidence_score=80.0,
            current_price=3500.0,
            suggested_entry=3500.0,
            suggested_stop_loss=3400.0,
            suggested_target=3700.0,
            reason="Duplicate test",
            market_regime=MarketRegime.BULLISH_TREND,
        )
        res = self.risk_mgr.evaluate_signal_pre_trade(sig, atr=50.0)
        self.assertFalse(res.is_approved)
        self.assertIn("Duplicate Position Suppression", res.rejection_reason)
        del self.portfolio.positions["TCS.NS"]


if __name__ == "__main__":
    unittest.main()
