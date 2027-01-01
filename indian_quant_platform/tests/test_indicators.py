"""Unit tests for quantitative technical indicators."""

import unittest
import numpy as np
import pandas as pd

from indian_quant_platform.indicators.technical import (
    calculate_adx,
    calculate_all_indicators,
    calculate_atr,
    calculate_bollinger_bands,
    calculate_ema,
    calculate_macd,
    calculate_rsi,
    calculate_rvol,
)


class TestIndicators(unittest.TestCase):

    def setUp(self):
        # Generate 100 days of deterministic test OHLCV data
        rng = np.random.default_rng(123)
        dates = pd.date_range("2025-01-01", periods=100, freq="B")
        close = 1000.0 + np.cumsum(rng.normal(1.0, 15.0, 100))
        high = close + rng.uniform(2.0, 10.0, 100)
        low = close - rng.uniform(2.0, 10.0, 100)
        c_open = low + (high - low) * 0.5
        volume = rng.uniform(500000, 2000000, 100)

        self.df = pd.DataFrame({
            "open": c_open,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
        }, index=dates)

    def test_ema_calculation(self):
        ema20 = calculate_ema(self.df["close"], 20)
        self.assertEqual(len(ema20), 100)
        self.assertFalse(ema20.isna().any())
        # EMA should follow close price trend
        self.assertTrue(abs(ema20.iloc[-1] - self.df["close"].iloc[-1]) < 200.0)

    def test_rsi_bounds(self):
        rsi = calculate_rsi(self.df["close"], 14)
        valid_rsi = rsi.dropna()
        self.assertTrue((valid_rsi >= 0.0).all())
        self.assertTrue((valid_rsi <= 100.0).all())

    def test_macd_relationship(self):
        macd, signal, hist = calculate_macd(self.df["close"], 12, 26, 9)
        self.assertEqual(len(macd), 100)
        # By definition, hist = macd - signal
        diff = (macd - signal) - hist
        self.assertTrue((diff.abs() < 1e-6).all())

    def test_atr_positive(self):
        atr = calculate_atr(self.df, 14)
        valid_atr = atr.dropna()
        self.assertTrue((valid_atr > 0).all())

    def test_bollinger_bands_ordering(self):
        upper, middle, lower, bandwidth, pct_b = calculate_bollinger_bands(self.df["close"], 20, 2.0)
        valid_idx = upper.dropna().index
        self.assertTrue((upper.loc[valid_idx] >= middle.loc[valid_idx]).all())
        self.assertTrue((middle.loc[valid_idx] >= lower.loc[valid_idx]).all())
        self.assertTrue((bandwidth.loc[valid_idx] >= 0).all())

    def test_adx_bounds(self):
        adx, di_plus, di_minus = calculate_adx(self.df, 14)
        valid_adx = adx.dropna()
        self.assertTrue((valid_adx >= 0.0).all())
        self.assertTrue((valid_adx <= 100.0).all())

    def test_calculate_all_indicators_shape(self):
        res = calculate_all_indicators(self.df)
        expected_cols = [
            "ema9", "ema20", "ema50", "ema200", "rsi14",
            "macd", "macd_signal", "macd_hist", "atr14",
            "bb_upper", "bb_middle", "bb_lower", "adx14", "rvol",
        ]
        for col in expected_cols:
            self.assertIn(col, res.columns)


if __name__ == "__main__":
    unittest.main()
