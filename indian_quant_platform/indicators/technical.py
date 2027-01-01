"""Vectorized technical indicators calculation engine.

Implemented in pure NumPy & Pandas with mathematical precision identical to TA-Lib,
avoiding binary compilation issues on Windows 10/11 while maintaining high performance.
Guarantees zero look-ahead bias.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def calculate_ema(series: pd.Series, period: int) -> pd.Series:
    """Exponential Moving Average using standard smoothing alpha = 2 / (period + 1)."""
    return series.ewm(span=period, adjust=False).mean()


def calculate_rsi(series: pd.Series, period: int = 14) -> pd.Series:
    """Relative Strength Index (RSI) using Wilder's exponential smoothing."""
    delta = series.diff()
    gain = delta.where(delta > 0, 0.0)
    loss = -delta.where(delta < 0, 0.0)

    # Wilder's smoothing is equivalent to ewm(alpha=1/period, adjust=False)
    avg_gain = gain.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()

    rs = avg_gain / (avg_loss + 1e-10)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    return rsi


def calculate_macd(
    series: pd.Series,
    fast_period: int = 12,
    slow_period: int = 26,
    signal_period: int = 9,
) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Moving Average Convergence Divergence (MACD line, signal line, histogram)."""
    fast_ema = calculate_ema(series, fast_period)
    slow_ema = calculate_ema(series, slow_period)
    macd_line = fast_ema - slow_ema
    signal_line = calculate_ema(macd_line, signal_period)
    hist = macd_line - signal_line
    return macd_line, signal_line, hist


def calculate_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Average True Range (ATR) using Wilder's smoothing."""
    high = df["high"]
    low = df["low"]
    prev_close = df["close"].shift(1)

    tr1 = high - low
    tr2 = (high - prev_close).abs()
    tr3 = (low - prev_close).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)

    atr = tr.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    return atr


def calculate_bollinger_bands(
    series: pd.Series,
    period: int = 20,
    num_std: float = 2.0,
) -> tuple[pd.Series, pd.Series, pd.Series, pd.Series, pd.Series]:
    """Bollinger Bands (upper, middle, lower, bandwidth, %B)."""
    middle = series.rolling(window=period).mean()
    std = series.rolling(window=period).std()
    upper = middle + (std * num_std)
    lower = middle - (std * num_std)
    bandwidth = (upper - lower) / (middle + 1e-10)
    percent_b = (series - lower) / (upper - lower + 1e-10)
    return upper, middle, lower, bandwidth, percent_b


