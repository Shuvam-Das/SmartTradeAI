"""Unit tests for Read-Only Kite Adapter and Manual Trade Ticket staging."""

import unittest
from datetime import datetime
from unittest.mock import MagicMock, patch

from indian_quant_platform.data.adapters.kite_readonly import KiteReadOnlyDataAdapter
from indian_quant_platform.data.market_engine import MarketDataEngine
from indian_quant_platform.web.api import TradeTicketRequest, generate_manual_trade_ticket


class TestKiteReadOnlyAndTicket(unittest.TestCase):

    def test_unconfigured_kite_adapter_fails_gracefully(self):
        adapter = KiteReadOnlyDataAdapter(api_key="", access_token="")
        self.assertFalse(adapter.is_configured())
        self.assertFalse(adapter.is_healthy)
        self.assertIsNone(adapter.fetch_latest_quote("RELIANCE.NS"))
        self.assertEqual(
            adapter.fetch_historical_ohlcv("RELIANCE.NS", datetime(2025, 1, 1), datetime(2025, 2, 1)),
            [],
        )

    def test_kite_adapter_has_no_write_methods(self):
        adapter = KiteReadOnlyDataAdapter(api_key="test_key", access_token="test_token")
        for forbidden in ("place_order", "modify_order", "cancel_order", "exit_order"):
            self.assertFalse(hasattr(adapter, forbidden))

    def test_kite_symbol_conversion(self):
        self.assertEqual(KiteReadOnlyDataAdapter.to_nse_tradingsymbol("RELIANCE.NS"), "NSE:RELIANCE")
        self.assertEqual(KiteReadOnlyDataAdapter.to_nse_tradingsymbol("^NSEI"), "NSE:NIFTY 50")

    def test_kite_quote_parsing_mocked(self):
        adapter = KiteReadOnlyDataAdapter(api_key="test_key", access_token="test_token")
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "status": "success",
            "data": {
                "NSE:TCS": {
                    "last_price": 4025.50,
                    "volume": 1250000,
                    "ohlc": {"close": 4000.00},
                }
            },
        }
        with patch.object(adapter.session, "get", return_value=mock_resp):
            quote = adapter.fetch_latest_quote("TCS.NS")
            self.assertIsNotNone(quote)
            self.assertEqual(quote["price"], 4025.50)
            self.assertEqual(quote["previous_close"], 4000.00)
            self.assertEqual(quote["change"], 25.50)

    def test_market_engine_registers_kite(self):
        engine = MarketDataEngine()
        status = engine.get_engine_status()
        self.assertIn("kite", status["available_providers"])

    def test_manual_trade_ticket_generation(self):
        req = TradeTicketRequest(
            symbol="INFY.NS",
            signal_type="BUY",
            entry=1800.0,
            stop_loss=1750.0,
            target=1900.0,
            atr=25.0,
        )
        res = generate_manual_trade_ticket(req)
        self.assertTrue(res["approved"])
        self.assertEqual(res["symbol"], "INFY")
        self.assertEqual(res["side"], "BUY")
        self.assertGreater(res["quantity"], 0)
        self.assertIn("MANUAL TRADE TICKET (NOT EXECUTED)", res["ticket_text"])

    def test_manual_trade_ticket_blocks_no_trade(self):
        req = TradeTicketRequest(
            symbol="INFY.NS",
            signal_type="NO_TRADE",
            entry=1800.0,
            stop_loss=1800.0,
            target=1800.0,
            atr=25.0,
        )
        res = generate_manual_trade_ticket(req)
        self.assertFalse(res["approved"])



    def test_kite_readonly_account_sync_mocked(self):
        adapter = KiteReadOnlyDataAdapter(api_key="test_key", access_token="test_token")

        def fake_get(url, headers=None, params=None, timeout=8):
            resp = MagicMock()
            resp.status_code = 200
            if url.endswith("/portfolio/holdings"):
                resp.json.return_value = {"data": [{"tradingsymbol": "RELIANCE", "exchange": "NSE", "quantity": 10, "average_price": 2800.0, "last_price": 2900.0, "pnl": 1000.0}]}
            elif url.endswith("/portfolio/positions"):
                resp.json.return_value = {"data": {"net": [{"tradingsymbol": "TCS", "exchange": "NSE", "quantity": 5, "average_price": 4000.0, "last_price": 4050.0, "pnl": 250.0}]}}
            elif url.endswith("/user/margins/equity"):
                resp.json.return_value = {"data": {"available": {"cash": 150000.0}, "net": 180000.0}}
            elif url.endswith("/orders"):
                resp.json.return_value = {"data": [{"order_id": "2411120001", "tradingsymbol": "TCS", "transaction_type": "BUY", "quantity": 5, "filled_quantity": 5, "average_price": 4000.0, "status": "COMPLETE", "order_timestamp": "2026-11-12 09:30:05"}]}
            elif url.endswith("/trades"):
                resp.json.return_value = {"data": [{"trade_id": "99001", "order_id": "2411120001", "tradingsymbol": "TCS", "transaction_type": "BUY", "quantity": 5, "average_price": 4000.0, "fill_timestamp": "2026-11-12 09:30:06"}]}
            return resp

        with patch.object(adapter.session, "get", side_effect=fake_get):
            snap = adapter.sync_account_snapshot()

        self.assertTrue(snap["configured"])
        self.assertEqual(len(snap["holdings"]), 1)
        self.assertEqual(len(snap["positions"]), 1)
        self.assertEqual(len(snap["orders"]), 1)
        self.assertEqual(len(snap["trades"]), 1)
        self.assertEqual(snap["available_cash"], 150000.0)
        self.assertEqual(snap["net_margin"], 180000.0)

    def test_dynamic_watchlist_and_zerodha_sync_endpoints(self):
        from fastapi.testclient import TestClient
        from indian_quant_platform.web.api import app

        client = TestClient(app)
        wl_res = client.get("/api/watchlist")
        self.assertEqual(wl_res.status_code, 200)
        self.assertGreaterEqual(wl_res.json()["count"], 20)

        z_res = client.get("/api/zerodha/sync")
        self.assertEqual(z_res.status_code, 200)
        self.assertIn("configured", z_res.json())



    def test_watchlist_add_search_quote_and_fno_endpoints(self):
        from fastapi.testclient import TestClient
        from indian_quant_platform.web.api import app

        client = TestClient(app)
        add_res = client.post("/api/watchlist/add", json={"symbol": "TRENT"})
        self.assertEqual(add_res.status_code, 200)
        self.assertEqual(add_res.json()["symbol"], "TRENT.NS")
        self.assertIn("TRENT.NS", add_res.json()["watchlist"])

        srch_res = client.get("/api/instruments/search?q=TRENT")
        self.assertEqual(srch_res.status_code, 200)
        self.assertTrue(len(srch_res.json()["results"]) >= 1)

        q_res = client.get("/api/quote/RELIANCE.NS")
        self.assertEqual(q_res.status_code, 200)
        self.assertIn("price", q_res.json())

        fno_res = client.get("/api/fno/summary")
        self.assertEqual(fno_res.status_code, 200)
        self.assertIn("configured", fno_res.json())



    def test_provider_switch_and_watchlist_remove(self):
        from fastapi.testclient import TestClient
        from indian_quant_platform.web.api import app

        client = TestClient(app)
        p_res = client.post("/api/provider", json={"provider": "mock"})
        self.assertEqual(p_res.status_code, 200)
        self.assertEqual(p_res.json()["active_provider"], "OfflineMock")

        bad_res = client.post("/api/provider", json={"provider": "invalid_prov"})
        self.assertEqual(bad_res.status_code, 400)

        client.post("/api/watchlist/add", json={"symbol": "HAL"})
        del_res = client.delete("/api/watchlist/HAL.NS")
        self.assertEqual(del_res.status_code, 200)
        self.assertNotIn("HAL.NS", del_res.json()["watchlist"])



    def test_multi_exchange_symbol_conversion(self):
        self.assertEqual(KiteReadOnlyDataAdapter.to_kite_tradingsymbol("SBIN.BO"), "BSE:SBIN")
        self.assertEqual(KiteReadOnlyDataAdapter.to_kite_tradingsymbol("^BSESN"), "BSE:SENSEX")
        self.assertEqual(KiteReadOnlyDataAdapter.to_kite_tradingsymbol("NFO:NIFTY26NOVFUT"), "NFO:NIFTY26NOVFUT")
        self.assertEqual(KiteReadOnlyDataAdapter.to_kite_tradingsymbol("MCX:GOLD26DECFUT"), "MCX:GOLD26DECFUT")



    def test_market_pulse_endpoint(self):
        from fastapi.testclient import TestClient
        from indian_quant_platform.web.api import app

        client = TestClient(app)
        res = client.get("/api/market/pulse")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertIn("overall_trend", body)
        self.assertIn("strict_live_data", body)


if __name__ == "__main__":
    unittest.main()
