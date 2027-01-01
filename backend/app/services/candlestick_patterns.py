"""
Candlestick Pattern Detection
Uses pure pandas — no TA-Lib required.
Detects: Doji, Hammer, Shooting Star, Engulfing, Morning/Evening Star,
         Harami, Three White Soldiers, Three Black Crows, Marubozu.
"""

from __future__ import annotations

from typing import List, Optional
import pandas as pd
import numpy as np


def _body(df: pd.DataFrame) -> pd.Series:
    return (df["close"] - df["open"]).abs()


def _upper_shadow(df: pd.DataFrame) -> pd.Series:
    return df["high"] - df[["open", "close"]].max(axis=1)


def _lower_shadow(df: pd.DataFrame) -> pd.Series:
    return df[["open", "close"]].min(axis=1) - df["low"]


def _range(df: pd.DataFrame) -> pd.Series:
    return df["high"] - df["low"]


def detect_patterns(df: pd.DataFrame, lookback: int = 3) -> List[str]:
    """
    Detect candlestick patterns on the most recent `lookback` candles.
    df must have columns: open, high, low, close
    Returns list of detected pattern names (most recent first).
    """
    if len(df) < 3:
        return []

    df = df.tail(5).copy().reset_index(drop=True)
    df.columns = [c.lower() for c in df.columns]

    open_ = df["open"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    close = df["close"].astype(float)

    body = (close - open_).abs()
    rng = high - low
    upper_shadow = high - pd.concat([open_, close], axis=1).max(axis=1)
    lower_shadow = pd.concat([open_, close], axis=1).min(axis=1) - low

    patterns: List[str] = []
    last = -1  # most recent candle

    # ── Single-candle patterns ─────────────────────────────────────────────────

    # Doji — body < 10% of range
    if rng.iloc[last] > 0 and body.iloc[last] / rng.iloc[last] < 0.1:
        if close.iloc[last] > close.iloc[-2]:
            patterns.append("DOJI_BULLISH")
        else:
            patterns.append("DOJI_BEARISH")

    # Hammer — small body on top, long lower shadow (>= 2x body), little upper shadow
    if (
        body.iloc[last] > 0
        and lower_shadow.iloc[last] >= 2 * body.iloc[last]
        and upper_shadow.iloc[last] <= 0.3 * body.iloc[last]
        and rng.iloc[last] > 0
    ):
        if close.iloc[last] >= open_.iloc[last]:  # bullish hammer
            patterns.append("HAMMER")

    # Shooting Star — small body on bottom, long upper shadow (>= 2x body)
    if (
        body.iloc[last] > 0
        and upper_shadow.iloc[last] >= 2 * body.iloc[last]
        and lower_shadow.iloc[last] <= 0.3 * body.iloc[last]
    ):
        if close.iloc[last] < open_.iloc[last]:  # bearish
            patterns.append("SHOOTING_STAR")

    # Marubozu — full-body candle, tiny shadows
    if rng.iloc[last] > 0 and body.iloc[last] / rng.iloc[last] >= 0.9:
        if close.iloc[last] > open_.iloc[last]:
            patterns.append("BULLISH_MARUBOZU")
        else:
            patterns.append("BEARISH_MARUBOZU")

    # Spinning Top – small body in middle, similar shadows
    if rng.iloc[last] > 0 and body.iloc[last] / rng.iloc[last] < 0.3:
        if not any(p in patterns for p in ["DOJI_BULLISH", "DOJI_BEARISH"]):
            patterns.append("SPINNING_TOP")

    # ── Two-candle patterns ────────────────────────────────────────────────────
    if len(df) >= 2:
        prev = -2

        # Bullish Engulfing
        if (
            close.iloc[prev] < open_.iloc[prev]  # prev: red
            and close.iloc[last] > open_.iloc[last]  # curr: green
            and open_.iloc[last] <= close.iloc[prev]  # curr opens below prev close
            and close.iloc[last] >= open_.iloc[prev]  # curr closes above prev open
        ):
            patterns.append("BULLISH_ENGULFING")

        # Bearish Engulfing
        if (
            close.iloc[prev] > open_.iloc[prev]  # prev: green
            and close.iloc[last] < open_.iloc[last]  # curr: red
            and open_.iloc[last] >= close.iloc[prev]  # curr opens above prev close
            and close.iloc[last] <= open_.iloc[prev]  # curr closes below prev open
        ):
            patterns.append("BEARISH_ENGULFING")

        # Bullish Harami
        if (
            body.iloc[prev] > body.iloc[last] * 2
            and close.iloc[prev] < open_.iloc[prev]  # prev: big red
            and close.iloc[last] > open_.iloc[last]  # curr: small green inside prev body
            and close.iloc[last] < open_.iloc[prev]
            and open_.iloc[last] > close.iloc[prev]
        ):
            patterns.append("BULLISH_HARAMI")

        # Bearish Harami
        if (
            body.iloc[prev] > body.iloc[last] * 2
            and close.iloc[prev] > open_.iloc[prev]  # prev: big green
            and close.iloc[last] < open_.iloc[last]  # curr: small red inside prev body
            and close.iloc[last] > open_.iloc[prev]
            and open_.iloc[last] < close.iloc[prev]
        ):
            patterns.append("BEARISH_HARAMI")

        # Piercing Line
        if (
            close.iloc[prev] < open_.iloc[prev]
            and close.iloc[last] > open_.iloc[last]
            and open_.iloc[last] < low.iloc[prev]
            and close.iloc[last] > (open_.iloc[prev] + close.iloc[prev]) / 2
        ):
            patterns.append("PIERCING_LINE")

        # Dark Cloud Cover
        if (
            close.iloc[prev] > open_.iloc[prev]
            and close.iloc[last] < open_.iloc[last]
            and open_.iloc[last] > high.iloc[prev]
            and close.iloc[last] < (open_.iloc[prev] + close.iloc[prev]) / 2
        ):
            patterns.append("DARK_CLOUD_COVER")

    # ── Three-candle patterns ──────────────────────────────────────────────────
    if len(df) >= 3:
        c1, c2, c3 = -3, -2, -1  # oldest to newest

        # Morning Star
        if (
            close.iloc[c1] < open_.iloc[c1]  # first: red
            and body.iloc[c2] < body.iloc[c1] * 0.3  # second: small body (star)
            and close.iloc[c3] > open_.iloc[c3]  # third: green
            and close.iloc[c3] > (open_.iloc[c1] + close.iloc[c1]) / 2
        ):
            patterns.append("MORNING_STAR")

        # Evening Star
        if (
            close.iloc[c1] > open_.iloc[c1]  # first: green
            and body.iloc[c2] < body.iloc[c1] * 0.3  # second: small body
            and close.iloc[c3] < open_.iloc[c3]  # third: red
            and close.iloc[c3] < (open_.iloc[c1] + close.iloc[c1]) / 2
        ):
            patterns.append("EVENING_STAR")

        # Three White Soldiers
        if (
            all(
                [
                    close.iloc[i] > open_.iloc[i]
                    and close.iloc[i] > close.iloc[i - 1]
                    and open_.iloc[i] < close.iloc[i - 1]
                    for i in [c2, c3]
                ]
            )
            and close.iloc[c1] > open_.iloc[c1]
        ):
            patterns.append("THREE_WHITE_SOLDIERS")

        # Three Black Crows
        if (
            all(
                [
                    close.iloc[i] < open_.iloc[i]
                    and close.iloc[i] < close.iloc[i - 1]
                    and open_.iloc[i] > close.iloc[i - 1]
                    for i in [c2, c3]
                ]
            )
            and close.iloc[c1] < open_.iloc[c1]
        ):
            patterns.append("THREE_BLACK_CROWS")

    return patterns


def get_pattern_description(pattern: str) -> dict:
    """Return human-readable description and bias for a pattern."""
    descriptions = {
        "HAMMER": {
            "desc": "Bullish reversal — buyers overwhelmed sellers after a decline",
            "bias": "BULLISH",
            "strength": "STRONG",
        },
        "SHOOTING_STAR": {
            "desc": "Bearish reversal — sellers pushed back strongly at the high",
            "bias": "BEARISH",
            "strength": "STRONG",
        },
        "BULLISH_ENGULFING": {
            "desc": "Strong bullish reversal — green candle completely engulfs previous red",
            "bias": "BULLISH",
            "strength": "VERY_STRONG",
        },
        "BEARISH_ENGULFING": {
            "desc": "Strong bearish reversal — red candle completely engulfs previous green",
            "bias": "BEARISH",
            "strength": "VERY_STRONG",
        },
        "MORNING_STAR": {
            "desc": "3-candle bullish reversal — star at the bottom signals buyers taking control",
            "bias": "BULLISH",
            "strength": "VERY_STRONG",
        },
        "EVENING_STAR": {
            "desc": "3-candle bearish reversal — star at top signals sellers taking control",
            "bias": "BEARISH",
            "strength": "VERY_STRONG",
        },
        "DOJI_BULLISH": {
            "desc": "Indecision with bullish context — potential reversal from downtrend",
            "bias": "BULLISH",
            "strength": "MODERATE",
        },
        "DOJI_BEARISH": {
            "desc": "Indecision with bearish context — potential reversal from uptrend",
            "bias": "BEARISH",
            "strength": "MODERATE",
        },
        "THREE_WHITE_SOLDIERS": {
            "desc": "3 consecutive bullish candles — very strong uptrend continuation",
            "bias": "BULLISH",
            "strength": "VERY_STRONG",
        },
        "THREE_BLACK_CROWS": {
            "desc": "3 consecutive bearish candles — strong downtrend continuation",
            "bias": "BEARISH",
            "strength": "VERY_STRONG",
        },
        "BULLISH_MARUBOZU": {
            "desc": "Full bullish body — buyers in complete control, strong momentum",
            "bias": "BULLISH",
            "strength": "STRONG",
        },
        "BEARISH_MARUBOZU": {
            "desc": "Full bearish body — sellers in complete control, strong momentum",
            "bias": "BEARISH",
            "strength": "STRONG",
        },
        "PIERCING_LINE": {
            "desc": "Bullish reversal — penetrates more than half of previous red candle",
            "bias": "BULLISH",
            "strength": "MODERATE",
        },
        "DARK_CLOUD_COVER": {
            "desc": "Bearish reversal — penetrates more than half of previous green candle",
            "bias": "BEARISH",
            "strength": "MODERATE",
        },
        "BULLISH_HARAMI": {
            "desc": "Bullish reversal signal — small candle within previous large bearish candle",
            "bias": "BULLISH",
            "strength": "MODERATE",
        },
        "BEARISH_HARAMI": {
            "desc": "Bearish reversal signal — small candle within previous large bullish candle",
            "bias": "BEARISH",
            "strength": "MODERATE",
        },
        "SPINNING_TOP": {
            "desc": "Market indecision — neither bulls nor bears in control",
            "bias": "NEUTRAL",
            "strength": "WEAK",
        },
    }
    return descriptions.get(pattern, {"desc": "Unknown pattern", "bias": "NEUTRAL", "strength": "WEAK"})
