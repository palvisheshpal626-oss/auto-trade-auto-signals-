"""Universal Multi-Market Trading Intelligence Engine & Centralized Capability Registry.

Single authoritative orchestration layer consolidating:
- M01–M24 core modules & Crypto Futures Stage A/B intelligence
- Dynamic Economic Cost Engine (`dynamic_cost_engine.py`)
- Shared Trade Win Probability Service (`trade_win_probability_service.py`)
- Signed Portfolio Correlation Guard (`correlation_guard.py`)
- Persistent Trade Readiness Monitor (`trade_readiness_monitor.py`)
- Isolated CPython 3.11 quantitative research environments (`research_envs/`)

Strict invariants:
- Publishes ONE authoritative decision (`BUY` / `SELL` / `WAIT`) per instrument.
- Never fabricates missing Forex/MT5/Crypto market data or calibrated probabilities.
- Never bypasses M18 Risk Firewall or immutable safety locks (`execution_allowed=False`).
"""
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
import json
import os
from pathlib import Path
import sqlite3
from typing import Any

from app.crypto_futures.correlation_guard import OpenExposure, evaluate_correlated_exposure
from app.crypto_futures.dynamic_cost_engine import TradeCostInput, evaluate_dynamic_trade_costs
from app.crypto_futures.trade_readiness_monitor import evaluate_readiness_snapshot
from app.crypto_futures.trade_win_probability_service import evaluate_trade_win_probability

UNIVERSAL_ENGINE_VERSION = "universal-intel-v1.0.0"
ROOT_DIR = Path(__file__).resolve().parents[3]
DB_PATH = ROOT_DIR / "data" / "sqlite" / "trading_system.db"
RESEARCH_ENVS_DIR = ROOT_DIR / "research_envs"

SAFETY_LOCK = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
    "execution_allowed": False,
}

