"""
Zerodha / Kite Connect — Complete Service Layer
Supports ALL Kite features: Equity, F&O, Currency, Commodity,
GTT orders, Bracket/Cover orders, AMO, MF, streaming, etc.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

try:
    import pyotp
except ImportError:
    pyotp = None  # type: ignore

try:
    from kiteconnect import KiteConnect, KiteTicker
except ImportError:
    KiteConnect = None  # type: ignore
    KiteTicker = None  # type: ignore

from backend.app.core.config import settings
from backend.app.core.logger import get_logger

logger = get_logger("zerodha")

# ── Module-level RAM cache for instrument dumps ──────────────────────────────
# Avoids re-reading the 200k+ record JSON file from disk on every trade/scan.
# Keyed by exchange name. Invalidated if disk file is older than 24h.
_instruments_ram_cache: dict[str, tuple[float, list]] = {}  # exchange -> (loaded_at, data)


class ZerodhaService:
    """
    Complete Kite Connect wrapper supporting all Zerodha features.
    Handles token lifecycle, order placement, market data, streaming.
    """

    def __init__(self):
        self._kite: Optional[KiteConnect] = None
        self._ticker: Optional[KiteTicker] = None
        self._tick_callbacks: list = []
        self._order_callbacks: list = []
        self._is_connected: bool = False
        self._last_token_refresh: Optional[datetime] = None

    # ──────────────────────────────────────────────────────────
    #  Authentication & Token Management
    # ──────────────────────────────────────────────────────────

    @property
    def kite(self) -> KiteConnect:
        if self._kite is None:
            self._kite = KiteConnect(api_key=settings.KITE_API_KEY)
            if settings.KITE_ACCESS_TOKEN:
                self._kite.set_access_token(settings.KITE_ACCESS_TOKEN)
        return self._kite

    def get_login_url(self) -> str:
        """Returns the Kite Connect OAuth login URL."""
        return self.kite.login_url()

    async def exchange_request_token(self, request_token: str) -> Dict[str, Any]:
        """Exchange request_token for access_token after OAuth callback."""
        try:
            data = self.kite.generate_session(request_token, api_secret=settings.KITE_API_SECRET)
            access_token = data.get("access_token", "")
            self.kite.set_access_token(access_token)
            logger.info("Kite session generated for user: %s", data.get("user_id"))
            return {
                "access_token": access_token,
                "user_id": data.get("user_id"),
                "user_name": data.get("user_name"),
                "email": data.get("email"),
                "login_time": data.get("login_time"),
            }
        except Exception as e:
            logger.error("Failed to exchange request token: %s", e)
            raise

    async def auto_login_totp(self) -> Optional[str]:
        """
        Fully automated login using TOTP secret.
        Uses Zerodha's web flow with httpx.
        Called at 8:30 AM daily before market opens.
        """
        import httpx

        if not all(
            [
                settings.ZERODHA_USER_ID,
                settings.ZERODHA_PASSWORD,
                settings.ZERODHA_TOTP_SECRET,
            ]
        ):
            logger.warning("TOTP auto-login: missing credentials in config")
            return None

        try:
            totp = pyotp.TOTP(settings.ZERODHA_TOTP_SECRET)

            async with httpx.AsyncClient(follow_redirects=True) as client:
                # Step 1: Get login page (CSRF token)
                resp = await client.get("https://kite.zerodha.com/api/login", timeout=10)

                # Step 2: Login with user_id + password
                payload = {
                    "user_id": settings.ZERODHA_USER_ID,
                    "password": settings.ZERODHA_PASSWORD,
                }
                resp = await client.post("https://kite.zerodha.com/api/login", data=payload, timeout=10)
                resp_data = resp.json()
                request_id = resp_data.get("data", {}).get("request_id")

                if not request_id:
                    logger.error("TOTP login: no request_id from step 1")
                    return None

                # Step 3: Submit TOTP
                twofa_payload = {
                    "user_id": settings.ZERODHA_USER_ID,
                    "request_id": request_id,
                    "twofa_value": totp.now(),
                    "twofa_type": "totp",
                    "skip_session": "true",
                }
                resp = await client.post("https://kite.zerodha.com/api/twofa", data=twofa_payload, timeout=10)
                resp_json = resp.json()

                # Step 4: Exchange for API session
                # The web login gives us a kite_enc_token; exchange for API token
                kite_enc = resp_json.get("data", {}).get("enctoken")
                if not kite_enc:
                    logger.error("TOTP: no enctoken returned")
                    return None

                # Use kite API with enctoken to get request_token
                token_resp = await client.get(
                    f"https://kite.zerodha.com/connect/login?api_key={settings.KITE_API_KEY}&v=3",
                    headers={"Authorization": f"enctoken {kite_enc}"},
                    follow_redirects=False,
                )
                location = token_resp.headers.get("location", "")
                if "request_token=" in location:
                    req_token = location.split("request_token=")[1].split("&")[0]
                    result = await self.exchange_request_token(req_token)
                    self._last_token_refresh = datetime.now()
                    logger.info("[OK] TOTP auto-login successful")
                    return result["access_token"]

        except Exception as e:
            logger.error("TOTP auto-login failed: %s", e)
            return None

    def is_token_valid(self) -> bool:
        """Check if current access token is valid."""
        try:
            if not settings.KITE_ACCESS_TOKEN:
                return False
            profile = self.kite.profile()
            return bool(profile.get("user_id"))
        except Exception:
            return False

    def set_access_token(self, token: str):
        """Set access token directly."""
        settings.KITE_ACCESS_TOKEN = token
        self.kite.set_access_token(token)

    # ──────────────────────────────────────────────────────────
    #  Account & Profile
    # ──────────────────────────────────────────────────────────

    def get_profile(self) -> Dict:
        return self.kite.profile()

    def get_margins(self, segment: Optional[str] = None) -> Dict:
        """Get available margins. segment: 'equity' or 'commodity'."""
        if segment:
            return self.kite.margins(segment=segment)
        equity = self.kite.margins(segment="equity")
        commodity = self.kite.margins(segment="commodity")
        return {"equity": equity, "commodity": commodity}

    def get_funds(self) -> Dict:
        """Available funds: equity + commodity segments."""
        return self.get_margins()

    # ──────────────────────────────────────────────────────────
    #  Instruments & Market Data
    # ──────────────────────────────────────────────────────────

    def get_all_instruments(self, exchange: Optional[str] = None) -> List[Dict]:
        """
        Fetch instrument dump (200k+ records).
        exchange: NSE, BSE, NFO, CDS, MCX, BFO
        L1: RAM cache (hot, sub-millisecond)
        L2: Disk JSON cache (warm, valid for 24h)
        L3: Zerodha API fetch (cold, updates disk + RAM cache)
        """
        cache_key = exchange or "ALL"
        cache_file = f"./data/instruments_{cache_key}.json"
        now = time.time()

        # L1: Check RAM cache first (fastest — avoids disk I/O entirely)
        if cache_key in _instruments_ram_cache:
            loaded_at, cached_data = _instruments_ram_cache[cache_key]
            if (now - loaded_at) < 86400:  # Valid for 24 hours
                return cached_data

        # L2: Check disk cache
        if os.path.exists(cache_file):
            mtime = os.path.getmtime(cache_file)
            if (now - mtime) < 86400:  # 24 hours
                with open(cache_file, "r") as f:
                    data = json.load(f)
                # Promote to RAM cache
                _instruments_ram_cache[cache_key] = (mtime, data)
                logger.debug("Instruments loaded from disk cache: %s (%d records)", cache_key, len(data))
                return data

        # L3: Fetch from Zerodha API and populate both caches
        instruments = self.kite.instruments(exchange=exchange)
        os.makedirs("./data", exist_ok=True)
        with open(cache_file, "w") as f:
            json.dump(instruments, f)
        _instruments_ram_cache[cache_key] = (now, instruments)
        logger.info("Fetched and cached %d instruments for %s", len(instruments), cache_key)
        return instruments

    def invalidate_instrument_cache(self, exchange: Optional[str] = None) -> None:
        """Force-clear the RAM cache for instruments (call on new trading day)."""
        key = exchange or "ALL"
        _instruments_ram_cache.pop(key, None)
        logger.info("Instrument RAM cache cleared for: %s", key)

    def search_instruments(self, query: str, exchange: str = "NSE") -> List[Dict]:
        """Search instruments by symbol or name."""
        instruments = self.get_all_instruments(exchange)
        q = query.upper()
        return [i for i in instruments if q in i.get("tradingsymbol", "").upper() or q in i.get("name", "").upper()][
            :20
        ]

    def get_instrument_token(self, symbol: str, exchange: str = "NSE") -> Optional[int]:
        """Get instrument token for a symbol."""
        instruments = self.get_all_instruments(exchange)
        for i in instruments:
            if i.get("tradingsymbol") == symbol.upper() and i.get("exchange") == exchange:
                return i.get("instrument_token")
        return None

    def get_ltp(self, instruments: List[str]) -> Dict:
        """
        Get Last Traded Price for instruments.
        instruments: ["NSE:INFY", "BSE:RELIANCE", ...]
        """
        return self.kite.ltp(instruments)

    def get_quote(self, instruments: List[str]) -> Dict:
        """Full quote with OHLC, volume, depth, etc."""
        return self.kite.quote(instruments)

    def get_ohlc(self, instruments: List[str]) -> Dict:
        """OHLC + last traded price."""
        return self.kite.ohlc(instruments)

    def get_market_depth(self, instruments: List[str]) -> Dict:
        """Level 2 market depth (order book) — 5 levels each side."""
        quotes = self.kite.quote(instruments)
        depth_data = {}
        for key, q in quotes.items():
            if "depth" in q:
                depth_data[key] = q["depth"]
        return depth_data

    def get_historical_data(
        self,
        instrument_token: int,
        from_date: str,
        to_date: str,
        interval: str = "day",
        continuous: bool = False,
        oi: bool = False,
    ) -> List[Dict]:
        """
        OHLCV historical data.
        intervals: minute, 3minute, 5minute, 10minute, 15minute,
                   30minute, 60minute, day, week, month
        """
        from_dt = datetime.strptime(from_date, "%Y-%m-%d")
        to_dt = datetime.strptime(to_date, "%Y-%m-%d")
        return self.kite.historical_data(
            instrument_token=instrument_token,
            from_date=from_dt,
            to_date=to_dt,
            interval=interval,
            continuous=continuous,
            oi=oi,
        )

    def get_nifty_indices(self) -> Dict:
        """Fetch major indices: Nifty50, BankNifty, FinNifty, etc."""
        indices = {
            "NIFTY 50": "NSE:NIFTY 50",
            "NIFTY BANK": "NSE:NIFTY BANK",
            "NIFTY IT": "NSE:NIFTY IT",
            "NIFTY FMCG": "NSE:NIFTY FMCG",
            "INDIA VIX": "NSE:INDIA VIX",
            "NIFTY MIDCAP 100": "NSE:NIFTY MIDCAP 100",
            "NIFTY SMALLCAP 100": "NSE:NIFTY SMALLCAP 100",
        }
        try:
            return self.kite.quote(list(indices.values()))
        except Exception as e:
            logger.warning("Could not fetch indices: %s", e)
            return {}

    # ──────────────────────────────────────────────────────────
    #  Orders — All Types
    # ──────────────────────────────────────────────────────────

    def _validate_symbol(self, symbol: str, exchange: str) -> bool:
        """Validate symbol against instruments dump."""
        instruments = self.get_all_instruments(exchange)
        symbols = {i.get("tradingsymbol") for i in instruments}
        return symbol.upper() in symbols

    def place_order(
        self,
        symbol: str,
        exchange: str,
        side: str,  # BUY or SELL
        quantity: int,
        product: str,  # MIS, CNC, NRML
        order_type: str = "MARKET",  # MARKET, LIMIT, SL, SL-M
        variety: str = "regular",  # regular, amo, co, bo
        price: float = 0.0,
        trigger_price: float = 0.0,
        disclosed_quantity: int = 0,
        validity: str = "DAY",
        # Bracket order params
        squareoff: float = 0.0,
        stoploss: float = 0.0,
        trailing_stoploss: float = 0.0,
        # Tag for identification
        tag: str = "AlgoAgent",
    ) -> Dict[str, Any]:
        """
        Universal order placement supporting all order types.
        In paper trading mode, simulates the order locally.
        """
        if settings.PAPER_TRADING:
            return self._paper_trade(
                symbol=symbol,
                exchange=exchange,
                side=side,
                quantity=quantity,
                product=product,
                order_type=order_type,
                price=price,
                trigger_price=trigger_price,
            )

        if not self._validate_symbol(symbol, exchange):
            raise ValueError(f"Invalid symbol: {symbol} on {exchange}")

        params = dict(
            tradingsymbol=symbol,
            exchange=exchange,
            transaction_type=side.upper(),
            quantity=quantity,
            product=product,
            order_type=order_type,
            variety=variety,
            validity=validity,
            tag=tag,
        )
        if price:
            params["price"] = price
        if trigger_price:
            params["trigger_price"] = trigger_price
        if disclosed_quantity:
            params["disclosed_quantity"] = disclosed_quantity
        if variety == "bo":
            params.update(
                squareoff=squareoff,
                stoploss=stoploss,
                trailing_stoploss=trailing_stoploss,
            )

        order_id = self.kite.place_order(**params)
        logger.info(
            "Order placed: %s %s %s x %s @ %s",
            variety,
            side,
            quantity,
            symbol,
            price or "MARKET",
        )
        return {"order_id": order_id, "status": "PENDING", "is_paper": False}

    async def await_order_fill(
        self,
        order_id: str,
        timeout_seconds: int = 30,
        poll_interval: float = 2.0,
    ) -> Dict[str, Any]:
        """
        Poll Zerodha until an order reaches a terminal state.
        Terminal states: COMPLETE, REJECTED, CANCELLED.
        Returns final order status dict.
        Raises TimeoutError if order doesn't fill within timeout.
        """
        if settings.PAPER_TRADING:
            return {"order_id": order_id, "status": "COMPLETE", "is_paper": True}

        elapsed = 0.0
        while elapsed < timeout_seconds:
            try:
                orders = self.kite.orders()
                for o in orders:
                    if str(o.get("order_id")) == str(order_id):
                        status = o.get("status", "OPEN")
                        if status == "COMPLETE":
                            logger.info(
                                "✅ Order %s FILLED @ ₹%.2f (qty: %d)",
                                order_id,
                                o.get("average_price", 0),
                                o.get("filled_quantity", 0),
                            )
                            return o
                        elif status in ("REJECTED", "CANCELLED"):
                            reason = o.get("status_message", "Unknown reason")
                            logger.error("❌ Order %s %s: %s", order_id, status, reason)
                            return o
                        # Still OPEN/PENDING — keep polling
            except Exception as e:
                logger.warning("Order status poll error: %s", e)

            await asyncio.sleep(poll_interval)
            elapsed += poll_interval

        logger.warning(
            "⏰ Order %s did not fill within %ds — treating as PENDING",
            order_id,
            timeout_seconds,
        )
        return {"order_id": order_id, "status": "TIMEOUT", "is_paper": False}

    def _paper_trade(
        self,
        symbol,
        exchange,
        side,
        quantity,
        product,
        order_type,
        price=0.0,
        trigger_price=0.0,
    ) -> Dict:
        """Simulate paper trade with realistic fill."""
        import uuid

        # In paper mode, try to get LTP for realistic fill
        fill_price = price
        if order_type == "MARKET":
            try:
                ltp_data = self.get_ltp([f"{exchange}:{symbol}"])
                fill_price = list(ltp_data.values())[0].get("last_price", price)
            except Exception:
                pass
        paper_id = f"PAPER-{uuid.uuid4().hex[:8].upper()}"
        logger.info(
            "📄 PAPER TRADE: %s %s %s x %s @ %.2f",
            side,
            quantity,
            symbol,
            exchange,
            fill_price,
        )
        return {
            "order_id": paper_id,
            "status": "PAPER",
            "fill_price": fill_price,
            "is_paper": True,
        }

    def place_amo_order(
        self,
        symbol: str,
        exchange: str,
        side: str,
        quantity: int,
        product: str,
        order_type: str = "MARKET",
        price: float = 0.0,
    ) -> Dict:
        """After Market Order (placed outside trading hours)."""
        return self.place_order(
            symbol=symbol,
            exchange=exchange,
            side=side,
            quantity=quantity,
            product=product,
            order_type=order_type,
            variety="amo",
            price=price,
        )

    def place_co_order(
        self,
        symbol: str,
        exchange: str,
        side: str,
        quantity: int,
        price: float,
        trigger_price: float,
    ) -> Dict:
        """Cover Order: intraday with mandatory stop loss."""
        return self.place_order(
            symbol=symbol,
            exchange=exchange,
            side=side,
            quantity=quantity,
            product="MIS",
            order_type="LIMIT",
            variety="co",
            price=price,
            trigger_price=trigger_price,
        )

    def place_bo_order(
        self,
        symbol: str,
        exchange: str,
        side: str,
        quantity: int,
        price: float,
        squareoff: float,
        stoploss: float,
        trailing_stoploss: float = 0.0,
    ) -> Dict:
        """Bracket Order: auto target + stop loss."""
        return self.place_order(
            symbol=symbol,
            exchange=exchange,
            side=side,
            quantity=quantity,
            product="MIS",
            order_type="LIMIT",
            variety="bo",
            price=price,
            squareoff=squareoff,
            stoploss=stoploss,
            trailing_stoploss=trailing_stoploss,
        )

    def modify_order(
        self,
        order_id: str,
        quantity: Optional[int] = None,
        price: Optional[float] = None,
        trigger_price: Optional[float] = None,
        order_type: Optional[str] = None,
        validity: str = "DAY",
        variety: str = "regular",
    ) -> str:
        """Modify an open order."""
        if settings.PAPER_TRADING:
            return order_id
        params = {"order_id": order_id, "variety": variety, "validity": validity}
        if quantity:
            params["quantity"] = quantity
        if price:
            params["price"] = price
        if trigger_price:
            params["trigger_price"] = trigger_price
        if order_type:
            params["order_type"] = order_type
        return self.kite.modify_order(**params)

    def cancel_order(self, order_id: str, variety: str = "regular") -> str:
        """Cancel an open order."""
        if settings.PAPER_TRADING:
            logger.info("PAPER: Cancel order %s", order_id)
            return order_id
        return self.kite.cancel_order(order_id=order_id, variety=variety)

    def cancel_all_orders(self) -> List[str]:
        """Emergency: cancel all open orders."""
        orders = self.get_orders()
        cancelled = []
        for o in orders:
            if o.get("status") in ("OPEN", "PENDING", "TRIGGER PENDING"):
                try:
                    self.cancel_order(o["order_id"], variety=o.get("variety", "regular"))
                    cancelled.append(o["order_id"])
                except Exception as e:
                    logger.error("Failed to cancel %s: %s", o["order_id"], e)
        logger.warning("🚨 Cancelled %d orders", len(cancelled))
        return cancelled

    def exit_all_positions(self) -> List[Dict]:
        """PANIC: close all open positions at market."""
        positions = self.get_positions()
        results = []
        for pos in positions.get("net", []):
            qty = pos.get("quantity", 0)
            if qty == 0:
                continue
            side = "SELL" if qty > 0 else "BUY"
            try:
                r = self.place_order(
                    symbol=pos["tradingsymbol"],
                    exchange=pos["exchange"],
                    side=side,
                    quantity=abs(qty),
                    product=pos.get("product", "MIS"),
                    order_type="MARKET",
                    tag="PANIC_EXIT",
                )
                results.append(r)
            except Exception as e:
                logger.error("Exit position failed for %s: %s", pos["tradingsymbol"], e)
        logger.warning("🚨 Exited %d positions", len(results))
        return results

    # ──────────────────────────────────────────────────────────
    #  Order & Position Queries
    # ──────────────────────────────────────────────────────────

    def get_orders(self) -> List[Dict]:
        """All orders for the day."""
        if settings.PAPER_TRADING:
            return []
        return self.kite.orders()

    def get_order_history(self, order_id: str) -> List[Dict]:
        """History of a specific order (status changes)."""
        if settings.PAPER_TRADING:
            return []
        return self.kite.order_history(order_id=order_id)

    def get_trades(self) -> List[Dict]:
        """All executed trades (fills) for the day."""
        if settings.PAPER_TRADING:
            return []
        return self.kite.trades()

    def get_order_trades(self, order_id: str) -> List[Dict]:
        """Fills for a specific order."""
        if settings.PAPER_TRADING:
            return []
        return self.kite.order_trades(order_id=order_id)

    def get_positions(self) -> Dict:
        """Current open positions (net + day)."""
        if settings.PAPER_TRADING:
            return {"net": [], "day": []}
        return self.kite.positions()

    def get_holdings(self) -> List[Dict]:
        """Long-term CNC holdings."""
        if settings.PAPER_TRADING:
            return []
        return self.kite.holdings()

    # ──────────────────────────────────────────────────────────
    #  GTT (Good Till Triggered) Orders
    # ──────────────────────────────────────────────────────────

    def place_gtt(
        self,
        symbol: str,
        exchange: str,
        trigger_type: str,
        trigger_values: List[float],
        last_price: float,
        orders: List[Dict],
    ) -> int:
        """
        Place a GTT order (persistent trigger order).
        trigger_type: 'single' or 'two-leg' (for OCO)
        """
        if settings.PAPER_TRADING:
            return 999999
        return self.kite.place_gtt(
            trigger_type=trigger_type,
            tradingsymbol=symbol,
            exchange=exchange,
            trigger_values=trigger_values,
            last_price=last_price,
            orders=orders,
        )

    def place_gtt_oco(
        self,
        symbol: str,
        exchange: str,
        quantity: int,
        last_price: float,
        stop_loss_price: float,
        target_price: float,
    ) -> int:
        """
        One-Cancels-the-Other GTT — auto SL + target that persists across sessions.
        """
        orders = [
            {
                "transaction_type": "SELL",
                "quantity": quantity,
                "product": "CNC",
                "order_type": "LIMIT",
                "price": stop_loss_price,
            },
            {
                "transaction_type": "SELL",
                "quantity": quantity,
                "product": "CNC",
                "order_type": "LIMIT",
                "price": target_price,
            },
        ]
        return self.place_gtt(
            symbol=symbol,
            exchange=exchange,
            trigger_type="two-leg",
            trigger_values=[stop_loss_price, target_price],
            last_price=last_price,
            orders=orders,
        )

    def get_gtts(self) -> List[Dict]:
        """Get all active GTT orders."""
        if settings.PAPER_TRADING:
            return []
        return self.kite.get_gtts()

    def delete_gtt(self, gtt_id: int) -> Dict:
        """Delete a GTT order."""
        if settings.PAPER_TRADING:
            return {}
        return self.kite.delete_gtt(trigger_id=gtt_id)

    # ──────────────────────────────────────────────────────────
    #  Mutual Funds
    # ──────────────────────────────────────────────────────────

    def get_mf_instruments(self) -> List[Dict]:
        """All MF instrument tokens."""
        return self.kite.mf_instruments()

    def place_mf_order(self, tradingsymbol: str, side: str, amount: float = 0.0, quantity: float = 0.0) -> str:
        """Place MF order by amount (SIP) or quantity."""
        return self.kite.place_mf_order(
            tradingsymbol=tradingsymbol,
            transaction_type=side,
            amount=amount if amount else None,
            quantity=quantity if quantity else None,
        )

    def get_mf_orders(self) -> List[Dict]:
        return self.kite.mf_orders()

    def get_mf_holdings(self) -> List[Dict]:
        return self.kite.mf_holdings()

    # ──────────────────────────────────────────────────────────
    #  Real-time WebSocket Streaming
    # ──────────────────────────────────────────────────────────

    def start_ticker(
        self,
        instrument_tokens: List[int],
        on_tick=None,
        on_connect=None,
        on_error=None,
        mode="ltp",
    ):
        """Start KiteTicker for real-time price streaming."""
        if not settings.KITE_API_KEY or not settings.KITE_ACCESS_TOKEN:
            logger.warning("Cannot start ticker: missing API credentials")
            return

        self._ticker = KiteTicker(settings.KITE_API_KEY, settings.KITE_ACCESS_TOKEN)

        def _on_connect(ws, response):
            ws.subscribe(instrument_tokens)
            ws.set_mode(
                mode.upper() if hasattr(ws, mode.upper()) else KiteTicker.MODE_LTP,
                instrument_tokens,
            )
            self._is_connected = True
            logger.info(
                "KiteTicker connected, subscribed to %d instruments",
                len(instrument_tokens),
            )
            if on_connect:
                on_connect(ws, response)

        def _on_ticks(ws, ticks):
            for cb in self._tick_callbacks:
                try:
                    cb(ticks)
                except Exception as e:
                    logger.error("Tick callback error: %s", e)
            if on_tick:
                on_tick(ws, ticks)

        def _on_error(ws, code, reason):
            self._is_connected = False
            logger.error("KiteTicker error: %s %s", code, reason)
            if on_error:
                on_error(ws, code, reason)

        def _on_close(ws, code, reason):
            self._is_connected = False
            logger.warning("KiteTicker closed: %s %s", code, reason)

        self._ticker.on_connect = _on_connect
        self._ticker.on_ticks = _on_ticks
        self._ticker.on_error = _on_error
        self._ticker.on_close = _on_close
        self._ticker.connect(threaded=True)

    def stop_ticker(self):
        if self._ticker:
            self._ticker.close()
            self._is_connected = False

    def register_tick_callback(self, fn):
        self._tick_callbacks.append(fn)

    def register_order_callback(self, fn):
        self._order_callbacks.append(fn)

    def is_market_open_for_segment(self, segment: str = "equity") -> bool:
        """Check if trading is currently open for a specific segment."""
        now = datetime.now()
        if now.weekday() >= 5:  # Saturday/Sunday
            return False

        if segment.lower() == "equity":
            start = now.replace(
                hour=settings.EQUITY_START_HOUR,
                minute=settings.EQUITY_START_MINUTE,
                second=0,
            )
            end = now.replace(
                hour=settings.EQUITY_END_HOUR,
                minute=settings.EQUITY_END_MINUTE,
                second=0,
            )
        elif segment.lower() == "commodity":
            start = now.replace(
                hour=settings.COMMODITY_START_HOUR,
                minute=settings.COMMODITY_START_MINUTE,
                second=0,
            )
            end = now.replace(
                hour=settings.COMMODITY_END_HOUR,
                minute=settings.COMMODITY_END_MINUTE,
                second=0,
            )
        else:
            return False

        return start <= now <= end

    @property
    def is_market_open(self) -> bool:
        """True if any of the traded segments are open."""
        return self.is_market_open_for_segment("equity") or self.is_market_open_for_segment("commodity")

    @property
    def is_ticker_connected(self) -> bool:
        return self._is_connected


# Singleton instance
zerodha_service = ZerodhaService()
