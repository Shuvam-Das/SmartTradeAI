"""
Margin Calculator Service
Computes required margins for F&O positions using Zerodha's margin API.
Includes SPAN + exposure margin, and equity intraday/delivery margin.
"""

from __future__ import annotations

from typing import Dict, List, Optional
from backend.app.core.logger import get_logger

logger = get_logger("margin")


class MarginCalculator:
    def calculate_equity_margin(
        self,
        symbol: str,
        quantity: int,
        price: float,
        product: str = "MIS",
        exchange: str = "NSE",
    ) -> Dict:
        """
        Calculate margin needed for equity order.
        MIS: ~20% of value (5x leverage)
        CNC: 100% of value
        """
        value = price * quantity
        if product == "CNC":
            required = value
            leverage = 1.0
        elif product == "MIS":
            required = value * 0.2  # 20% MIS margin (5x)
            leverage = 5.0
        else:  # NRML
            required = value * 0.5
            leverage = 2.0

        return {
            "symbol": symbol,
            "exchange": exchange,
            "quantity": quantity,
            "price": price,
            "product": product,
            "value": round(value, 2),
            "required_margin": round(required, 2),
            "leverage": leverage,
            "margin_type": "equity",
        }

    def calculate_fo_margin(
        self,
        symbol: str,
        exchange: str = "NFO",
        instrument_type: str = "FUT",
        strike: Optional[float] = None,
        option_type: Optional[str] = None,
        quantity: int = 50,
        price: float = 0,
        lot_size: int = 50,
    ) -> Dict:
        """
        Estimate F&O margin using Zerodha API if connected,
        otherwise use approximate SPAN formula.
        """
        try:
            from backend.app.services.zerodha_service import zerodha_service
            from kiteconnect import KiteConnect

            if zerodha_service.is_connected():
                # Use live API
                positions = [
                    {
                        "exchange": exchange,
                        "tradingsymbol": symbol,
                        "transaction_type": "BUY",
                        "variety": "regular",
                        "product": "NRML",
                        "order_type": "MARKET",
                        "quantity": quantity,
                    }
                ]
                margin = zerodha_service.kite.order_margins(positions)
                if margin:
                    m = margin[0]
                    return {
                        "symbol": symbol,
                        "exchange": exchange,
                        "quantity": quantity,
                        "lot_size": lot_size,
                        "lots": quantity // lot_size,
                        "span_margin": m.get("span", 0),
                        "exposure_margin": m.get("exposure", 0),
                        "total_margin": m.get("total", 0),
                        "source": "live_api",
                    }
        except Exception as e:
            logger.debug("Live margin API failed, using estimate: %s", e)

        # Approximate SPAN margin (when API not connected)
        # F&O: typical SPAN ≈ 12-15% of contract value
        lots = max(1, quantity // lot_size)
        if instrument_type == "FUT":
            underlying_price = price if price > 0 else 100
            contract_value = underlying_price * lot_size * lots
            span = contract_value * 0.12
            exposure = contract_value * 0.035
        else:
            # Options: buyer pays premium total
            premium_total = price * lot_size * lots
            if option_type in ("CE", "PE"):  # buyer
                span = premium_total
                exposure = 0
            else:  # seller
                span = price * lot_size * lots * 2  # rough estimate
                exposure = span * 0.2

        return {
            "symbol": symbol,
            "exchange": exchange,
            "instrument_type": instrument_type,
            "quantity": quantity,
            "lot_size": lot_size,
            "lots": lots,
            "price": price,
            "span_margin": round(span, 2),
            "exposure_margin": round(exposure, 2),
            "total_margin": round(span + exposure, 2),
            "source": "estimated",
            "note": "Connect Zerodha for exact SPAN margin",
        }

    def basket_margin(self, positions: List[Dict]) -> Dict:
        """
        Calculate total margin for a basket of positions,
        accounting for hedge benefits.
        """
        total = 0.0
        details = []

        for pos in positions:
            if pos.get("exchange") in ("NFO", "CDS", "MCX"):
                m = self.calculate_fo_margin(
                    symbol=pos["symbol"],
                    exchange=pos.get("exchange", "NFO"),
                    instrument_type=pos.get("instrument_type", "FUT"),
                    strike=pos.get("strike"),
                    option_type=pos.get("option_type"),
                    quantity=pos.get("quantity", 50),
                    price=pos.get("price", 0),
                    lot_size=pos.get("lot_size", 50),
                )
            else:
                m = self.calculate_equity_margin(
                    symbol=pos["symbol"],
                    quantity=pos.get("quantity", 1),
                    price=pos.get("price", 0),
                    product=pos.get("product", "MIS"),
                    exchange=pos.get("exchange", "NSE"),
                )
            total += m.get("total_margin", m.get("required_margin", 0))
            details.append(m)

        # Hedge discount (rough 10% reduction for hedge pairs)
        has_hedge = any(p.get("instrument_type") == "PE" for p in positions) and any(
            p.get("instrument_type") in ("FUT", "CE") for p in positions
        )
        hedge_discount = total * 0.1 if has_hedge else 0

        return {
            "total_margin": round(total - hedge_discount, 2),
            "gross_margin": round(total, 2),
            "hedge_discount": round(hedge_discount, 2),
            "positions": len(positions),
            "breakdown": details,
        }


margin_calculator = MarginCalculator()