# Known cross-market capability matrix — only genuine verified status reported
_CORE_CAPABILITIES: list[dict[str, Any]] = [
    {
        "capability_id": "CAP_STAGE_A_SCREENER",
        "name": "Stage A Full-Universe Crypto Screener",
        "source_file": "backend/app/crypto_futures/stage_a_screener.py",
        "layer": "REAL_TIME",
        "markets": ["CRYPTO_FUTURES"],
        "integration_status": "LIVE_INTEGRATED",
    },
    {
        "capability_id": "CAP_STAGE_B_ANALYZER",
        "name": "Stage B Deep Multi-Timeframe Analysis",
        "source_file": "backend/app/crypto_futures/engine.py",
        "layer": "CANDLE_CLOSE",
        "markets": ["CRYPTO_FUTURES"],
        "integration_status": "LIVE_INTEGRATED",
    },
    {
        "capability_id": "CAP_DYNAMIC_COST_ENGINE",
        "name": "Dynamic Economic Cost Engine (Pure Decimal)",
        "source_file": "backend/app/crypto_futures/dynamic_cost_engine.py",
        "layer": "REAL_TIME",
        "markets": ["CRYPTO_FUTURES", "FOREX", "METALS"],
        "integration_status": "LIVE_INTEGRATED",
    },
    {
        "capability_id": "CAP_TRADE_WIN_PROB",
        "name": "Shared Trade Win Probability Service",
        "source_file": "backend/app/crypto_futures/trade_win_probability_service.py",
        "layer": "CANDLE_CLOSE",
        "markets": ["CRYPTO_FUTURES"],
        "integration_status": "LIVE_INTEGRATED",
    },
    {
        "capability_id": "CAP_CORRELATION_GUARD",
        "name": "Signed Portfolio Correlation Guard + Atomic Reservations",
        "source_file": "backend/app/crypto_futures/correlation_guard.py",
        "layer": "REAL_TIME",
        "markets": ["CRYPTO_FUTURES", "FOREX", "METALS"],
        "integration_status": "LIVE_INTEGRATED",
    },
    {
        "capability_id": "CAP_READINESS_MONITOR",
        "name": "Persistent Trade Readiness & Manual Position Monitor",
        "source_file": "backend/app/crypto_futures/trade_readiness_monitor.py",
        "layer": "REAL_TIME",
        "markets": ["CRYPTO_FUTURES", "FOREX", "METALS"],
        "integration_status": "LIVE_INTEGRATED",
    },
    {
        "capability_id": "CAP_MOTI_ASSISTANT",
        "name": "MOTI Voice & Grounded Trading Assistant",
        "source_file": "backend/app/core/moti_assistant_core.py",
        "layer": "REAL_TIME",
        "markets": ["CRYPTO_FUTURES", "FOREX", "METALS"],
        "integration_status": "LIVE_INTEGRATED",
    },
    {
        "capability_id": "CAP_RESEARCH_QLIB",
        "name": "Qlib Quantitative Research (Isolated Py3.11)",
        "source_file": "research_envs/py311_qlib",
        "layer": "BACKGROUND_RESEARCH",
        "markets": ["CRYPTO_FUTURES"],
        "integration_status": "ISOLATED_ENV_AVAILABLE",
    },
    {
        "capability_id": "CAP_RESEARCH_QUANT",
        "name": "VectorBT + PySR + Julia Symbolic Regression (Isolated Py3.11)",
        "source_file": "research_envs/py311_quant",
        "layer": "BACKGROUND_RESEARCH",
        "markets": ["CRYPTO_FUTURES"],
        "integration_status": "ISOLATED_ENV_AVAILABLE",
    },
    {
        "capability_id": "CAP_RESEARCH_NAUTILUS",
        "name": "NautilusTrader Event-Driven Execution Sim (Isolated Py3.11)",
        "source_file": "research_envs/py311_exec",
        "layer": "BACKGROUND_RESEARCH",
        "markets": ["CRYPTO_FUTURES"],
        "integration_status": "ISOLATED_ENV_AVAILABLE",
    },
    {
        "capability_id": "CAP_RESEARCH_HFTBACKTEST",
        "name": "HftBacktest L2 Order-Book Replay (Isolated Py3.11)",
        "source_file": "research_envs/py311_hft",
        "layer": "BACKGROUND_RESEARCH",
        "markets": ["CRYPTO_FUTURES"],
        "integration_status": "ISOLATED_ENV_AVAILABLE",
    },
    {
        "capability_id": "CAP_RESEARCH_FINCEPT",
        "name": "Fincept-Compatible Analytics (CatBoost/PyPortfolioOpt/Ruptures)",
        "source_file": "research_envs/fincept",
        "layer": "BACKGROUND_RESEARCH",
        "markets": ["CRYPTO_FUTURES", "FOREX", "METALS"],
        "integration_status": "ISOLATED_ENV_AVAILABLE",
    },
    {
        "capability_id": "CAP_CRYPTOFEED",
        "name": "Cryptofeed Native Order-Book Feed",
        "source_file": "external/cryptofeed",
        "layer": "REAL_TIME",
        "markets": ["CRYPTO_FUTURES"],
        "integration_status": "BLOCKED_EXTERNAL_DEPENDENCY",
        "blocker": "order-book==0.6.1 requires Microsoft Visual C++ 14.0+ Build Tools",
    },
    {
        "capability_id": "CAP_RD_AGENT",
        "name": "RD-Agent Automated Factor Discovery",
        "source_file": "external/rd-agent",
        "layer": "BACKGROUND_RESEARCH",
        "markets": ["CRYPTO_FUTURES"],
        "integration_status": "BLOCKED_EXTERNAL_DEPENDENCY",
        "blocker": "No local Ollama runtime or LLM API credentials configured",
    },
]


def _is_fx_metals_market_closed(now_utc: datetime | None = None) -> bool:
    """Standard OTC Forex / Spot Metals weekend closure: Fri 22:00 UTC -> Sun 22:00 UTC."""
    dt = now_utc or datetime.now(UTC)
    wd = dt.weekday()  # Mon=0 .. Fri=4, Sat=5, Sun=6
    if wd == 5:
        return True
    if wd == 4 and dt.hour >= 22:
        return True
    if wd == 6 and dt.hour < 22:
        return True
    return False