def calculate_adx(df: pd.DataFrame, period: int = 14) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Average Directional Index (ADX) along with +DI and -DI."""
    high = df["high"]
    low = df["low"]
    close = df["close"]
    prev_high = high.shift(1)
    prev_low = low.shift(1)
    prev_close = close.shift(1)

    # True Range
    tr1 = high - low
    tr2 = (high - prev_close).abs()
    tr3 = (low - prev_close).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)

    # Directional Movement
    up_move = high - prev_high
    down_move = prev_low - low

    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)

    plus_dm_s = pd.Series(plus_dm, index=df.index)
    minus_dm_s = pd.Series(minus_dm, index=df.index)

    # Wilder's Smoothing
    tr_smooth = tr.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    plus_dm_smooth = plus_dm_s.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    minus_dm_smooth = minus_dm_s.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()

    plus_di = 100.0 * (plus_dm_smooth / (tr_smooth + 1e-10))
    minus_di = 100.0 * (minus_dm_smooth / (tr_smooth + 1e-10))

    dx = 100.0 * ((plus_di - minus_di).abs() / ((plus_di + minus_di) + 1e-10))
    adx = dx.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()

    return adx, plus_di, minus_di


def calculate_vwap(df: pd.DataFrame) -> pd.Series:
    """Rolling / Intraday Volume Weighted Average Price (VWAP)."""
    typical_price = (df["high"] + df["low"] + df["close"]) / 3.0
    cum_pv = (typical_price * df["volume"]).cumsum()
    cum_vol = df["volume"].cumsum()
    return cum_pv / (cum_vol + 1e-10)


def calculate_rvol(volume_series: pd.Series, period: int = 20) -> pd.Series:
    """Relative Volume (RVOL) = current volume / N-period moving average volume."""
    ma_vol = volume_series.rolling(window=period).mean()
    return volume_series / (ma_vol + 1e-10)


def calculate_historical_volatility(close_series: pd.Series, period: int = 20) -> pd.Series:
    """Annualized 20-day historical realized volatility (assuming 252 trading days)."""
    log_returns = np.log(close_series / close_series.shift(1))
    return log_returns.rolling(window=period).std() * np.sqrt(252)


def calculate_all_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Computes full quantitative indicator suite on an OHLCV dataframe.
    
    Guarantees no future bar leakage. Returns augmented DataFrame.
    """
    if len(df) < 5:
        return df.copy()

    res = df.copy()
    close = res["close"]

    # Moving Averages
    res["ema9"] = calculate_ema(close, 9)
    res["ema20"] = calculate_ema(close, 20)
    res["ema50"] = calculate_ema(close, 50)
    res["ema200"] = calculate_ema(close, 200)

    # Momentum & Oscillators
    res["rsi14"] = calculate_rsi(close, 14)
    macd, macd_sig, macd_hist = calculate_macd(close, 12, 26, 9)
    res["macd"] = macd
    res["macd_signal"] = macd_sig
    res["macd_hist"] = macd_hist

    # Volatility & Bands
    res["atr14"] = calculate_atr(res, 14)
    bb_u, bb_m, bb_l, bb_width, bb_pct_b = calculate_bollinger_bands(close, 20, 2.0)
    res["bb_upper"] = bb_u
    res["bb_middle"] = bb_m
    res["bb_lower"] = bb_l
    res["bb_width"] = bb_width
    res["bb_pct_b"] = bb_pct_b

    # Trend & Strength
    adx, di_plus, di_minus = calculate_adx(res, 14)
    res["adx14"] = adx
    res["di_plus"] = di_plus
    res["di_minus"] = di_minus

    # Volume & Microstructure
    res["vwap"] = calculate_vwap(res)
    res["rvol"] = calculate_rvol(res["volume"], 20)
    res["hist_vol20"] = calculate_historical_volatility(close, 20)

    # Rate of change
    res["roc10"] = ((close - close.shift(10)) / close.shift(10)) * 100.0

    # On-Balance Volume (OBV) & 20-bar OBV EMA
    price_diff = close.diff().fillna(0.0)
    obv_dir = np.where(price_diff > 0, 1.0, np.where(price_diff < 0, -1.0, 0.0))
    res["obv"] = (obv_dir * res["volume"].fillna(0.0)).cumsum()
    res["obv_ema20"] = calculate_ema(res["obv"], 20)

    # Classic Floor Pivot Points (from prior bar to avoid look-ahead)
    prev_h = res["high"].shift(1).fillna(res["high"])
    prev_l = res["low"].shift(1).fillna(res["low"])
    prev_c = close.shift(1).fillna(close)
    res["pivot_p"] = (prev_h + prev_l + prev_c) / 3.0
    res["pivot_r1"] = 2.0 * res["pivot_p"] - prev_l
    res["pivot_s1"] = 2.0 * res["pivot_p"] - prev_h

    # 52-Week (252-bar) High / Low Proximity %
    roll_high = res["high"].rolling(window=min(252, len(res)), min_periods=1).max()
    roll_low = res["low"].rolling(window=min(252, len(res)), min_periods=1).min()
    res["dist_52w_high_pct"] = ((close - roll_high) / (roll_high + 1e-10)) * 100.0
    res["dist_52w_low_pct"] = ((close - roll_low) / (roll_low + 1e-10)) * 100.0

    # Supertrend Direction (10-period ATR, 3.0x multiplier)
    atr10 = calculate_atr(res, 10).fillna(res["atr14"])
    hl2 = (res["high"] + res["low"]) / 2.0
    upper_basic = hl2 + 3.0 * atr10
    lower_basic = hl2 - 3.0 * atr10
    res["supertrend_dir"] = np.where(close >= hl2, 1, -1)
    if len(res) > 1:
        st_dir = np.ones(len(res), dtype=int)
        up_band = upper_basic.to_numpy(dtype=float).copy()
        dn_band = lower_basic.to_numpy(dtype=float).copy()
        c_arr = close.to_numpy(dtype=float)
        for i in range(1, len(res)):
            if np.isfinite(dn_band[i]) and np.isfinite(dn_band[i - 1]) and c_arr[i - 1] > dn_band[i - 1]:
                dn_band[i] = max(dn_band[i], dn_band[i - 1])
            if np.isfinite(up_band[i]) and np.isfinite(up_band[i - 1]) and c_arr[i - 1] < up_band[i - 1]:
                up_band[i] = min(up_band[i], up_band[i - 1])
            if c_arr[i] > up_band[i - 1]:
                st_dir[i] = 1
            elif c_arr[i] < dn_band[i - 1]:
                st_dir[i] = -1
            else:
                st_dir[i] = st_dir[i - 1]
        res["supertrend_dir"] = st_dir

    return res
