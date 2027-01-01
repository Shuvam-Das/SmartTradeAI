try:
    from prometheus_client import Gauge, Counter
except ImportError:
    class _NoOpMetric:
        def __init__(self, *args, **kwargs):
            pass
        def labels(self, *args, **kwargs):
            return self
        def set(self, *args, **kwargs):
            pass
        def inc(self, *args, **kwargs):
            pass
    Gauge = _NoOpMetric  # type: ignore
    Counter = _NoOpMetric  # type: ignore

# ── Metrics ────────────────────────────────────────────────────────────────────

# Portfolio health
METRIC_PORTFOLIO_VALUE = Gauge("portfolio_total_value", "Current total portfolio value")

# Agent performance
METRIC_AGENT_CONFIDENCE = Gauge("agent_consensus_score", "Last agent consensus score", ["symbol"])

# Execution tracking
METRIC_TRADE_COUNT = Counter("trades_executed_total", "Total trades executed", ["action", "symbol"])
METRIC_API_LATENCY = Gauge("kite_api_latency_seconds", "Latency of the last Kite API call", ["operation"])
