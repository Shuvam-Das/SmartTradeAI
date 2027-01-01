"""Autonomous Assistant Routines: Morning Briefing, VIX-Adaptive Risk, EOD Digest & DB Auto-Backup."""

from __future__ import annotations

import logging
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from indian_quant_platform.config.settings import STORAGE_DIR, settings
from indian_quant_platform.data.database import DatabaseManager, get_db
from indian_quant_platform.data.market_engine import MarketDataEngine

logger = logging.getLogger(__name__)


def backup_database(db_path: Optional[Path] = None, keep_latest: int = 14) -> Path:
    """Creates a timestamped SQLite backup under storage/backups/ and prunes older copies."""
    src = db_path or settings.db_path
    backup_dir = STORAGE_DIR / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = backup_dir / f"quant_platform_{stamp}.db"
    if src.exists():
        shutil.copy2(src, dest)
        logger.info(f"Database backup created: {dest}")

    # Prune older backups
    backups = sorted(backup_dir.glob("quant_platform_*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old_file in backups[keep_latest:]:
        try:
            old_file.unlink()
        except Exception:
            pass
    return dest


def compute_vix_adaptive_risk(market_engine: MarketDataEngine) -> Dict[str, Any]:
    """Adjusts recommended risk budget & ATR stop multiplier based on India VIX (never loosens limits)."""
    vix_quote = market_engine.get_latest_quote("^INDIAVIX")
    vix_val = float(vix_quote["price"]) if (vix_quote and vix_quote.get("price")) else None

    base_risk = settings.risk.max_risk_per_trade_pct
    base_sl_mult = settings.risk.atr_stop_multiplier

    if vix_val is not None and vix_val >= 22.0:
        return {
            "india_vix": vix_val,
            "regime": "EXTREME_VOLATILITY",
            "recommended_risk_pct": round(min(base_risk, 0.5), 2),
            "recommended_sl_atr_mult": round(min(base_sl_mult, 1.5), 2),
            "note": f"India VIX elevated ({vix_val:.2f} >= 22): tighten risk to 0.5% and SL to 1.5x ATR.",
        }
    elif vix_val is not None and vix_val >= 18.0:
        return {
            "india_vix": vix_val,
            "regime": "ELEVATED_VOLATILITY",
            "recommended_risk_pct": round(min(base_risk, 0.75), 2),
            "recommended_sl_atr_mult": round(min(base_sl_mult, 1.75), 2),
            "note": f"India VIX elevated ({vix_val:.2f} >= 18): reduce risk per trade to 0.75%.",
        }

    return {
        "india_vix": vix_val,
        "regime": "NORMAL_VOLATILITY",
        "recommended_risk_pct": base_risk,
        "recommended_sl_atr_mult": base_sl_mult,
        "note": "Normal volatility: standard 1.0% risk budget and 2.0x ATR stop-loss.",
    }


def generate_morning_briefing(
    market_engine: MarketDataEngine,
    scanner: Any,
) -> Dict[str, Any]:
    """Generates pre-market / morning briefing with VIX-adaptive risk and top actionable setups."""
    vix_profile = compute_vix_adaptive_risk(market_engine)
    scan_results = scanner.scan_universe(settings.watchlist, timeframe=settings.scan_timeframe)
    top_picks = [
        {
            "symbol": r.symbol,
            "signal": r.candidate_signal.value,
            "horizon": r.horizon,
            "score": r.composite_score,
            "entry": r.suggested_entry,
            "stop_loss": r.suggested_stop_loss,
            "target": r.suggested_target,
            "regime": r.regime.value,
        }
        for r in scan_results
        if r.candidate_signal.value in ("BUY", "SELL")
    ][:5]

    return {
        "generated_at": datetime.now().isoformat(),
        "vix_risk_profile": vix_profile,
        "stocks_scanned": len(scan_results),
        "top_picks": top_picks,
    }


def generate_eod_digest(db: Optional[DatabaseManager] = None) -> Dict[str, Any]:
    """Summarizes today's signals, alerts, and journal activity at market close."""
    db_mgr = db or get_db()
    today_prefix = datetime.now().strftime("%Y-%m-%d")

    signals_today = db_mgr.fetch_all(
        "SELECT symbol, signal_type, strategy_name, confidence_score FROM signals WHERE timestamp LIKE ? ORDER BY timestamp DESC LIMIT 25;",
        (f"{today_prefix}%",),
    )
    alerts_today = db_mgr.fetch_all(
        "SELECT level, module, message, timestamp FROM system_logs WHERE timestamp LIKE ? ORDER BY timestamp DESC LIMIT 25;",
        (f"{today_prefix}%",),
    )
    journal_today = db_mgr.fetch_all(
        "SELECT symbol, side, quantity, entry_price, exit_price, pnl FROM trade_journal WHERE created_at LIKE ?;",
        (f"{today_prefix}%",),
    )
    total_journal_pnl = round(sum(float(j.get("pnl", 0.0) or 0.0) for j in journal_today), 2)

    return {
        "date": today_prefix,
        "signals_count": len(signals_today),
        "alerts_count": len(alerts_today),
        "journal_trades_count": len(journal_today),
        "journal_realized_pnl_inr": total_journal_pnl,
        "recent_signals": signals_today[:10],
    }
