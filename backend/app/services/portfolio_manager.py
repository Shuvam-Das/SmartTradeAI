import logging
from typing import Dict, List, Any

from backend.app.services.zerodha_service import zerodha_service
from backend.app.notifier import notifier

logger = logging.getLogger(__name__)


class PortfolioManager:
    """Automated portfolio analyzer and rebalancing logic."""

    # Simple mapping for demonstration. Ideally fetched from NSE/yfinance.
    SECTOR_MAP = {
        "INFY": "IT",
        "TCS": "IT",
        "WIPRO": "IT",
        "HCLTECH": "IT",
        "HDFCBANK": "FINANCE",
        "ICICIBANK": "FINANCE",
        "SBIN": "FINANCE",
        "AXISBANK": "FINANCE",
        "RELIANCE": "ENERGY",
        "ONGC": "ENERGY",
        "TATAMOTORS": "AUTO",
        "M&M": "AUTO",
        "MARUTI": "AUTO",
    }

    async def analyze_portfolio_holdings(self):
        """Analyze current Demat holdings and check for sector over-concentration."""
        try:
            holdings = zerodha_service.get_holdings()
            if not holdings:
                logger.info("No holdings found for portfolio analysis.")
                return

            total_value = 0.0
            sector_exposure: Dict[str, float] = {}

            for h in holdings:
                symbol = h.get("tradingsymbol", "")
                qty = float(h.get("quantity", 0))
                ltp = float(h.get("last_price", 0))

                value = qty * ltp
                total_value += value

                # Try to map sector
                base_symbol = symbol.split("-")[0]  # strip NSE specific tags if any
                sector = self.SECTOR_MAP.get(base_symbol, "OTHER")

                sector_exposure[sector] = sector_exposure.get(sector, 0.0) + value

            if total_value == 0:
                return

            # Check for concentration risk (>40% in one sector)
            rebalance_needed = []
            report = f"📊 *PORTFOLIO SECTOR EXPOSURE* (Total: ₹{total_value:,.2f})\n"

            for sector, value in sector_exposure.items():
                pct = (value / total_value) * 100
                report += f"- {sector}: {pct:.1f}% (₹{value:,.0f})\n"

                if pct > 40.0 and sector != "OTHER":
                    rebalance_needed.append(sector)

            # Send alert
            await notifier.send_telegram(report)

            if rebalance_needed:
                warning = (
                    f"⚠️ *REBALANCE WARNING*\n"
                    f"Your portfolio is heavily concentrated in: {', '.join(rebalance_needed)}.\n"
                    f"Consider trimming exposure to stay below the 40% sector limit."
                )
                logger.warning(warning)
                await notifier.send_telegram(warning)

        except Exception as e:
            logger.error("Failed to analyze portfolio holdings: %s", e)


portfolio_manager = PortfolioManager()
