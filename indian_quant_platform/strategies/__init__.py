"""Strategies package."""
from indian_quant_platform.strategies.base import BaseStrategy
from indian_quant_platform.strategies.trend_following import TrendFollowingStrategy
from indian_quant_platform.strategies.ema_crossover import EMACrossoverStrategy
from indian_quant_platform.strategies.momentum import MomentumStrategy
from indian_quant_platform.strategies.breakout import BreakoutStrategy
from indian_quant_platform.strategies.mean_reversion import MeanReversionStrategy
from indian_quant_platform.strategies.rsi_research import RSIResearchStrategy
from indian_quant_platform.strategies.volume_confirmed import VolumeConfirmedStrategy
from indian_quant_platform.strategies.volatility_adjusted import VolatilityAdjustedStrategy
from indian_quant_platform.strategies.regime_based import RegimeBasedStrategy
from indian_quant_platform.strategies.strategy_lab import StrategyLab

__all__ = [
    "BaseStrategy",
    "TrendFollowingStrategy",
    "EMACrossoverStrategy",
    "MomentumStrategy",
    "BreakoutStrategy",
    "MeanReversionStrategy",
    "RSIResearchStrategy",
    "VolumeConfirmedStrategy",
    "VolatilityAdjustedStrategy",
    "RegimeBasedStrategy",
    "StrategyLab",
]