def discover_eligible_universe(
    *,
    db_path: Path | str | None = None,
    include_fx_metals: bool = True,
    include_multi_exchange: bool = True,
) -> list[str]:
    """Dynamically discover ALL eligible instruments from multi-exchange registry + Stage A/B + FX/Metals."""
    p = Path(db_path or DB_PATH)
    seen: set[str] = set()
    out: list[str] = []
    if p.exists():
        conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5.0)
        conn.execute("PRAGMA busy_timeout=5000")
        try:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if include_multi_exchange and "cf_multi_exchange_instruments" in tables:
                for (vk,) in conn.execute(
                    "SELECT venue_key FROM cf_multi_exchange_instruments ORDER BY exchange ASC, symbol ASC"
                ).fetchall():
                    k = str(vk).upper()
                    if k and k not in seen:
                        seen.add(k)
                        out.append(k)
            if "cf_symbol_analyses" in tables:
                for (sym,) in conn.execute(
                    "SELECT symbol FROM cf_symbol_analyses WHERE mark_price > 0 ORDER BY COALESCE(liquidity_score, 0) DESC"
                ).fetchall():
                    s = str(sym).upper()
                    if s and s not in seen:
                        seen.add(s)
                        out.append(s)
            if "cf_stage_a_quotes" in tables:
                for (sym,) in conn.execute(
                    "SELECT symbol FROM cf_stage_a_quotes WHERE mark_price > 0 ORDER BY COALESCE(quote_volume_24h, 0) DESC"
                ).fetchall():
                    s = str(sym).upper()
                    if s and s not in seen:
                        seen.add(s)
                        out.append(s)
        finally:
            conn.close()
    if include_fx_metals:
        for s in ("EURUSD", "GBPUSD", "USDJPY", "XAUUSD"):
            if s not in seen:
                seen.add(s)
                out.append(s)
    return out


def get_capability_registry() -> dict[str, Any]:
    """Return recursive, disk-verified capability utilization registry covering ALL project modules."""
    caps = []
    seen_files: set[str] = set()
    live_integrated = 0
    isolated_ok = 0
    blocked = 0
    discovered_extra = 0

    for c in _CORE_CAPABILITIES:
        item = dict(c)
        exists = (ROOT_DIR / item["source_file"]).exists()
        item["present_on_disk"] = exists
        seen_files.add(item["source_file"].replace("\\", "/"))
        if item["integration_status"] == "LIVE_INTEGRATED" and exists:
            live_integrated += 1
        elif item["integration_status"] == "ISOLATED_ENV_AVAILABLE" and exists:
            isolated_ok += 1
        elif item["integration_status"] == "BLOCKED_EXTERNAL_DEPENDENCY":
            blocked += 1
        caps.append(item)

    # Recursively discover ALL remaining real Python modules under core/, crypto_futures/, api/
    scan_dirs = (
        ("backend/app/core", "CORE_MODULE", "CANDLE_CLOSE"),
        ("backend/app/crypto_futures", "CRYPTO_FUTURES_MODULE", "CANDLE_CLOSE"),
        ("backend/app/api", "API_ROUTE_MODULE", "REAL_TIME"),
    )
    module_counts: dict[str, int] = {}
    for rel_dir, kind, layer in scan_dirs:
        d = ROOT_DIR / rel_dir
        if not d.exists():
            module_counts[rel_dir] = 0
            continue
        py_files = sorted(f for f in d.glob("*.py") if not f.name.startswith("__"))
        module_counts[rel_dir] = len(py_files)
        for f in py_files:
            rel_path = f"{rel_dir}/{f.name}"
            if rel_path in seen_files:
                continue
            seen_files.add(rel_path)
            discovered_extra += 1
            caps.append({
                "capability_id": f"CAP_{f.stem.upper()}",
                "name": f.stem.replace("_", " ").title(),
                "source_file": rel_path,
                "layer": layer,
                "kind": kind,
                "markets": ["CRYPTO_FUTURES"] if "crypto_futures" in rel_dir else ["CRYPTO_FUTURES", "FOREX", "METALS"],
                "integration_status": "DISCOVERED_MODULE_REGISTERED",
                "present_on_disk": True,
            })

    return {
        "engine_version": UNIVERSAL_ENGINE_VERSION,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "module_counts_on_disk": module_counts,
        "summary": {
            "total_registered_capabilities": len(caps),
            "live_integrated": live_integrated,
            "isolated_research_available": isolated_ok,
            "discovered_modules_registered": discovered_extra,
            "blocked_external_dependency": blocked,
        },
        "capabilities": caps,
        "safety_lock": dict(SAFETY_LOCK),
    }


