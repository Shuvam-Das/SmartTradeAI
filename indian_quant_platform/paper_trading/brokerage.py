"""Indian Regulatory Taxes and Brokerage Fee Model.

Implements exact Indian equity market cost calculation rules (SEBI, NSE, and discount brokers):
- Brokerage (0.03% capped at ₹20 per executed order)
- STT (Securities Transaction Tax: 0.1% delivery or 0.025% intraday)
- Exchange Turnover Fees (NSE: 0.00325%)
- SEBI Charges (₹10/crore: 0.0001%)
- Stamp Duty (0.015% on buy turnover)
- GST (18% on Brokerage + Exchange fees + SEBI fees)
- Slippage modeling
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict
from indian_quant_platform.config.settings import settings
from indian_quant_platform.data.models import OrderSide


@dataclass
class TradeFeeBreakdown:
    """Detailed breakdown of Indian equity transaction charges."""
    turnover: float
    brokerage: float
    stt: float
    exchange_fee: float
    sebi_fee: float
    stamp_duty: float
    gst: float
    slippage_cost: float
    total_cost: float


class IndianBrokerageCalculator:
    """Calculates all regulatory taxes and broker fees for NSE equity transactions."""

    def __init__(self, is_intraday: bool = False) -> None:
        self.is_intraday = is_intraday
        self.b_cfg = settings.brokerage
        self.r_cfg = settings.risk

    def calculate_fees(
        self,
        price: float,
        quantity: int,
        side: OrderSide,
        slippage_pct: float | None = None,
    ) -> TradeFeeBreakdown:
        """Computes comprehensive transaction fees for a simulated order."""
        turnover = price * quantity
        if turnover <= 0:
            return TradeFeeBreakdown(0, 0, 0, 0, 0, 0, 0, 0, 0)

        if settings.market_region != "INDIA":
            slip_rate = slippage_pct if slippage_pct is not None else self.r_cfg.slippage_pct
            slippage_cost = round(turnover * slip_rate, 2)
            return TradeFeeBreakdown(
                turnover=round(turnover, 2),
                brokerage=0.0,
                stt=0.0,
                exchange_fee=0.0,
                sebi_fee=0.0,
                stamp_duty=0.0,
                gst=0.0,
                slippage_cost=slippage_cost,
                total_cost=slippage_cost,
            )

        # 1. Brokerage: min(0.03%, ₹20)
        raw_brokerage = turnover * self.b_cfg.brokerage_pct
        brokerage = min(raw_brokerage, self.b_cfg.brokerage_flat_cap_inr)

        # 2. STT (Securities Transaction Tax)
        if self.is_intraday:
            stt = (turnover * self.b_cfg.stt_intraday_sell_pct) if side == OrderSide.SELL else 0.0
        else:
            # Delivery equity: 0.1% on buy and 0.1% on sell
            stt = turnover * self.b_cfg.stt_delivery_buy_pct

        # 3. Exchange Turnover Charge (NSE: 0.00325%)
        exchange_fee = turnover * self.b_cfg.exchange_turnover_fee_pct

        # 4. SEBI Turnover Charges (0.0001%)
        sebi_fee = turnover * self.b_cfg.sebi_turnover_fee_pct

        # 5. Stamp Duty (0.015% on buy turnover only)
        stamp_duty = (turnover * self.b_cfg.stamp_duty_buy_pct) if side == OrderSide.BUY else 0.0

        # 6. GST: 18% on (Brokerage + Exchange fee + SEBI fee)
        gst = (brokerage + exchange_fee + sebi_fee) * self.b_cfg.gst_pct

        # 7. Slippage
        slip_rate = slippage_pct if slippage_pct is not None else self.r_cfg.slippage_pct
        slippage_cost = turnover * slip_rate

        total_cost = round(brokerage + stt + exchange_fee + sebi_fee + stamp_duty + gst + slippage_cost, 2)

        return TradeFeeBreakdown(
            turnover=round(turnover, 2),
            brokerage=round(brokerage, 2),
            stt=round(stt, 2),
            exchange_fee=round(exchange_fee, 2),
            sebi_fee=round(sebi_fee, 2),
            stamp_duty=round(stamp_duty, 2),
            gst=round(gst, 2),
            slippage_cost=round(slippage_cost, 2),
            total_cost=total_cost,
        )
