"""Unit tests for audit hardening: sector concentration, delivery short guard, split warnings, and localhost CORS."""

import unittest
from datetime import datetime, timedelta

from indian_quant_platform.config.nse_calendar import IST
from indian_quant_platform.data.market_engine import MarketDataEngine
from indian_quant_platform.data.models import (
    Candle,
    MarketRegime,
    OrderSide,
    PositionStatus,
    SignalType,
    TradeSignal,
    VirtualPosition,
)
from indian_quant_platform.paper_trading.portfolio import VirtualPortfolioManager
from indian_quant_platform.paper_trading.risk_manager import RiskManager
from indian_quant_platform.web.api import app


class TestAuditHardening(unittest.TestCase):

    def setUp(self):
        self.portfolio = VirtualPortfolioManager()
        self.portfolio.positions.clear()
        self.portfolio.cash_balance = 1000000.0
        self.portfolio.initial_capital = 1000000.0
        self.portfolio.day_start_equity = 1000000.0
        self.risk_mgr = RiskManager(portfolio=self.portfolio)

    def test_delivery_short_blocked_by_default(self):
        sig = TradeSignal(
            symbol="RELIANCE.NS",
            strategy_name="momentum",
            timestamp=datetime.now(),
            signal_type=SignalType.SELL,
            confidence_score=85.0,
            current_price=2800.0,
            suggested_entry=2800.0,
            suggested_stop_loss=2880.0,
            suggested_target=2650.0,
            reason="Bearish signal",
            market_regime=MarketRegime.BEARISH_TREND,
        )
        res = self.risk_mgr.evaluate_signal_pre_trade(sig, atr=40.0)
        self.assertFalse(res.is_approved)
        self.assertIn("Delivery Short Blocked", res.rejection_reason)

    def test_sector_concentration_limit_enforced(self):
        now = datetime.now()
        for sym in ("HDFCBANK.NS", "ICICIBANK.NS"):
            self.portfolio.positions[sym] = VirtualPosition(
                symbol=sym,
                side=OrderSide.BUY,
                quantity=10,
                average_price=1500.0,
                current_price=1500.0,
                stop_loss=1450.0,
                target_price=1600.0,
                opened_at=now,
                updated_at=now,
                status=PositionStatus.OPEN,
            )

        # 3rd banking stock should be blocked by max_positions_per_sector=2
        sig = TradeSignal(
            symbol="SBIN.NS",
            strategy_name="breakout",
            timestamp=now,
            signal_type=SignalType.BUY,
            confidence_score=85.0,
            current_price=800.0,
            suggested_entry=800.0,
            suggested_stop_loss=770.0,
            suggested_target=860.0,
            reason="Banking breakout",
            market_regime=MarketRegime.BULLISH_TREND,
        )
        res = self.risk_mgr.evaluate_signal_pre_trade(sig, atr=15.0)
        self.assertFalse(res.is_approved)
        self.assertIn("Sector Concentration Limit", res.rejection_reason)

    def test_corporate_action_split_warning_logged(self):
        engine = MarketDataEngine()
        t1 = datetime(2026, 1, 5, 15, 30, tzinfo=IST)
        t2 = t1 + timedelta(days=1)
        candles = [
            Candle(symbol="TEST.NS", timestamp=t1, open=2000, high=2020, low=1980, close=2000, volume=100000),
            # Simulated 2:1 unadjusted split (-50% overnight drop)
            Candle(symbol="TEST.NS", timestamp=t2, open=1000, high=1020, low=990, close=1010, volume=200000),
        ]
        with self.assertLogs("indian_quant_platform.data.market_engine", level="WARNING") as cm:
            cleaned = engine.validate_and_clean_candles(candles)
        self.assertEqual(len(cleaned), 2)
        self.assertTrue(any("corporate action/split" in msg for msg in cm.output))

    def test_cors_restricted_to_localhost(self):
        cors_mw = next(m for m in app.user_middleware if m.cls.__name__ == "CORSMiddleware")
        opts = getattr(cors_mw, "options", getattr(cors_mw, "kwargs", {}))
        origins = opts.get("allow_origins", [])
        self.assertNotIn("*", origins)
        self.assertIn("http://127.0.0.1:8501", origins)



    def test_kite_instrument_token_csv_loader(self):
        from unittest.mock import MagicMock, patch
        from indian_quant_platform.data.adapters.kite_readonly import KiteReadOnlyDataAdapter

        adapter = KiteReadOnlyDataAdapter(api_key="k", access_token="t")
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = "instrument_token,tradingsymbol\n738561,RELIANCE\n256265,NIFTY 50\n"
        with patch.object(adapter.session, "get", return_value=mock_resp):
            count = adapter.load_instrument_tokens(exchanges=("NSE",))
        self.assertEqual(count, 2)
        self.assertEqual(adapter.instrument_token_map["RELIANCE.NS"], 738561)
        self.assertEqual(adapter.instrument_token_map["^NSEI"], 256265)

    def test_scanner_accepts_custom_timeframe(self):
        from indian_quant_platform.scanner.stock_scanner import StockScanner
        engine = MarketDataEngine()
        engine.set_active_adapter("mock")
        scanner = StockScanner(market_engine=engine)
        res = scanner.scan_symbol("RELIANCE.NS", lookback_days=90, timeframe="5m")
        self.assertIsNotNone(res)
        self.assertEqual(res.symbol, "RELIANCE.NS")

    def test_optional_api_auth_middleware_blocks_when_configured(self):
        from fastapi.testclient import TestClient
        from indian_quant_platform.config.settings import settings

        orig_token = settings.api_auth_token
        try:
            settings.api_auth_token = "secret-local-token"
            client = TestClient(app)
            self.assertEqual(client.get("/api/health").status_code, 200)
            self.assertEqual(client.get("/api/portfolio").status_code, 401)
            self.assertEqual(
                client.get("/api/portfolio", headers={"Authorization": "Bearer secret-local-token"}).status_code,
                200,
            )
        finally:
            settings.api_auth_token = orig_token



    def test_rotating_file_logging_configured(self):
        import logging
        from indian_quant_platform.config.logging_config import setup_logging
        from indian_quant_platform.config.settings import settings

        setup_logging()
        test_logger = logging.getLogger("test_audit_hardening")
        test_logger.info("Audit logging verification check")
        for h in logging.getLogger().handlers:
            h.flush()
        self.assertTrue(settings.log_file.exists())
        content = settings.log_file.read_text(encoding="utf-8")
        self.assertIn("Audit logging verification check", content)



    def test_strict_live_data_blocks_synthetic_fallback(self):
        from indian_quant_platform.config.settings import settings

        orig_strict = settings.strict_live_data
        try:
            settings.strict_live_data = True
            engine = MarketDataEngine()
            engine.set_active_adapter("kite")  # Unconfigured kite adapter
            self.assertIsNone(engine.get_latest_quote("RELIANCE.NS"))
        finally:
            settings.strict_live_data = orig_strict



    def test_monte_carlo_and_risk_analytics(self):
        from fastapi.testclient import TestClient
        from indian_quant_platform.backtesting.metrics import run_monte_carlo_stress_test
        from indian_quant_platform.web.api import app, market_engine

        mc = run_monte_carlo_stress_test([1500.0, -800.0, 2200.0, -500.0, 1200.0], 100000.0, n_sims=100)
        self.assertEqual(mc["simulations"], 100)
        self.assertGreaterEqual(mc["p95_max_drawdown_pct"], 0.0)

        market_engine.set_active_adapter("mock")
        client = TestClient(app)
        ra = client.get("/api/risk/analytics")
        self.assertEqual(ra.status_code, 200)
        self.assertIn("var_95_pct", ra.json())
        self.assertIn("matrix", ra.json())

    def test_trade_journal_crud_and_csv_export(self):
        from fastapi.testclient import TestClient
        from indian_quant_platform.web.api import app

        client = TestClient(app)
        post_res = client.post("/api/journal", json={
            "symbol": "RELIANCE.NS",
            "side": "BUY",
            "quantity": 10,
            "entry_price": 2800.0,
            "exit_price": 2900.0,
            "notes": "Test manual fill"
        })
        self.assertEqual(post_res.status_code, 200)
        self.assertEqual(post_res.json()["pnl"], 1000.0)

        list_res = client.get("/api/journal")
        self.assertEqual(list_res.status_code, 200)
        self.assertTrue(any(r["symbol"] == "RELIANCE.NS" for r in list_res.json()))

        csv_res = client.get("/api/journal/export")
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn("RELIANCE.NS", csv_res.text)

    def test_india_vix_mapping_and_scanner_htf_accum(self):
        from indian_quant_platform.data.adapters.kite_readonly import KiteReadOnlyDataAdapter
        from indian_quant_platform.scanner.stock_scanner import StockScanner

        self.assertEqual(KiteReadOnlyDataAdapter.to_kite_tradingsymbol("^INDIAVIX"), "NSE:INDIA VIX")
        engine = MarketDataEngine()
        engine.set_active_adapter("mock")
        scanner = StockScanner(market_engine=engine)
        res = scanner.scan_symbol("RELIANCE.NS", lookback_days=120, timeframe="5m")
        self.assertIsNotNone(res)
        self.assertIn(res.htf_confluence, ("ALIGNED", "DIVERGENT", "UNKNOWN"))
        self.assertGreaterEqual(res.accumulation_pct, 0.0)
        self.assertLessEqual(res.accumulation_pct, 100.0)



    def test_rss_news_scoring_and_telegram_alert(self):
        from unittest.mock import MagicMock, patch
        from indian_quant_platform.alerts.notifier import AlertManager
        from indian_quant_platform.config.settings import settings
        from indian_quant_platform.data.news_rss import score_headline

        self.assertEqual(score_headline("Reliance shares surge on strong quarterly profit"), "POSITIVE")
        self.assertEqual(score_headline("Firm faces SEBI notice and heavy penalty"), "CAUTION")

        orig_tok, orig_cid = settings.telegram_bot_token, settings.telegram_chat_id
        try:
            settings.telegram_bot_token = "bot123"
            settings.telegram_chat_id = "999"
            mgr = AlertManager()
            mock_resp = MagicMock()
            mock_resp.status_code = 200
            with patch("requests.post", return_value=mock_resp) as post_mock:
                ok = mgr._send_telegram_alert("BUY RELIANCE", "Entry 2850", "SUCCESS")
            self.assertTrue(ok)
            self.assertTrue(post_mock.called)
        finally:
            settings.telegram_bot_token = orig_tok
            settings.telegram_chat_id = orig_cid

    def test_autonomous_morning_briefing_eod_and_backup(self):
        from fastapi.testclient import TestClient
        from indian_quant_platform.web.api import app, market_engine

        market_engine.set_active_adapter("mock")
        client = TestClient(app)

        brief = client.get("/api/assistant/morning-briefing")
        self.assertEqual(brief.status_code, 200)
        self.assertIn("vix_risk_profile", brief.json())
        self.assertIn("top_picks", brief.json())

        eod = client.get("/api/assistant/eod-digest")
        self.assertEqual(eod.status_code, 200)
        self.assertIn("signals_count", eod.json())

        bkp = client.post("/api/system/backup")
        self.assertEqual(bkp.status_code, 200)
        self.assertEqual(bkp.json()["status"], "BACKUP_CREATED")



    def test_smart_budget_allocator_small_inr_budget(self):
        from fastapi.testclient import TestClient
        from indian_quant_platform.web.api import app, market_engine

        market_engine.set_active_adapter("mock")
        client = TestClient(app)
        res = client.post("/api/portfolio/allocate", json={"budget_inr": 3000.0, "horizon": "ALL", "max_stocks": 3})
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["budget_inr"], 3000.0)
        self.assertLessEqual(body["allocated_inr"], 3000.0)
        for item in body["allocations"]:
            self.assertGreaterEqual(item["quantity"], 1)
            self.assertLessEqual(item["price"], 3000.0)
            self.assertIn("recommended_strategy", item)



    def test_market_region_switches_fees_and_calendar(self):
        from indian_quant_platform.config.nse_calendar import get_market_session_status
        from indian_quant_platform.config.settings import settings
        from indian_quant_platform.paper_trading.brokerage import IndianBrokerageCalculator

        orig_reg = settings.market_region
        try:
            settings.market_region = "US"
            calc = IndianBrokerageCalculator()
            fees = calc.calculate_fees(100.0, 10, OrderSide.BUY, slippage_pct=0.0)
            self.assertEqual(fees.stt, 0.0)
            self.assertEqual(fees.total_cost, 0.0)

            settings.market_region = "GLOBAL"
            sess = get_market_session_status()
            self.assertTrue(sess["is_open"])
        finally:
            settings.market_region = orig_reg



    def test_options_greeks_and_pcr_max_pain(self):
        from indian_quant_platform.indicators.options_greeks import black_scholes_greeks, compute_pcr_and_max_pain

        ce = black_scholes_greeks(spot=24200.0, strike=24200.0, time_to_expiry_years=7/365.0, volatility=0.14, option_type="CE")
        pe = black_scholes_greeks(spot=24200.0, strike=24200.0, time_to_expiry_years=7/365.0, volatility=0.14, option_type="PE")
        self.assertGreater(ce["price"], 0.0)
        self.assertTrue(0.45 <= ce["delta"] <= 0.65)
        self.assertTrue(-0.65 <= pe["delta"] <= -0.35)

        pcr = compute_pcr_and_max_pain([
            {"strike": 24000, "ce_oi": 100000, "pe_oi": 250000},
            {"strike": 24200, "ce_oi": 200000, "pe_oi": 200000},
            {"strike": 24400, "ce_oi": 300000, "pe_oi": 100000},
        ])
        self.assertEqual(pcr["pcr_oi"], round(550000 / 600000, 2))
        self.assertEqual(pcr["max_pain_strike"], 24200.0)

    def test_portfolio_rebalancer_detects_overweight_stock(self):
        from indian_quant_platform.paper_trading.rebalancer import analyze_and_rebalance_holdings

        holdings = [
            {"tradingsymbol": "HDFCBANK", "quantity": 50, "last_price": 1600.0},   # 80,000 (80%)
            {"tradingsymbol": "ITC", "quantity": 40, "last_price": 500.0},         # 20,000 (20%)
        ]
        res = analyze_and_rebalance_holdings(holdings, max_stock_pct=25.0, max_sector_pct=35.0)
        self.assertEqual(res["total_value_inr"], 100000.0)
        self.assertGreater(len(res["rebalance_suggestions"]), 0)
        self.assertEqual(res["holdings_analysis"][0]["status"], "OVERWEIGHT (>25%)")

    def test_kite_binary_packet_parser_and_new_endpoints(self):
        import struct
        from fastapi.testclient import TestClient
        from indian_quant_platform.data.adapters.kite_ticker_ws import parse_kite_binary_message
        from indian_quant_platform.web.api import app

        # Build a valid 1-packet 8-byte LTP binary frame: token=738561, ltp=2850.50 (285050)
        pkt = struct.pack(">Ii", 738561, 285050)
        frame = struct.pack(">HH", 1, len(pkt)) + pkt
        ticks = parse_kite_binary_message(frame)
        self.assertEqual(len(ticks), 1)
        self.assertEqual(ticks[0]["instrument_token"], 738561)
        self.assertEqual(ticks[0]["last_price"], 2850.50)

        client = TestClient(app)
        oc = client.get("/api/fno/option-chain?spot=24200&days_to_expiry=7")
        self.assertEqual(oc.status_code, 200)
        self.assertEqual(len(oc.json()["chain"]), 11)

        reb = client.get("/api/portfolio/rebalance")
        self.assertEqual(reb.status_code, 200)
        self.assertIn("rebalance_suggestions", reb.json())

        st = client.get("/api/stream/status")
        self.assertEqual(st.status_code, 200)
        self.assertIn("is_streaming", st.json())



    def test_alert_dedup_cooldown_and_ws_tick_cache(self):
        from indian_quant_platform.alerts.notifier import AlertManager, AlertSeverity
        from indian_quant_platform.data.adapters.kite_ticker_ws import KiteTickStreamManager

        mgr = AlertManager()
        a1 = mgr.notify("BUY RELIANCE", "Entry 2850", AlertSeverity.INFO, "SIGNAL", dedup_key="TEST:RELIANCE:BUY", cooldown_minutes=60)
        a2 = mgr.notify("BUY RELIANCE", "Entry 2850", AlertSeverity.INFO, "SIGNAL", dedup_key="TEST:RELIANCE:BUY", cooldown_minutes=60)
        self.assertIsNotNone(a1)
        self.assertIsNone(a2)  # Suppressed within 60-min cooldown

        ws = KiteTickStreamManager()
        ws._running = True
        ws.live_ticks[738561] = {"instrument_token": 738561, "last_price": 2912.50, "close": 2880.00, "volume": 500000}

        eng = MarketDataEngine()
        eng.tick_stream = ws
        eng.adapters["kite"].set_instrument_tokens({"RELIANCE.NS": 738561})
        q = eng.get_latest_quote("RELIANCE.NS")
        self.assertIsNotNone(q)
        self.assertEqual(q["price"], 2912.50)



    def test_drawdown_risk_step_down_and_sensitivity_csrf(self):
        from fastapi.testclient import TestClient
        from indian_quant_platform.web.api import app, market_engine, _oauth_states

        # 1. Drawdown >= 5% halves per-trade risk (1% -> 0.5%)
        self.portfolio.peak_equity = 1100000.0  # Current equity 1000000 -> ~9.09% DD
        sig = TradeSignal(
            symbol="INFY.NS",
            strategy_name="breakout",
            timestamp=datetime.now(),
            signal_type=SignalType.BUY,
            confidence_score=80.0,
            current_price=2000.0,
            suggested_entry=2000.0,
            suggested_stop_loss=1950.0,  # ₹50 stop dist
            suggested_target=2150.0,
            reason="DD step-down test",
            market_regime=MarketRegime.BULLISH_TREND,
        )
        res = self.risk_mgr.evaluate_signal_pre_trade(sig, atr=30.0)
        self.assertTrue(res.is_approved)
        # 0.5% of 10,00,000 = ₹5,000 / ₹50 = 100 shares (halved from 200)
        self.assertEqual(res.approved_quantity, 100)

        # 2. OAuth CSRF state check
        _oauth_states.add("valid_nonce")
        client = TestClient(app)
        csrf_res = client.get("/api/zerodha/callback?request_token=abc&state=bad_nonce")
        self.assertEqual(csrf_res.status_code, 403)
        _oauth_states.discard("valid_nonce")

        # 3. 2D Parameter Sensitivity sweep
        market_engine.set_active_adapter("mock")
        sens = client.post("/api/backtest/sensitivity", json={
            "strategy_name": "trend_following",
            "symbol": "RELIANCE.NS",
            "lookback_days": 180,
            "initial_capital": 1000000.0
        })
        self.assertEqual(sens.status_code, 200)
        self.assertEqual(len(sens.json()["sharpe_matrix"]), 4)



    def test_intraday_chart_timeframe_returns_hhmm_timestamps(self):
        from fastapi.testclient import TestClient
        from indian_quant_platform.web.api import app, market_engine

        market_engine.set_active_adapter("mock")
        client = TestClient(app)
        res = client.get("/api/stock/SBIN.NS/candles?timeframe=5m")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["timeframe"], "5m")
        self.assertGreater(len(body["candles"]), 50)
        self.assertIn(":", body["candles"][0]["date"])  # Must include HH:MM for intraday


    def test_crypto_vault_fernet_pbkdf2_and_env_encryption(self):
        import os
        import tempfile
        from pathlib import Path
        from indian_quant_platform.config.crypto_vault import (
            decrypt_secret,
            encrypt_env_file,
            encrypt_secret,
            is_encrypted,
            mask_secret,
        )

        with tempfile.TemporaryDirectory() as td:
            kf = Path(td) / ".vault.key"
            secret = "kite_super_secret_token_12345"
            enc = encrypt_secret(secret, key_file=kf)
            self.assertTrue(is_encrypted(enc))
            self.assertNotIn(secret, enc)
            self.assertEqual(decrypt_secret(enc, key_file=kf), secret)
            self.assertEqual(mask_secret(secret), "********2345")

            # Test PBKDF2-HMAC-SHA256 master key derivation & mismatch rejection
            os.environ["VAULT_MASTER_KEY"] = "my_strong_master_passphrase_2026"
            try:
                enc_m = encrypt_secret(secret)
                self.assertEqual(decrypt_secret(enc_m), secret)
                os.environ["VAULT_MASTER_KEY"] = "wrong_passphrase"
                with self.assertRaises(ValueError):
                    decrypt_secret(enc_m)
            finally:
                os.environ.pop("VAULT_MASTER_KEY", None)

            # Test .env in-place encryption
            env_file = Path(td) / ".env"
            env_file.write_text("KITE_API_KEY=plain_api_key_abc\nKITE_ACCESS_TOKEN=plain_tok_xyz\nMARKET_REGION=INDIA\n", encoding="utf-8")
            res = encrypt_env_file(env_file, key_file=kf)
            self.assertEqual(sorted(res["encrypted_keys"]), ["KITE_ACCESS_TOKEN", "KITE_API_KEY"])
            content = env_file.read_text(encoding="utf-8")
            self.assertNotIn("plain_api_key_abc", content)
            self.assertNotIn("plain_tok_xyz", content)
            self.assertIn("ENC[fernet:", content)
            self.assertIn("MARKET_REGION=INDIA", content)

    def test_log_redacting_filter_and_security_status_endpoint(self):
        import logging
        from fastapi.testclient import TestClient
        from indian_quant_platform.config.logging_config import SecretRedactingFilter
        from indian_quant_platform.web.api import app

        filt = SecretRedactingFilter()
        rec = logging.LogRecord("test", logging.INFO, __file__, 1, "Authorization: Bearer my_secret_bearer_token access_token=tok_999", (), None)
        filt.filter(rec)
        self.assertNotIn("my_secret_bearer_token", rec.getMessage())
        self.assertNotIn("tok_999", rec.getMessage())
        self.assertIn("[REDACTED]", rec.getMessage())

        client = TestClient(app)
        resp = client.get("/api/security/status")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertIn("Fernet", body["algorithm"])
        self.assertIn("KITE_API_KEY", body["keys"])

    def test_system_watchdog_business_hours_and_sleep_gap(self):
        from datetime import datetime
        from fastapi.testclient import TestClient
        from indian_quant_platform.config.nse_calendar import IST
        from indian_quant_platform.scheduler.system_watchdog import SystemWatchdog, is_business_hours
        from indian_quant_platform.web.api import app

        # Thursday 2026-11-12 10:30 IST -> trading hours
        self.assertTrue(is_business_hours(IST.localize(datetime(2026, 11, 12, 10, 30))))
        # Thursday 2026-11-12 20:00 IST -> off-hours
        self.assertFalse(is_business_hours(IST.localize(datetime(2026, 11, 12, 20, 0))))
        # Sunday 2026-11-15 11:00 IST -> weekend
        self.assertFalse(is_business_hours(IST.localize(datetime(2026, 11, 15, 11, 0))))

        wd = SystemWatchdog(heartbeat_interval_sec=30, gap_threshold_sec=90)
        t0 = wd._last_wall
        res1 = wd.tick(now_wall=t0 + 25, now_ist=IST.localize(datetime(2026, 11, 12, 10, 30)))
        self.assertFalse(res1["gap_detected"])
        self.assertTrue(res1["keep_awake_active"])
        self.assertEqual(res1["process_priority"], "ABOVE_NORMAL")

        # Simulate PC sleeping for 5 minutes (300s)
        res2 = wd.tick(now_wall=t0 + 325, now_ist=IST.localize(datetime(2026, 11, 12, 10, 35)))
        self.assertTrue(res2["gap_detected"])
        status = wd.get_status()
        self.assertEqual(status["sleep_gaps_detected"], 1)
        self.assertEqual(len(status["recent_gaps"]), 1)

        client = TestClient(app)
        resp = client.get("/api/system/watchdog")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "ALIVE")

    def test_local_tls_cert_generation_and_security_headers(self):
        import tempfile
        from pathlib import Path
        from cryptography import x509
        from fastapi.testclient import TestClient
        from indian_quant_platform.config.tls_cert import ensure_local_tls_cert
        from indian_quant_platform.web.api import app

        with tempfile.TemporaryDirectory() as td:
            cert_path, key_path = ensure_local_tls_cert(Path(td))
            self.assertTrue(cert_path.exists())
            self.assertTrue(key_path.exists())
            cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
            san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            dns_names = san.get_values_for_type(x509.DNSName)
            self.assertIn("localhost", dns_names)

        client = TestClient(app)
        resp = client.get("/api/health")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(resp.headers.get("X-Frame-Options"), "DENY")

if __name__ == "__main__":
    unittest.main()
