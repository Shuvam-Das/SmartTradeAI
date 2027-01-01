"""Unified SmartTrade AI v3.0 smoke, safety-gate, and integration tests."""

from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.app.core.config import Settings
from backend.app.core.logger import redact_secrets


class TestHybridSafetyConfig(unittest.TestCase):
    def test_default_mode_is_paper_and_locked(self) -> None:
        cfg = Settings(_env_file=None)
        self.assertTrue(cfg.PAPER_TRADING)
        self.assertFalse(cfg.LIVE_EXECUTION_ENABLED)
        self.assertTrue(cfg.REQUIRE_USER_APPROVAL)
        self.assertFalse(cfg.USE_EXTERNAL_MCP)
        self.assertFalse(cfg.is_live_execution_allowed)
        self.assertEqual(cfg.execution_mode, "PAPER")

    def test_read_only_when_paper_false_but_live_lock_false(self) -> None:
        cfg = Settings(_env_file=None, PAPER_TRADING=False, LIVE_EXECUTION_ENABLED=False)
        self.assertFalse(cfg.is_live_execution_allowed)
        self.assertEqual(cfg.execution_mode, "READ_ONLY")

    def test_live_only_when_both_flags_explicitly_set(self) -> None:
        cfg = Settings(_env_file=None, PAPER_TRADING=False, LIVE_EXECUTION_ENABLED=True)
        self.assertTrue(cfg.is_live_execution_allowed)
        self.assertEqual(cfg.execution_mode, "LIVE")

    def test_trade_safety_gate_blocks_when_locked(self) -> None:
        from fastapi import HTTPException
        from backend.app.routes import trade_routes

        fake = Settings(_env_file=None, PAPER_TRADING=False, LIVE_EXECUTION_ENABLED=False)
        with patch.object(trade_routes, "settings", fake):
            with self.assertRaises(HTTPException) as ctx:
                trade_routes._enforce_execution_safety_gate()
            self.assertEqual(ctx.exception.status_code, 403)


class TestSecretRedaction(unittest.TestCase):
    def test_redacts_bearer_and_keys_and_fernet(self) -> None:
        sample = (
            "Authorization: Bearer sk_test_secret_123456789 "
            "api_key=MY_KEY_999 token=ENC[fernet:gAAAAABtesttoken]"
        )
        redacted = redact_secrets(sample)
        self.assertNotIn("sk_test_secret_123456789", redacted)
        self.assertNotIn("MY_KEY_999", redacted)
        self.assertNotIn("gAAAAABtesttoken", redacted)
        self.assertIn("[REDACTED]", redacted)
        self.assertIn("[REDACTED_ENC_SECRET]", redacted)


class TestQuantBridgeRoutes(unittest.TestCase):
    def test_quant_router_endpoints_registered(self) -> None:
        from backend.app.routes.quant_routes import router

        paths = {route.path for route in router.routes}
        expected = {
            "/safety-mode",
            "/health",
            "/system/calendar",
            "/system/watchdog",
            "/security/status",
            "/security/encrypt-env",
            "/brokerage/estimate",
            "/trade-ticket",
            "/scanner",
            "/strategies/auto-generate",
            "/portfolio/allocate",
            "/portfolio/rebalance",
            "/ml/train",
            "/risk/analytics",
            "/fno/option-chain",
            "/news/sentiment",
            "/assistant/morning-briefing",
            "/assistant/eod-digest",
        }
        missing = expected - paths
        self.assertFalse(missing, f"Missing expected quant endpoints: {missing}")

    def test_nse_calendar_and_brokerage_direct(self) -> None:
        from backend.app.routes.quant_routes import (
            BrokerageEstimateRequest,
            estimate_indian_brokerage,
            get_safety_mode,
            nse_calendar_status,
        )

        safety = get_safety_mode()
        self.assertIn("execution_mode", safety)
        self.assertTrue(safety["read_only_quant_adapter"])

        cal = nse_calendar_status()
        self.assertIsInstance(cal, dict)

        fees = estimate_indian_brokerage(
            BrokerageEstimateRequest(price=1000.0, quantity=10, side="BUY", is_intraday=False)
        )
        self.assertEqual(fees["turnover"], 10000.0)
        self.assertGreater(fees["total_cost"], 0.0)
        self.assertGreater(fees["stt"], 0.0)
        self.assertGreater(fees["gst"], 0.0)


class TestUnifiedRepoHygiene(unittest.TestCase):
    def test_no_env_or_db_files_tracked_in_git(self) -> None:
        import subprocess
        root = Path(__file__).resolve().parent.parent
        tracked = subprocess.check_output(["git", "ls-files"], cwd=root, text=True).splitlines()
        self.assertNotIn(".env", tracked, ".env must not be tracked by git")
        self.assertNotIn("indian_quant_platform/.env", tracked)
        self.assertIn(".env", (root / ".gitignore").read_text(encoding="utf-8").splitlines())
        self.assertTrue((root / ".env.example").exists())
        self.assertTrue((root / "frontend" / "src" / "pages" / "QuantLab.jsx").exists())
        self.assertTrue((root / "frontend" / "src" / "pages" / "CapitalAllocator.jsx").exists())
        self.assertTrue((root / "frontend" / "src" / "pages" / "TradeTicket.jsx").exists())
        self.assertTrue((root / "frontend" / "src" / "pages" / "SecurityVault.jsx").exists())


if __name__ == "__main__":
    unittest.main()
