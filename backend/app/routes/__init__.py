from backend.app.routes import (
    auth_routes,
    trade_routes,
    portfolio_routes,
    ai_routes,
    market_routes,
)
from backend.app.routes import (
    kite_auth_routes,
    strategy_routes,
    backtest_routes,
    control_routes,
)
from backend.app.routes import (
    screener_routes,
    alerts_routes,
    options_routes,
    analytics_routes,
    webhook_routes,
    journal_routes,
)

__all__ = [
    "auth_routes",
    "trade_routes",
    "portfolio_routes",
    "ai_routes",
    "market_routes",
    "kite_auth_routes",
    "strategy_routes",
    "backtest_routes",
    "control_routes",
    "screener_routes",
    "alerts_routes",
    "options_routes",
    "analytics_routes",
    "webhook_routes",
    "journal_routes",
]
