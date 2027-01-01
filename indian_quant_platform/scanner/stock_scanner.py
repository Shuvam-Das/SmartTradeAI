"""Stock Scanner for Indian Equities.

Scans watchlists and broad NSE universes across multi-factor dimensions:
Price action, volume expansion, trend alignment, momentum, and volatility.
Ranks candidate opportunities with transparent, explainable scores (0-100)
and strict avoidance of look-ahead bias.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional
import pandas as pd

from indian_quant_platform.config.settings import settings
from indian_quant_platform.data.market_engine import MarketDataEngine
from indian_quant_platform.data.models import MarketRegime, SignalType, TradeSignal
from indian_quant_platform.indicators.technical import calculate_all_indicators
from indian_quant_platform.scanner.regime import MarketRegimeDetector

logger = logging.getLogger(__name__)


@dataclass
class ScanResult:
    """Detailed multi-factor analysis outcome for a single stock."""
    symbol: str
    timestamp: datetime
    current_price: float
    change_pct: float
    volume: float
    rvol: float
    regime: MarketRegime
    regime_confidence: float
    regime_explanation: str
    
    # Quantitative Scores (0 - 100)
    composite_score: float
    trend_score: float
    momentum_score: float
    volume_score: float
    volatility_score: float
    
    # Key Indicators
    ema9: float
    ema20: float
    ema50: float
    ema200: float
    rsi14: float
    macd_hist: float
    atr14: float
    bb_pct_b: float
    adx14: float
    
    # Actionable Setup
    candidate_signal: SignalType
    horizon: str
    htf_confluence: str
    accumulation_pct: float
    suggested_entry: float
    suggested_stop_loss: float
    suggested_target: float
    risk_reward_ratio: float
    explanation: str
    score_breakdown: Dict[str, float] = field(default_factory=dict)


class StockScanner:
    """Orchestrates comprehensive scanning and ranking of Indian equities."""

    def __init__(self, market_engine: Optional[MarketDataEngine] = None) -> None:
        self.market_engine = market_engine or MarketDataEngine()
        self.regime_detector = MarketRegimeDetector()

    def scan_symbol(self, symbol: str, lookback_days: int = 365, timeframe: Optional[str] = None) -> Optional[ScanResult]:
        """Performs full quantitative scan on a single stock."""
        try:
            tf = timeframe or settings.scan_timeframe
            df = self.market_engine.get_historical_dataframe(symbol, lookback_days=lookback_days, timeframe=tf)
            if df.empty or len(df) < 50:
                logger.warning(f"Insufficient data to scan {symbol} ({len(df)} bars)")
                return None

            # Calculate all indicators
            df_ind = calculate_all_indicators(df)
            latest = df_ind.iloc[-1]
            prev = df_ind.iloc[-2]

            price = float(latest["close"])
            prev_close = float(prev["close"])
            change_pct = ((price - prev_close) / prev_close) * 100.0

            # 1. Market Regime
            regime, reg_conf, reg_expl, _ = self.regime_detector.detect_regime(df_ind)

            # 2. Key Indicator Values
            ema9 = float(latest.get("ema9", price))
            ema20 = float(latest.get("ema20", price))
            ema50 = float(latest.get("ema50", price))
            ema200 = float(latest.get("ema200", price))
            rsi = float(latest.get("rsi14", 50.0))
            macd_hist = float(latest.get("macd_hist", 0.0))
            prev_macd_hist = float(prev.get("macd_hist", 0.0))
            atr = float(latest.get("atr14", price * 0.015))
            rvol = float(latest.get("rvol", 1.0))
            bb_pct_b = float(latest.get("bb_pct_b", 0.5))
            adx = float(latest.get("adx14", 20.0))
            di_plus = float(latest.get("di_plus", 20.0))
            di_minus = float(latest.get("di_minus", 20.0))
            vol = float(latest.get("volume", 0.0))

            # 3. Factor Scores (0 - 25 each, totaling 100)
            # Trend Score (25 pts): MA stacking and price position
            trend_pts = 0.0
            if price > ema20:
                trend_pts += 6.25
            if ema20 > ema50:
                trend_pts += 6.25
            if price > ema200:
                trend_pts += 6.25
            if adx > 22 and di_plus > di_minus:
                trend_pts += 6.25

            # Momentum Score (25 pts): RSI in bull zone, MACD expansion
            mom_pts = 0.0
            if 48.0 <= rsi <= 68.0:
                mom_pts += 12.5  # Ideal bullish continuation zone
            elif rsi > 68.0:
                mom_pts += 6.0   # Strong but slightly stretched
            elif 35.0 <= rsi < 48.0:
                mom_pts += 4.0
            elif rsi < 30.0:
                mom_pts += 10.0  # Oversold mean reversion potential

            if macd_hist > 0:
                mom_pts += 6.25
            if macd_hist > prev_macd_hist:
                mom_pts += 6.25

            # Volume Score (25 pts): RVOL and volume health
            vol_pts = 0.0
            if rvol >= 1.5:
                vol_pts += 25.0
            elif rvol >= 1.2:
                vol_pts += 18.0
            elif rvol >= 1.0:
                vol_pts += 12.0
            else:
                vol_pts += max(0.0, rvol * 10.0)

            # Volatility & Risk-Reward Score (25 pts)
            volat_pts = 0.0
            atr_pct = (atr / price) * 100.0
            if 1.0 <= atr_pct <= 3.0:
                volat_pts += 12.5  # Healthy trading volatility
            elif atr_pct < 1.0:
                volat_pts += 7.0   # Low volatility
            else:
                volat_pts += 4.0   # High volatility risk

            if 0.3 <= bb_pct_b <= 0.8:
                volat_pts += 12.5
            elif bb_pct_b < 0.2:
                volat_pts += 10.0  # Deep discount
            else:
                volat_pts += 5.0

            composite_score = round(trend_pts + mom_pts + vol_pts + volat_pts, 1)

            # 4. Candidate Trade Setup Logic
            stop_dist = atr * settings.risk.atr_stop_multiplier
            target_dist = atr * settings.risk.atr_profit_multiplier
            rr_ratio = round(target_dist / (stop_dist + 1e-10), 2)

            candidate_signal = SignalType.NO_TRADE
            reasons = []

            # Bullish criteria
            if (
                composite_score >= 65.0
                and price > ema50
                and rsi > 45.0
                and macd_hist > 0
                and rvol >= 1.0
            ):
                candidate_signal = SignalType.BUY
                reasons.append(f"High composite opportunity score ({composite_score:.1f}/100)")
                reasons.append(f"Price ₹{price:.2f} confirmed above 50 EMA with expanding MACD histogram")
                reasons.append(f"RVOL {rvol:.2f} confirms institutional participation")
            # Bearish criteria
            elif (
                composite_score < 35.0
                and price < ema50
                and rsi < 45.0
                and macd_hist < 0
                and di_minus > di_plus
            ):
                candidate_signal = SignalType.SELL
                reasons.append(f"Weak composite score ({composite_score:.1f}/100) in bearish regime")
                reasons.append(f"Price ₹{price:.2f} below 50 EMA with negative momentum")
            else:
                candidate_signal = SignalType.NO_TRADE
                reasons.append(f"Neutral score ({composite_score:.1f}/100); market regime {regime.value}")

            suggested_entry = round(price, 2)
            suggested_sl = round(price - stop_dist if candidate_signal == SignalType.BUY else price + stop_dist, 2)
            suggested_tgt = round(price + target_dist if candidate_signal == SignalType.BUY else price - target_dist, 2)

            explanation = "; ".join(reasons)

            # Classify investment horizon: LONG_TERM (macro 50/200 EMA trend) vs SHORT_TERM (swing/intraday)
            if (tf == "1d") and (price > ema200 and ema50 > ema200 and adx >= 20.0):
                horizon = "LONG_TERM"
            elif (tf == "1d") and (price < ema200 and ema50 < ema200 and adx >= 20.0):
                horizon = "LONG_TERM"
            else:
                horizon = "SHORT_TERM"

            # Institutional Accumulation / Delivery Proxy (CLV * RVOL normalized 0-100%)
            c_high = float(latest["high"])
            c_low = float(latest["low"])
            clv = ((price - c_low) / (c_high - c_low)) if c_high > c_low else 0.5
            accumulation_pct = round(min(100.0, max(0.0, clv * 70.0 + min(rvol, 2.0) * 15.0)), 1)

            # Multi-Timeframe Confluence (compare intraday setup against Daily 50 EMA)
            htf_confluence = "ALIGNED"
            if tf != "1d":
                try:
                    df_daily = self.market_engine.get_historical_dataframe(symbol, lookback_days=180, timeframe="1d")
                    if not df_daily.empty and len(df_daily) >= 50:
                        d_ind = calculate_all_indicators(df_daily)
                        d_last = d_ind.iloc[-1]
                        d_bull = float(d_last["close"]) > float(d_last.get("ema50", d_last["close"]))
                        if (candidate_signal == SignalType.BUY and not d_bull) or (candidate_signal == SignalType.SELL and d_bull):
                            htf_confluence = "DIVERGENT"
                            candidate_signal = SignalType.NO_TRADE
                            explanation = f"Intraday signal suppressed (DIVERGENT from Daily 50 EMA trend). {explanation}"
                except Exception:
                    htf_confluence = "UNKNOWN"

            return ScanResult(
                symbol=symbol,
                timestamp=latest.name if isinstance(latest.name, datetime) else datetime.now(),
                current_price=round(price, 2),
                change_pct=round(change_pct, 2),
                volume=round(vol, 0),
                rvol=round(rvol, 2),
                regime=regime,
                regime_confidence=reg_conf,
                regime_explanation=reg_expl,
                composite_score=composite_score,
                trend_score=round(trend_pts, 1),
                momentum_score=round(mom_pts, 1),
                volume_score=round(vol_pts, 1),
                volatility_score=round(volat_pts, 1),
                ema9=round(ema9, 2),
                ema20=round(ema20, 2),
                ema50=round(ema50, 2),
                ema200=round(ema200, 2),
                rsi14=round(rsi, 1),
                macd_hist=round(macd_hist, 2),
                atr14=round(atr, 2),
                bb_pct_b=round(bb_pct_b, 2),
                adx14=round(adx, 1),
                candidate_signal=candidate_signal,
                horizon=horizon,
                htf_confluence=htf_confluence,
                accumulation_pct=accumulation_pct,
                suggested_entry=suggested_entry,
                suggested_stop_loss=suggested_sl,
                suggested_target=suggested_tgt,
                risk_reward_ratio=rr_ratio,
                explanation=explanation,
                score_breakdown={
                    "trend": round(trend_pts, 1),
                    "momentum": round(mom_pts, 1),
                    "volume": round(vol_pts, 1),
                    "volatility": round(volat_pts, 1),
                },
            )
        except Exception as e:
            logger.error(f"Error scanning {symbol}: {e}", exc_info=True)
            return None

    def scan_universe(
        self,
        symbols: Optional[List[str]] = None,
        min_score: float = 0.0,
        timeframe: Optional[str] = None,
    ) -> List[ScanResult]:
        """Scans multiple stocks in parallel/sequence, ranked by composite opportunity score."""
        universe = symbols or settings.watchlist
        results: List[ScanResult] = []

        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = {pool.submit(self.scan_symbol, sym, 365, timeframe): sym for sym in universe}
            for fut in as_completed(futures):
                try:
                    res = fut.result()
                    if res and res.composite_score >= min_score:
                        results.append(res)
                except Exception as exc:
                    logger.debug(f"Parallel scan skipped symbol: {exc}")

        # Sort descending by composite score
        results.sort(key=lambda x: x.composite_score, reverse=True)
        return results