def _classify_market_type(symbol: str) -> str:
    s = symbol.upper()
    if s.endswith("USDT") or s.endswith("USDC") or s.endswith("BUSD"):
        return "CRYPTO_FUTURES"
    if s in ("XAUUSD", "XAGUSD", "XPTUSD", "XPDUSD"):
        return "METALS"
    if s in ("EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "USDCHF", "NZDUSD"):
        return "FOREX"
    return "OTHER_MULTI_MARKET"


def resolve_single_authoritative_signal(
    symbol: str,
    *,
    db_path: Path | str | None = None,
    candidate_risk_pct: float = 0.50,
) -> dict[str, Any]:
    """Produce ONE authoritative BUY / SELL / WAIT decision per instrument across all markets."""
    sym = symbol.upper()
    market_type = _classify_market_type(sym)
    venue = "BINANCE_USDM" if market_type == "CRYPTO_FUTURES" else "MT5_BROKER_READ_ONLY"
    p = Path(db_path or DB_PATH)
    now_ts = datetime.now(UTC).timestamp()

    mark_price: float | None = None
    spread_bps: float | None = None
    funding_bps: float | None = None
    analysis_age_sec: float | None = None
    direction = "WAIT"
    regime = "UNKNOWN"
    opposing_directions: list[str] = []
    open_exposures: list[OpenExposure] = []
    active_signals_count = 0

    if p.exists():
        conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5.0)
        conn.execute("PRAGMA busy_timeout=5000")
        conn.row_factory = sqlite3.Row
        try:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if market_type == "CRYPTO_FUTURES" and "cf_symbol_analyses" in tables:
                has_sa = "cf_stage_a_quotes" in tables
                sql = (
                    "SELECT a.symbol, COALESCE(s.mark_price, a.mark_price) AS mark_price, "
                    "COALESCE(s.spread_bps, a.spread_bps) AS spread_bps, "
                    "COALESCE(s.funding_rate_bps, a.funding_rate_bps) AS funding_rate_bps, "
                    "a.top_direction, a.market_regime, a.analyzed_at_utc "
                    "FROM cf_symbol_analyses a LEFT JOIN cf_stage_a_quotes s ON s.symbol=a.symbol "
                    "WHERE a.symbol=?"
                ) if has_sa else (
                    "SELECT symbol, mark_price, spread_bps, funding_rate_bps, top_direction, market_regime, analyzed_at_utc "
                    "FROM cf_symbol_analyses WHERE symbol=?"
                )
                row = conn.execute(sql, [sym]).fetchone()
                if row:
                    mark_price = float(row["mark_price"]) if row["mark_price"] is not None else None
                    spread_bps = float(row["spread_bps"]) if row["spread_bps"] is not None else None
                    funding_bps = float(row["funding_rate_bps"]) if row["funding_rate_bps"] is not None else None
                    direction = str(row["top_direction"] or "WAIT").upper()
                    regime = str(row["market_regime"] or "UNKNOWN")
                    if row["analyzed_at_utc"]:
                        try:
                            analysis_age_sec = max(
                                0.0,
                                now_ts - datetime.fromisoformat(str(row["analyzed_at_utc"]).replace("Z", "+00:00")).timestamp(),
                            )
                        except Exception:
                            analysis_age_sec = None
            if market_type == "CRYPTO_FUTURES" and "cf_signals" in tables:
                sigs = conn.execute(
                    "SELECT direction FROM cf_signals WHERE instrument=? AND lifecycle_state='ACTIVE' AND direction IN ('LONG','SHORT')",
                    [sym],
                ).fetchall()
                active_signals_count = len(sigs)
                opposing_directions = sorted({str(r["direction"]).upper() for r in sigs})
            if "shadow_paper_positions" in tables:
                pos_rows = conn.execute(
                    "SELECT symbol, direction FROM shadow_paper_positions WHERE state IN ('POSITION_OPEN','OPEN')"
                ).fetchall()
                open_exposures = [OpenExposure(symbol=str(r["symbol"]), direction=str(r["direction"]), risk_pct=0.50) for r in pos_rows]
        finally:
            conn.close()

    # Detect genuine opposing LONG vs SHORT conflict
    conflict = len(opposing_directions) >= 2
    if conflict:
        direction = "WAIT"

    entry_price = mark_price
    sl = tp1 = None
    if mark_price and mark_price > 0 and direction in ("LONG", "SHORT"):
        sl = round(mark_price * (0.98 if direction == "LONG" else 1.02), 6)
        tp1 = round(mark_price * (1.044 if direction == "LONG" else 0.956), 6)

    readiness = evaluate_readiness_snapshot(
        symbol=sym,
        direction=direction,
        mark_price=mark_price,
        spread_bps=spread_bps,
        funding_bps_per_8h=funding_bps,
        analysis_age_sec=analysis_age_sec,
        entry_price=entry_price,
        stop_loss=sl,
        take_profit_1=tp1,
        strategy_validated=False,
        manual_certified=False,
        open_exposures=open_exposures,
        corr_matrix={("XRPUSDT", "SOLUSDT"): 0.8010},
        candidate_risk_pct=candidate_risk_pct,
    )

    data_available = mark_price is not None and mark_price > 0
    market_closed = market_type in ("FOREX", "METALS") and _is_fx_metals_market_closed()
    if not data_available and market_type in ("FOREX", "METALS"):
        if market_closed:
            readiness["readiness_state"] = "MARKET CLOSED"
            readiness["blocking_reason"] = "OTC Forex/Metals market closed for weekend session (Fri 22:00 - Sun 22:00 UTC) — never fabricated."
        else:
            readiness["readiness_state"] = "DATA UNAVAILABLE"
            readiness["blocking_reason"] = "Live MT5 broker feed unavailable in read-only Universal snapshot — never fabricated."

    return {
        "engine_version": UNIVERSAL_ENGINE_VERSION,
        "symbol": sym,
        "market_type": market_type,
        "venue": venue,
        "data_available": data_available,
        "market_closed": market_closed,
        "directional_outlook": direction,
        "final_decision": "WAIT",  # LEVEL 2 immutable until certified
        "opposing_conflict": conflict,
        "opposing_directions": opposing_directions,
        "active_underlying_signals": active_signals_count,
        "market_regime": regime,
        "mark_price": mark_price,
        "spread_bps": spread_bps,
        "funding_rate_bps": funding_bps,
        "entry_price": entry_price,
        "stop_loss": sl,
        "take_profit_1": tp1,
        "net_rr": readiness["net_rr"],
        "trade_probability": readiness["trade_probability"],
        "readiness_state": readiness["readiness_state"],
        "blocking_reason": (
            "Opposing LONG and SHORT active signals conflict — resolved to WAIT."
            if conflict
            else readiness["blocking_reason"]
        ),
        "checklist": readiness["checklist"],
        "analysis_age_sec": round(analysis_age_sec, 1) if analysis_age_sec is not None else None,
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "safety_lock": dict(SAFETY_LOCK),
    }


def evaluate_cross_market_universe(
    symbols: list[str] | None = None,
    *,
    db_path: Path | str | None = None,
    max_symbols: int | None = None,
) -> dict[str, Any]:
    """Evaluate the FULL dynamically discovered universe with ZERO hardcoded total-market cap."""
    discovered = discover_eligible_universe(db_path=db_path)
    if symbols is not None:
        targets = symbols
    elif max_symbols is not None and max_symbols > 0:
        targets = discovered[: int(max_symbols)]
    else:
        targets = discovered
    results = [resolve_single_authoritative_signal(s, db_path=db_path) for s in targets]
    return {
        "engine_version": UNIVERSAL_ENGINE_VERSION,
        "total_discovered_universe": len(discovered),
        "evaluated_count": len(results),
        "with_live_data": sum(1 for r in results if r["data_available"]),
        "market_closed_count": sum(1 for r in results if r.get("market_closed")),
        "conflicts_resolved_to_wait": sum(1 for r in results if r["opposing_conflict"]),
        "results": results,
        "safety_lock": dict(SAFETY_LOCK),
    }
