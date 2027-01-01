"""Feature Engineering Pipeline for Machine Learning Research.

Extracts normalized, leak-free predictive features from technical indicators
and defines forward-looking classification targets with transaction cost threshold.
Strictly eliminates look-ahead bias.
"""

from __future__ import annotations

from typing import List, Tuple
import numpy as np
import pandas as pd

from indian_quant_platform.indicators.technical import calculate_all_indicators

FEATURE_COLUMNS: List[str] = [
    "feat_price_to_ema20",
    "feat_ema20_to_ema50",
    "feat_ema50_to_ema200",
    "feat_rsi_norm",
    "feat_macd_hist_atr",
    "feat_bb_pct_b",
    "feat_bb_width",
    "feat_adx_norm",
    "feat_di_spread",
    "feat_rvol",
    "feat_hist_vol",
    "feat_roc10",
]


class FeaturePipeline:
    """Transforms raw OHLCV series into stationary, normalized ML features and targets."""

    def __init__(self, target_horizon_bars: int = 5, min_return_threshold: float = 0.015) -> None:
        self.horizon = target_horizon_bars
        self.min_return_thresh = min_return_threshold  # 1.5% target return (covers round-trip costs)

    def extract_features(self, df_ohlcv: pd.DataFrame) -> pd.DataFrame:
        """Computes standardized predictive features using only historical bar data."""
        if len(df_ohlcv) < 50:
            return pd.DataFrame()

        df = calculate_all_indicators(df_ohlcv)
        close = df["close"]
        atr = df["atr14"].replace(0, np.nan)

        feats = pd.DataFrame(index=df.index)

        # 1. Trend & Structure
        feats["feat_price_to_ema20"] = (close - df["ema20"]) / (df["ema20"] + 1e-10)
        feats["feat_ema20_to_ema50"] = (df["ema20"] - df["ema50"]) / (df["ema50"] + 1e-10)
        feats["feat_ema50_to_ema200"] = (df["ema50"] - df["ema200"]) / (df["ema200"] + 1e-10)

        # 2. Oscillators & Momentum
        feats["feat_rsi_norm"] = (df["rsi14"] - 50.0) / 50.0  # Normalized to [-1, 1]
        feats["feat_macd_hist_atr"] = df["macd_hist"] / (atr + 1e-10)
        feats["feat_roc10"] = df["roc10"] / 100.0

        # 3. Volatility & Bands
        feats["feat_bb_pct_b"] = df["bb_pct_b"] - 0.5  # Centered around 0
        feats["feat_bb_width"] = df["bb_width"]
        feats["feat_hist_vol"] = df["hist_vol20"]

        # 4. Directional Strength & Volume
        feats["feat_adx_norm"] = df["adx14"] / 100.0
        feats["feat_di_spread"] = (df["di_plus"] - df["di_minus"]) / 100.0
        feats["feat_rvol"] = df["rvol"] - 1.0  # Centered around 0

        # Clip extreme outliers to prevent gradient explosion
        feats = feats.clip(-5.0, 5.0)
        return feats

    def create_dataset(
        self,
        df_ohlcv: pd.DataFrame,
    ) -> Tuple[pd.DataFrame, pd.Series]:
        """Generates aligned feature matrix X and target label vector Y.
        
        Target Y_t:
        1 if Close_{t+horizon} / Close_t - 1 > min_return_threshold, else 0.
        """
        feats = self.extract_features(df_ohlcv)
        if feats.empty:
            return pd.DataFrame(), pd.Series()

        close = df_ohlcv["close"]
        # Forward return over target horizon
        forward_returns = (close.shift(-self.horizon) - close) / close
        labels = (forward_returns > self.min_return_thresh).astype(int)

        # Drop the last 'horizon' rows where future target is unknown
        valid_mask = ~forward_returns.isna()
        X = feats.loc[valid_mask].dropna()
        y = labels.loc[X.index]

        return X, y
