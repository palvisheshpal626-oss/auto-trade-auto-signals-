"""Persistent Crypto Futures Signal Lifecycle, Transparent Ranking & Performance Store (§11-§13).

Enforces:
- Every signal persisted in SQLite (`cf_signals`, `cf_signal_transitions`).
- Strict ALLOWED_SIGNAL_TRANSITIONS state machine (`DETECTED -> ANALYSING -> ... -> TP1_HIT/TP2_HIT/SL_HIT/EXPIRED/...`).
- Transparent 0-100 documented ranking breakdown across 13 objective components.
- Never fabricates calibrated probabilities (`UNAVAILABLE` until >=30 OOS/resolved samples).
- Conservative anti-lookahead outcome evaluator (closed candles only; SL wins if both SL & TP hit same bar).
- Mirrors Futures signals into `mm_unified_signals` for dashboard consistency.
"""

from __future__ import annotations

import hashlib
import json
import math
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from loguru import logger

from app.crypto_futures.models import (
    ALLOWED_SIGNAL_TRANSITIONS,
    CONTRACT_TYPE_TARGET,
    PROVIDER_ID,
    TERMINAL_STATES,
    TF_SECONDS_MAP,
    DerivativesMetricsSnapshot,
    FuturesCandle,
    FuturesContractMeta,
    FuturesRegimeResult,
    FuturesSignalDirection,
    FuturesSignalLifecycle,
    FuturesSignalRecord,
    MTFAnalysisResult,
    SignalTransitionRecord,
    TimeframeSnapshot,
)
from app.crypto_futures.probability_engine import (
    PROB_MODEL_VERSION,
    build_strategy_leaderboard,
    build_ten_signal_view,
    calibrate_probability_model,
    compute_bucket_metrics,
    execution_mode_for_signal,
    group_signals_by,
    predict_calibrated_prob,
    rank_band_for_signal,
    wilson_ci_95,
)
from app.crypto_futures.strategies import STRATEGY_REGISTRY
from app.persistence.sqlite_store import SQLiteStore

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS cf_scan_cycles (
    scan_id TEXT PRIMARY KEY,
    started_at_utc TEXT NOT NULL,
    completed_at_utc TEXT NOT NULL,
    duration_ms REAL NOT NULL DEFAULT 0,
    universe_eligible INTEGER NOT NULL DEFAULT 0,
    selected_count INTEGER NOT NULL DEFAULT 0,
    scanned_ok INTEGER NOT NULL DEFAULT 0,
    scanned_failed INTEGER NOT NULL DEFAULT 0,
    ws_connected INTEGER NOT NULL DEFAULT 0,
    signals_created INTEGER NOT NULL DEFAULT 0,
    signals_dedup INTEGER NOT NULL DEFAULT 0,
    signals_resolved INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    payload_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_cf_cycles_ts ON cf_scan_cycles(completed_at_utc DESC);

CREATE TABLE IF NOT EXISTS cf_symbol_analyses (
    symbol TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    contract_type TEXT NOT NULL,
    liquidity_tier TEXT NOT NULL,
    liquidity_score REAL NOT NULL DEFAULT 0,
    data_state TEXT NOT NULL,
    transport TEXT NOT NULL,
    bid REAL,
    ask REAL,
    mark_price REAL,
    index_price REAL,
    spread_bps REAL,
    freshness_seconds REAL,
    quote_volume_24h REAL NOT NULL DEFAULT 0,
    open_interest_usd REAL,
    funding_rate_bps REAL,
    basis_bps REAL,
    market_regime TEXT NOT NULL,
    mtf_alignment TEXT NOT NULL,
    top_signal_id TEXT,
    top_direction TEXT NOT NULL DEFAULT 'WAIT',
    top_rank_score REAL NOT NULL DEFAULT 0,
    analyzed_at_utc TEXT NOT NULL,
    payload_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cf_signals (
    signal_id TEXT PRIMARY KEY,
    dedup_key TEXT NOT NULL UNIQUE,
    instrument TEXT NOT NULL,
    provider TEXT NOT NULL,
    contract_type TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    direction TEXT NOT NULL,
    strategy_id TEXT NOT NULL,
    lifecycle_state TEXT NOT NULL,
    outcome TEXT NOT NULL,
    execution_mode TEXT NOT NULL,
    execution_eligible INTEGER NOT NULL DEFAULT 0,
    rank_score REAL NOT NULL DEFAULT 0,
    realized_r REAL,
    realized_net_r REAL,
    generation_timestamp_utc TEXT NOT NULL,
    expiry_timestamp_utc TEXT NOT NULL,
    closed_at_utc TEXT,
    payload_json TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cf_sig_sym ON cf_signals(instrument, lifecycle_state);
CREATE INDEX IF NOT EXISTS idx_cf_sig_strat ON cf_signals(strategy_id, timeframe, outcome);

CREATE TABLE IF NOT EXISTS cf_signal_transitions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    signal_id TEXT NOT NULL,
    from_state TEXT,
    to_state TEXT NOT NULL,
    reason TEXT NOT NULL,
    timestamp_utc TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cf_tr_sig ON cf_signal_transitions(signal_id);

CREATE TABLE IF NOT EXISTS cf_strategy_validations (
    validation_id TEXT PRIMARY KEY,
    strategy_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    status TEXT NOT NULL,
    oos_trades INTEGER NOT NULL DEFAULT 0,
    oos_win_rate_pct REAL,
    oos_profit_factor REAL,
    oos_expectancy_r REAL,
    oos_max_dd_pct REAL,
    tested_at_utc TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    UNIQUE(strategy_id, symbol, timeframe)
);
"""


def compute_transparent_rank(
    *,
    meta: FuturesContractMeta | None,
    snap: TimeframeSnapshot,
    mtf: MTFAnalysisResult,
    deriv: DerivativesMetricsSnapshot,
    regime: FuturesRegimeResult,
    strategy_id: str,
    direction: str,
    rr_tp1: float | None,
    total_cost_bps: float,
    validation_status: str,
    expected_net_r: float | None,
    patterns_count: int,
) -> tuple[float, dict[str, float]]:
    """Explicit documented 0-100 ranking formula (§12). No black-box AI scores."""
    weights = {
        "data_quality": 10.0,
        "liquidity": 10.0,
        "spread": 8.0,
        "volatility": 6.0,
        "trend_alignment": 8.0,
        "mtf_confluence": 10.0,
        "pattern_confirmation": 7.0,
        "derivatives_confirmation": 10.0,
        "strategy_validation": 10.0,
        "expected_net_value": 8.0,
        "cost_efficiency": 5.0,
        "risk_reward": 4.0,
        "regime_fit": 4.0,
    }
    dq = (meta.data_quality_score if meta else 0.7) * weights["data_quality"]
    liq = ((meta.liquidity_score if meta else 50.0) / 100.0) * weights["liquidity"]
    spr_bps = (deriv.spread_bps if deriv.spread_bps is not None else (meta.spread_bps if meta and meta.spread_bps is not None else 8.0))
    spr = max(0.0, min(1.0, 1.0 - spr_bps / 20.0)) * weights["spread"]
    natr = snap.natr14 or 0.5
    # Sweet spot for intraday Futures: 0.35% - 2.2% ATR/price
    vol_fit = 1.0 if 0.35 <= natr <= 2.2 else (0.5 if 0.15 <= natr <= 3.5 else 0.2)
    vol = vol_fit * weights["volatility"]
    trend = (
        weights["trend_alignment"]
        if (direction == "LONG" and snap.trend == "BULLISH") or (direction == "SHORT" and snap.trend == "BEARISH")
        else (weights["trend_alignment"] * 0.4 if snap.trend == "NEUTRAL" else 0.0)
    )
    mtf_ratio = mtf.aligned_count / max(1, mtf.evaluated_count)
    mtf_sc = (
        mtf_ratio * weights["mtf_confluence"]
        if (direction == "LONG" and mtf.overall_alignment == "BULLISH_ALIGNED")
        or (direction == "SHORT" and mtf.overall_alignment == "BEARISH_ALIGNED")
        else mtf_ratio * weights["mtf_confluence"] * 0.35
    )
    pat = min(1.0, patterns_count / 4.0) * weights["pattern_confirmation"]
    d_sc = deriv.derivatives_score
    if direction == "LONG":
        der = max(0.0, min(1.0, (d_sc + 100.0) / 200.0)) * weights["derivatives_confirmation"]
    elif direction == "SHORT":
        der = max(0.0, min(1.0, (-d_sc + 100.0) / 200.0)) * weights["derivatives_confirmation"]
    else:
        der = 0.4 * weights["derivatives_confirmation"]

    val_map = {"VALIDATED_OOS": 1.0, "FRAGILE_STRESS": 0.45, "INSUFFICIENT_SAMPLE": 0.25, "NOT_TESTED": 0.2, "NEGATIVE_EXPECTANCY": 0.0, "NOT_TESTED_NEEDS_DERIVATIVES": 0.2}
    sval = val_map.get(validation_status, 0.2) * weights["strategy_validation"]
    if expected_net_r is not None:
        ev = max(0.0, min(1.0, (expected_net_r + 0.2) / 0.8)) * weights["expected_net_value"]
    else:
        ev = 0.0  # Honestly zero EV points when unvalidated
    cost_eff = max(0.0, min(1.0, 1.0 - total_cost_bps / 40.0)) * weights["cost_efficiency"]
    rr = max(0.0, min(1.0, ((rr_tp1 or 0.0) - 0.8) / 1.7)) * weights["risk_reward"]
    rfit = weights["regime_fit"] if strategy_id in regime.eligible_strategy_families else 0.0

    breakdown = {
        k: round(v, 2)
        for k, v in (
            ("data_quality", dq),
            ("liquidity", liq),
            ("spread", spr),
            ("volatility", vol),
            ("trend_alignment", trend),
            ("mtf_confluence", mtf_sc),
            ("pattern_confirmation", pat),
            ("derivatives_confirmation", der),
            ("strategy_validation", sval),
            ("expected_net_value", ev),
            ("cost_efficiency", cost_eff),
            ("risk_reward", rr),
            ("regime_fit", rfit),
        )
    }
    return round(sum(breakdown.values()), 2), breakdown


def format_calibration_rejection_reason(
    cal_status: str,
    sample_size: int,
    min_floor: int = 30,
) -> str:
    """Return a structured, non-contradictory explanation for non-CALIBRATED states."""
    st = (cal_status or "UNAVAILABLE").upper()
    n = int(sample_size or 0)
    floor = int(min_floor or 30)
    if st == "PRELIMINARY_CALIBRATION":
        return (
            f"Calibration status is PRELIMINARY_CALIBRATION (n={n} resolved >= {floor} floor; "
            f"full CALIBRATED promotion requires independent OOS validation, 60+ clusters, and positive BSS)."
        )
    if st == "BACKTEST_OOS_ONLY":
        return (
            f"Calibration status is BACKTEST_OOS_ONLY (n={n}/{floor} live forward trades; "
            f"historical backtest OOS exists but prospective forward calibration is incomplete)."
        )
    if n < floor:
        return f"Calibrated probability UNAVAILABLE (n={n} < {floor} required resolved forward trades)."
    return (
        f"Calibration status is {st} (n={n}, floor={floor}; "
        f"calibration quality checks not yet passed)."
    )


def compute_adaptive_ttl_hours(timeframe: str, strategy_id: str) -> float:
    """Return timeframe- and strategy-appropriate signal validity / holding TTL (hours).

    Prevents premature 4h expirations on swing/trend/multi-timeframe setups while
    keeping momentum and liquidity-sweep setups tightly bounded.
    """
    tf = (timeframe or "M15").upper()
    sid = (strategy_id or "").upper()
    is_fast = any(k in sid for k in ("MOMENTUM", "LIQUIDITY_SWEEP", "REVERSAL", "SCALP"))
    table = {
        "M15": (8.0, 12.0),
        "M30": (12.0, 18.0),
        "H1": (24.0, 48.0),
        "H4": (72.0, 120.0),
        "D1": (240.0, 336.0),
    }
    fast_h, swing_h = table.get(tf, (12.0, 24.0))
    return fast_h if is_fast else swing_h


class FuturesSignalStore:
    """Thread-safe SQLite store managing Crypto Futures signals, validations & scan cycles."""

    def __init__(self, sqlite: SQLiteStore) -> None:
        self.sqlite = sqlite
        self._ready = False

    def ensure_schema(self) -> None:
        if self._ready:
            return
        try:
            conn = self.sqlite._connect()
            try:
                conn.executescript(_SCHEMA_SQL)
            finally:
                conn.close()
            self._ready = True
        except Exception as exc:
            logger.warning("cf SQLite schema init warning: {}", exc)

    def transition(self, sig: FuturesSignalRecord, to_state: FuturesSignalLifecycle, reason: str) -> SignalTransitionRecord | None:
        cur = sig.lifecycle_state
        if to_state not in ALLOWED_SIGNAL_TRANSITIONS.get(cur, frozenset()):
            logger.debug("Invalid cf transition {} -> {} for {}", cur, to_state, sig.signal_id)
            return None
        tr = SignalTransitionRecord(
            from_state=cur.value,
            to_state=to_state.value,
            timestamp_utc=datetime.now(UTC).isoformat(),
            reason=reason,
        )
        sig.lifecycle_state = to_state
        sig.transitions.append(tr)
        return tr

    def upsert_signal(self, sig: FuturesSignalRecord, new_transitions: list[SignalTransitionRecord]) -> None:
        self.ensure_schema()
        now_iso = datetime.now(UTC).isoformat()
        with self.sqlite.transaction() as conn:
            conn.execute(
                """
                INSERT INTO cf_signals (
                    signal_id, dedup_key, instrument, provider, contract_type, timeframe,
                    direction, strategy_id, lifecycle_state, outcome, execution_mode,
                    execution_eligible, rank_score, realized_r, realized_net_r,
                    generation_timestamp_utc, expiry_timestamp_utc, closed_at_utc,
                    payload_json, updated_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(signal_id) DO UPDATE SET
                    lifecycle_state=excluded.lifecycle_state,
                    outcome=excluded.outcome,
                    execution_eligible=excluded.execution_eligible,
                    rank_score=excluded.rank_score,
                    realized_r=excluded.realized_r,
                    realized_net_r=excluded.realized_net_r,
                    closed_at_utc=excluded.closed_at_utc,
                    payload_json=excluded.payload_json,
                    updated_at_utc=excluded.updated_at_utc;
                """,
                (
                    sig.signal_id, sig.dedup_key, sig.instrument, sig.provider, sig.contract_type,
                    sig.timeframe, sig.direction.value, sig.strategy_id, sig.lifecycle_state.value,
                    sig.outcome, sig.execution_mode, 1 if sig.execution_eligible else 0,
                    sig.rank_score, sig.realized_r, sig.realized_net_r,
                    sig.generation_timestamp_utc, sig.expiry_timestamp_utc, sig.closed_at_utc,
                    sig.model_dump_json(), now_iso,
                ),
            )
            if new_transitions:
                conn.executemany(
                    "INSERT INTO cf_signal_transitions (signal_id, from_state, to_state, reason, timestamp_utc) VALUES (?, ?, ?, ?, ?)",
                    [(sig.signal_id, t.from_state, t.to_state, t.reason, t.timestamp_utc) for t in new_transitions],
                )

    def get_by_dedup_key(self, dedup_key: str) -> FuturesSignalRecord | None:
        self.ensure_schema()
        conn = self.sqlite._connect()
        try:
            row = conn.execute("SELECT payload_json FROM cf_signals WHERE dedup_key = ?", (dedup_key,)).fetchone()
            return FuturesSignalRecord.model_validate_json(row["payload_json"]) if row else None
        finally:
            conn.close()

    def get_signal(self, signal_id: str) -> FuturesSignalRecord | None:
        self.ensure_schema()
        conn = self.sqlite._connect()
        try:
            row = conn.execute("SELECT payload_json FROM cf_signals WHERE signal_id = ?", (signal_id,)).fetchone()
            return FuturesSignalRecord.model_validate_json(row["payload_json"]) if row else None
        finally:
            conn.close()

    def list_signals(
        self,
        *,
        symbol: str | None = None,
        direction: str | None = None,
        state: str | None = None,
        strategy_id: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        self.ensure_schema()
        where: list[str] = []
        args: list[Any] = []
        if symbol:
            where.append("instrument = ?")
            args.append(symbol.upper())
        if direction and direction.upper() != "ALL":
            where.append("direction = ?")
            args.append(direction.upper())
        if state and state.upper() != "ALL":
            where.append("lifecycle_state = ?")
            args.append(state.upper())
        if strategy_id and strategy_id.upper() != "ALL":
            where.append("strategy_id = ?")
            args.append(strategy_id.upper())
        sql = "SELECT payload_json FROM cf_signals"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY generation_timestamp_utc DESC LIMIT ?"
        args.append(limit)
        conn = self.sqlite._connect()
        try:
            rows = conn.execute(sql, tuple(args)).fetchall()
            return [json.loads(r["payload_json"]) for r in rows]
        finally:
            conn.close()

    def get_validation(self, strategy_id: str, symbol: str, timeframe: str) -> dict[str, Any] | None:
        self.ensure_schema()
        conn = self.sqlite._connect()
        try:
            row = conn.execute(
                "SELECT payload_json FROM cf_strategy_validations WHERE strategy_id=? AND symbol=? AND timeframe=?",
                (strategy_id, symbol.upper(), timeframe.upper()),
            ).fetchone()
            return json.loads(row["payload_json"]) if row else None
        finally:
            conn.close()

    def save_validation(self, rec: dict[str, Any]) -> None:
        self.ensure_schema()
        vid = f"cfv-{hashlib.sha256(f'{rec['strategy_id']}|{rec['symbol']}|{rec['timeframe']}'.encode()).hexdigest()[:12]}"
        with self.sqlite.transaction() as conn:
            conn.execute(
                """
                INSERT INTO cf_strategy_validations (
                    validation_id, strategy_id, symbol, timeframe, status,
                    oos_trades, oos_win_rate_pct, oos_profit_factor, oos_expectancy_r,
                    oos_max_dd_pct, tested_at_utc, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(strategy_id, symbol, timeframe) DO UPDATE SET
                    status=excluded.status,
                    oos_trades=excluded.oos_trades,
                    oos_win_rate_pct=excluded.oos_win_rate_pct,
                    oos_profit_factor=excluded.oos_profit_factor,
                    oos_expectancy_r=excluded.oos_expectancy_r,
                    oos_max_dd_pct=excluded.oos_max_dd_pct,
                    tested_at_utc=excluded.tested_at_utc,
                    payload_json=excluded.payload_json;
                """,
                (
                    vid, rec["strategy_id"], rec["symbol"].upper(), rec["timeframe"].upper(),
                    rec["status"], int(rec.get("oos_trades") or 0),
                    rec.get("oos_win_rate_pct"), rec.get("oos_profit_factor"),
                    rec.get("oos_expectancy_r"), rec.get("oos_max_dd_pct"),
                    rec.get("tested_at_utc") or datetime.now(UTC).isoformat(),
                    json.dumps(rec, default=str),
                ),
            )

    def list_validations(self, *, symbol: str | None = None, strategy_id: str | None = None) -> list[dict[str, Any]]:
        self.ensure_schema()
        where: list[str] = []
        args: list[Any] = []
        if symbol:
            where.append("symbol = ?")
            args.append(symbol.upper())
        if strategy_id:
            where.append("strategy_id = ?")
            args.append(strategy_id.upper())
        sql = "SELECT payload_json FROM cf_strategy_validations"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY strategy_id, symbol, timeframe"
        conn = self.sqlite._connect()
        try:
            rows = conn.execute(sql, tuple(args)).fetchall()
            return [json.loads(r["payload_json"]) for r in rows]
        finally:
            conn.close()

    def record_cycle(self, cycle: dict[str, Any]) -> None:
        self.ensure_schema()
        with self.sqlite.transaction() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO cf_scan_cycles (
                    scan_id, started_at_utc, completed_at_utc, duration_ms,
                    universe_eligible, selected_count, scanned_ok, scanned_failed,
                    ws_connected, signals_created, signals_dedup, signals_resolved,
                    error, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cycle["scan_id"], cycle["started_at_utc"], cycle["completed_at_utc"],
                    float(cycle.get("duration_ms") or 0.0), int(cycle.get("universe_eligible") or 0),
                    int(cycle.get("selected_count") or 0), int(cycle.get("scanned_ok") or 0),
                    int(cycle.get("scanned_failed") or 0), 1 if cycle.get("ws_connected") else 0,
                    int(cycle.get("signals_created") or 0), int(cycle.get("signals_dedup") or 0),
                    int(cycle.get("signals_resolved") or 0), cycle.get("error"),
                    json.dumps(cycle, default=str),
                ),
            )

    def list_cycles(self, limit: int = 20) -> list[dict[str, Any]]:
        self.ensure_schema()
        conn = self.sqlite._connect()
        try:
            rows = conn.execute(
                "SELECT payload_json FROM cf_scan_cycles ORDER BY completed_at_utc DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [json.loads(r["payload_json"]) for r in rows]
        finally:
            conn.close()

    def upsert_symbol_analysis(self, doc: dict[str, Any]) -> None:
        self.ensure_schema()
        with self.sqlite.transaction() as conn:
            conn.execute(
                """
                INSERT INTO cf_symbol_analyses (
                    symbol, provider, contract_type, liquidity_tier, liquidity_score,
                    data_state, transport, bid, ask, mark_price, index_price, spread_bps,
                    freshness_seconds, quote_volume_24h, open_interest_usd, funding_rate_bps,
                    basis_bps, market_regime, mtf_alignment, top_signal_id, top_direction,
                    top_rank_score, analyzed_at_utc, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(symbol) DO UPDATE SET
                    liquidity_tier=excluded.liquidity_tier,
                    liquidity_score=excluded.liquidity_score,
                    data_state=excluded.data_state,
                    transport=excluded.transport,
                    bid=excluded.bid,
                    ask=excluded.ask,
                    mark_price=excluded.mark_price,
                    index_price=excluded.index_price,
                    spread_bps=excluded.spread_bps,
                    freshness_seconds=excluded.freshness_seconds,
                    quote_volume_24h=excluded.quote_volume_24h,
                    open_interest_usd=excluded.open_interest_usd,
                    funding_rate_bps=excluded.funding_rate_bps,
                    basis_bps=excluded.basis_bps,
                    market_regime=excluded.market_regime,
                    mtf_alignment=excluded.mtf_alignment,
                    top_signal_id=excluded.top_signal_id,
                    top_direction=excluded.top_direction,
                    top_rank_score=excluded.top_rank_score,
                    analyzed_at_utc=excluded.analyzed_at_utc,
                    payload_json=excluded.payload_json;
                """,
                (
                    doc["symbol"], PROVIDER_ID, CONTRACT_TYPE_TARGET,
                    doc.get("liquidity_tier", "TIER_3"), float(doc.get("liquidity_score") or 0.0),
                    doc.get("data_state", "UNKNOWN"), doc.get("transport", "REST_FALLBACK"),
                    doc.get("bid"), doc.get("ask"), doc.get("mark_price"), doc.get("index_price"),
                    doc.get("spread_bps"), doc.get("freshness_seconds"),
                    float(doc.get("quote_volume_24h") or 0.0),
                    doc.get("open_interest_usd"), doc.get("funding_rate_bps"), doc.get("basis_bps"),
                    doc.get("market_regime", "UNCERTAIN"), doc.get("mtf_alignment", "NEUTRAL"),
                    doc.get("top_signal_id"), doc.get("top_direction", "WAIT"),
                    float(doc.get("top_rank_score") or 0.0),
                    doc["analyzed_at_utc"], json.dumps(doc, default=str),
                ),
            )

    def list_symbol_analyses(self, limit: int = 100) -> list[dict[str, Any]]:
        self.ensure_schema()
        conn = self.sqlite._connect()
        try:
            rows = conn.execute(
                "SELECT payload_json FROM cf_symbol_analyses ORDER BY top_rank_score DESC, liquidity_score DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [json.loads(r["payload_json"]) for r in rows]
        finally:
            conn.close()

    def get_symbol_analysis(self, symbol: str) -> dict[str, Any] | None:
        self.ensure_schema()
        conn = self.sqlite._connect()
        try:
            row = conn.execute("SELECT payload_json FROM cf_symbol_analyses WHERE symbol = ?", (symbol.upper(),)).fetchone()
            return json.loads(row["payload_json"]) if row else None
        finally:
            conn.close()

    def create_signal(
        self,
        *,
        symbol: str,
        timeframe: str,
        strategy_id: str,
        strategy_version: str,
        direction: FuturesSignalDirection,
        candle_ts_utc: str,
        meta: FuturesContractMeta | None,
        snap: TimeframeSnapshot,
        mtf: MTFAnalysisResult,
        deriv: DerivativesMetricsSnapshot,
        regime: FuturesRegimeResult,
        entry_low: float | None,
        entry_high: float | None,
        entry_ref: float | None,
        stop_loss: float | None,
        tp1: float | None,
        tp2: float | None,
        trigger_condition: str,
        invalidation_conditions: list[str],
        reasons: list[str],
        rejection_reasons: list[str],
        patterns: list[str],
        ttl_hours: float = 4.0,
    ) -> tuple[FuturesSignalRecord, bool]:
        """Deduplicate, score, transition, and persist a Crypto Futures signal."""
        self.ensure_schema()
        sym = symbol.upper()
        tf = timeframe.upper()
        bucket = candle_ts_utc[:16]
        dedup_key = hashlib.sha256(f"{sym}|{PROVIDER_ID}|{tf}|{strategy_id}|{bucket}".encode()).hexdigest()[:24]
        existing = self.get_by_dedup_key(dedup_key)
        if existing is not None:
            return existing, False

        now = datetime.now(UTC)
        # Cost model: Binance Futures VIP0 taker 5 bps entry + 5 bps exit = 10 bps
        fee_bps = 10.0
        spr_bps = deriv.spread_bps if deriv.spread_bps is not None else (meta.spread_bps if meta and meta.spread_bps is not None else 4.0)
        slip_bps = round(max(2.0, spr_bps * 0.75), 3)
        fund_24 = deriv.estimated_funding_cost_24h_bps_long if direction == FuturesSignalDirection.LONG else deriv.estimated_funding_cost_24h_bps_short
        est_fund_bps = round((fund_24 or 0.0) * (ttl_hours / 24.0), 3)
        total_cost_bps = round(fee_bps + slip_bps + max(0.0, est_fund_bps), 3)

        rr1 = rr2 = cost_r = None
        if entry_ref and stop_loss and entry_ref > 0:
            risk = abs(entry_ref - stop_loss)
            if risk > 0:
                if tp1 is not None:
                    rr1 = round(abs(tp1 - entry_ref) / risk, 3)
                if tp2 is not None:
                    rr2 = round(abs(tp2 - entry_ref) / risk, 3)
                risk_bps = (risk / entry_ref) * 10000.0
                if risk_bps > 0:
                    cost_r = round(total_cost_bps / risk_bps, 4)

        val_rec = self.get_validation(strategy_id, sym, tf)
        val_status = str(val_rec["status"]) if val_rec else "NOT_TESTED"
        oos_exp = val_rec.get("oos_expectancy_r") if val_rec else None
        oos_trades = int(val_rec.get("oos_trades") or 0) if val_rec else 0

        # Live forward probability calibration (strictly chronological, never invented!)
        all_existing = self._load_all_signals()
        cal_model = calibrate_probability_model(all_existing)
        strat_sigs = [x for x in all_existing if x.strategy_id == strategy_id]
        strat_m = compute_bucket_metrics(strat_sigs)
        cal_status = str(cal_model.get("status") or "UNAVAILABLE")
        cal_prob = None
        if oos_trades >= 30 and cal_status == "UNAVAILABLE":
            cal_status = "BACKTEST_OOS_ONLY"

        rej = list(rejection_reasons)
        if direction in (FuturesSignalDirection.LONG, FuturesSignalDirection.SHORT):
            if val_status == "NEGATIVE_EXPECTANCY":
                rej.append(f"Strategy {strategy_id} on {sym} {tf} has negative OOS expectancy ({oos_exp}R).")
            elif oos_exp is not None and oos_exp <= 0:
                rej.append(f"Non-positive expected net value after costs ({oos_exp}R).")
            if val_status != "VALIDATED_OOS":
                rej.append(f"Strategy validation status is {val_status} (shadow-only until OOS validated).")
            if cal_status != "CALIBRATED":
                rej.append(
                    format_calibration_rejection_reason(
                        cal_status,
                        int(cal_model.get("sample_size", 0) or 0),
                        int(cal_model.get("min_floor_required", 30) or 30),
                    )
                )

        rank_score, rank_breakdown = compute_transparent_rank(
            meta=meta,
            snap=snap,
            mtf=mtf,
            deriv=deriv,
            regime=regime,
            strategy_id=strategy_id,
            direction=direction.value,
            rr_tp1=rr1,
            total_cost_bps=total_cost_bps,
            validation_status=val_status,
            expected_net_r=oos_exp,
            patterns_count=len(patterns),
        )
        if cal_status == "CALIBRATED":
            cal_prob = predict_calibrated_prob(cal_model, rank_score)

        init_tr = SignalTransitionRecord(
            from_state=None,
            to_state=FuturesSignalLifecycle.DETECTED.value,
            timestamp_utc=now.isoformat(),
            reason=f"Evaluated by {strategy_id} on closed {tf} bar {candle_ts_utc}.",
        )
        sig = FuturesSignalRecord(
            signal_id=f"cfs-{uuid.uuid4().hex[:10]}",
            dedup_key=dedup_key,
            instrument=sym,
            timeframe=tf,
            direction=direction,
            strategy_id=strategy_id,
            strategy_version=strategy_version,
            generation_timestamp_utc=now.isoformat(),
            expiry_timestamp_utc=(now + timedelta(hours=ttl_hours)).isoformat(),
            candle_timestamp_utc=candle_ts_utc,
            entry_low=entry_low,
            entry_high=entry_high,
            entry_ref=entry_ref,
            trigger_condition=trigger_condition,
            stop_loss=stop_loss,
            tp1=tp1,
            tp2=tp2,
            risk_reward_tp1=rr1,
            risk_reward_tp2=rr2,
            estimated_fee_bps=fee_bps,
            estimated_slippage_bps=slip_bps,
            estimated_funding_bps=est_fund_bps,
            estimated_total_cost_bps=total_cost_bps,
            estimated_total_cost_r=cost_r,
            expected_gross_value_r=(round(oos_exp + (cost_r or 0.0), 4) if oos_exp is not None else None),
            expected_net_value_r=oos_exp,
            market_regime=regime.regime.value,
            mtf_confirmation=mtf.overall_alignment,
            supporting_indicators={
                "rsi14": snap.rsi14, "macd_hist": snap.macd_hist, "ema21": snap.ema21,
                "ema50": snap.ema50, "adx14": snap.adx14, "atr14": snap.atr14,
                "vwap": snap.vwap, "rvol": snap.relative_volume, "bb_width_pct": snap.bb_width_pct,
            },
            supporting_patterns=patterns[:12],
            derivatives_confirmation={
                "bias": deriv.derivatives_bias,
                "score": deriv.derivatives_score,
                "oi_change_4h_pct": deriv.oi_change_4h_pct,
                "price_oi_divergence": deriv.price_oi_divergence,
                "funding_bps": deriv.current_funding_bps,
                "funding_z_score": deriv.funding_z_score,
                "basis_bps": deriv.basis_bps,
                "orderbook_imbalance": deriv.orderbook_imbalance,
                "agg_trade_imbalance": deriv.agg_trade_imbalance,
                "taker_buy_sell_ratio": deriv.taker_buy_sell_ratio,
                "liquidation_pressure": deriv.liquidation_pressure,
            },
            calibration_status=cal_status,
            calibrated_probability=cal_prob,
            historical_strategy_win_rate_pct=strat_m["win_rate_pct"],
            resolved_sample_size=strat_m["resolved_signals"],
            win_rate_ci_95_low=strat_m["wilson_ci_95"]["low_pct"],
            win_rate_ci_95_high=strat_m["wilson_ci_95"]["high_pct"],
            probability_model_version=PROB_MODEL_VERSION,
            calibration_sample_size=int(cal_model.get("sample_size") or 0),
            strategy_validation_status=val_status,
            invalidation_conditions=invalidation_conditions,
            rejection_reasons=rej,
            execution_mode="SHADOW_ONLY",
            source_mode="SHADOW",
            execution_eligible=False,  # Always shadow/M18-gated here
            market_data_reference=f"{PROVIDER_ID}:{CONTRACT_TYPE_TARGET}:{tf}:{candle_ts_utc}",
            rank_score=rank_score,
            rank_breakdown=rank_breakdown,
            lifecycle_state=FuturesSignalLifecycle.DETECTED,
            explanation="; ".join(reasons) if reasons else "No actionable setup.",
            transitions=[init_tr],
        )

        trs = [init_tr]
        t_an = self.transition(sig, FuturesSignalLifecycle.ANALYSING, f"Regime={regime.regime.value}, MTF={mtf.overall_alignment}, deriv={deriv.derivatives_bias}.")
        if t_an:
            trs.append(t_an)

        if direction == FuturesSignalDirection.WAIT:
            t_w = self.transition(sig, FuturesSignalLifecycle.WAITING_FOR_CONFIRMATION, sig.explanation)
            if t_w:
                trs.append(t_w)
        else:
            # Validated -> ACTIVE for shadow outcome tracking if no hard negative-EV/strategy block
            hard_blocks = [r for r in rej if "negative OOS expectancy" in r or "Non-positive" in r or "STALE" in r.upper()]
            if hard_blocks:
                t_r = self.transition(sig, FuturesSignalLifecycle.REJECTED, "; ".join(hard_blocks[:2]))
                if t_r:
                    trs.append(t_r)
            else:
                t_v = self.transition(sig, FuturesSignalLifecycle.VALIDATED, "Passed analytical gates (tracked in SHADOW_ONLY mode).")
                if t_v:
                    trs.append(t_v)
                t_ac = self.transition(sig, FuturesSignalLifecycle.ACTIVE, "Activated for causal forward outcome tracking (no real/DEMO order placed).")
                if t_ac:
                    trs.append(t_ac)

        self.upsert_signal(sig, trs)
        return sig, True

    def _load_all_signals(self, *, source_mode: str | None = None) -> list[FuturesSignalRecord]:
        self.ensure_schema()
        conn = self.sqlite._connect()
        try:
            rows = conn.execute("SELECT payload_json FROM cf_signals ORDER BY generation_timestamp_utc ASC").fetchall()
        finally:
            conn.close()
        sigs = [FuturesSignalRecord.model_validate_json(r["payload_json"]) for r in rows]
        if source_mode and source_mode.upper() != "ALL":
            sm = source_mode.upper()
            sigs = [s for s in sigs if execution_mode_for_signal(s) == sm]
        return sigs

    def list_open_signal_pairs(self, *, max_pairs: int = 25) -> list[tuple[str, str]]:
        """Return distinct (instrument, timeframe) pairs with open ACTIVE/TP1_HIT signals.

        Uses deadline-aware priority + persistent fair round-robin rotation stored in
        SQLite (`cf_settlement_cursor`) so no open signal ever starves across cycles
        or backend restarts.
        """
        self.ensure_schema()
        conn = self.sqlite._connect()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS cf_settlement_cursor (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    rr_offset INTEGER NOT NULL DEFAULT 0,
                    updated_at_utc TEXT NOT NULL
                )
                """
            )
            rows = conn.execute(
                """
                SELECT instrument, timeframe, MIN(expiry_timestamp_utc) AS earliest_exp
                FROM cf_signals
                WHERE lifecycle_state IN ('ACTIVE', 'TP1_HIT')
                GROUP BY instrument, timeframe
                ORDER BY earliest_exp ASC, instrument ASC, timeframe ASC
                """
            ).fetchall()
            all_pairs = [(str(r["instrument"]).upper(), str(r["timeframe"]).upper()) for r in rows]
            cap = max(1, int(max_pairs))
            if len(all_pairs) <= cap:
                return all_pairs

            # Always include the most urgent (earliest-expiring) half, rotate the rest fairly
            urgent_n = max(1, cap // 2)
            urgent = all_pairs[:urgent_n]
            rest = all_pairs[urgent_n:]
            cur_row = conn.execute("SELECT rr_offset FROM cf_settlement_cursor WHERE id = 1").fetchone()
            offset = int(cur_row["rr_offset"]) if cur_row else 0
            need = cap - urgent_n
            rotated: list[tuple[str, str]] = []
            for k in range(need):
                rotated.append(rest[(offset + k) % len(rest)])
            next_offset = (offset + need) % max(len(rest), 1)
            conn.execute(
                """
                INSERT INTO cf_settlement_cursor (id, rr_offset, updated_at_utc)
                VALUES (1, ?, ?)
                ON CONFLICT(id) DO UPDATE SET rr_offset = excluded.rr_offset, updated_at_utc = excluded.updated_at_utc
                """,
                (next_offset, datetime.now(UTC).isoformat()),
            )
            conn.commit()
            return urgent + rotated
        finally:
            conn.close()

    def evaluate_open_signals(
        self,
        closed_candles_by_sym_tf: dict[tuple[str, str], list[FuturesCandle]],
        *,
        on_loss_callback: Any = None,
    ) -> int:
        """Advance ACTIVE / TP1_HIT / WAITING signals strictly using subsequent closed candles."""
        self.ensure_schema()
        now = datetime.now(UTC)
        conn = self.sqlite._connect()
        try:
            rows = conn.execute(
                "SELECT payload_json FROM cf_signals WHERE lifecycle_state IN ('ACTIVE', 'TP1_HIT', 'WAITING_FOR_CONFIRMATION', 'VALIDATED')"
            ).fetchall()
        finally:
            conn.close()

        resolved = 0
        for row in rows:
            sig = FuturesSignalRecord.model_validate_json(row["payload_json"])
            trs: list[SignalTransitionRecord] = []
            gen_dt = datetime.fromisoformat(sig.generation_timestamp_utc.replace("Z", "+00:00")).astimezone(UTC)
            exp_dt = datetime.fromisoformat(sig.expiry_timestamp_utc.replace("Z", "+00:00")).astimezone(UTC)
            tf_sec = TF_SECONDS_MAP.get(sig.timeframe.upper(), 900)

            if sig.lifecycle_state in (FuturesSignalLifecycle.ACTIVE, FuturesSignalLifecycle.TP1_HIT):
                bars = closed_candles_by_sym_tf.get((sig.instrument, sig.timeframe), [])
                # Anti-lookahead: evaluate ONLY closed candles opened strictly AFTER signal candle_timestamp
                sig_c_dt = datetime.fromisoformat(sig.candle_timestamp_utc.replace("Z", "+00:00")).astimezone(UTC)
                entry_bar_open_dt = sig_c_dt + timedelta(seconds=tf_sec)
                post = sorted(
                    [
                        b for b in bars
                        if b.is_closed and datetime.fromisoformat(b.timestamp_utc.replace("Z", "+00:00")).astimezone(UTC) > sig_c_dt
                    ],
                    key=lambda x: x.open_time_ms,
                )
                if sig.entry_ref and sig.stop_loss and post:
                    risk = abs(sig.entry_ref - sig.stop_loss)
                    if not sig.entry_candle_timestamp_utc:
                        sig.entry_candle_timestamp_utc = post[0].timestamp_utc
                    for b in post:
                        b_dt = datetime.fromisoformat(b.timestamp_utc.replace("Z", "+00:00")).astimezone(UTC)
                        b_close_dt = b_dt + timedelta(seconds=tf_sec)
                        if sig.direction == FuturesSignalDirection.LONG:
                            hit_sl = b.low <= sig.stop_loss
                            hit_tp1 = sig.tp1 is not None and b.high >= sig.tp1
                            hit_tp2 = sig.tp2 is not None and b.high >= sig.tp2
                        else:
                            hit_sl = b.high >= sig.stop_loss
                            hit_tp1 = sig.tp1 is not None and b.low <= sig.tp1
                            hit_tp2 = sig.tp2 is not None and b.low <= sig.tp2

                        # Conservative rule: SL wins on ambiguous same-bar touch
                        if hit_sl:
                            t = self.transition(sig, FuturesSignalLifecycle.SL_HIT, f"SL hit on closed bar {b.timestamp_utc}.")
                            if t:
                                trs.append(t)
                            if not sig.hit_tp1:
                                sig.realized_r = -1.0
                                sig.outcome = "LOSS_SL"
                            else:
                                sig.realized_r = round(0.5 * (sig.risk_reward_tp1 or 0.0) - 0.5, 3)
                                net_candidate = round(sig.realized_r - (sig.estimated_total_cost_r or 0.0), 4)
                                if abs(net_candidate) <= 0.05:
                                    sig.outcome = "BREAKEVEN"
                                elif net_candidate > 0.05:
                                    sig.outcome = "WIN_TP1"
                                else:
                                    sig.outcome = "LOSS_SL"
                            sig.realized_net_r = round(sig.realized_r - (sig.estimated_total_cost_r or 0.0), 4)
                            sig.exit_price = sig.stop_loss
                            sig.resolution_source = "BINANCE_FUTURES_CLOSED_CANDLE"
                            sig.resolution_candle_timestamp_utc = b.timestamp_utc
                            sig.closed_at_utc = b_close_dt.isoformat()
                            sig.holding_minutes = round(max(1.0, (b_close_dt - entry_bar_open_dt).total_seconds() / 60.0), 1)
                            resolved += 1
                            if sig.outcome == "LOSS_SL" and on_loss_callback is not None:
                                try:
                                    on_loss_callback(sig)
                                except Exception:
                                    pass
                            break
                        if hit_tp2:
                            if not sig.hit_tp1 and sig.lifecycle_state == FuturesSignalLifecycle.ACTIVE:
                                sig.hit_tp1 = True
                                sig.partial_tp1_exit_price = sig.tp1
                                t1 = self.transition(sig, FuturesSignalLifecycle.TP1_HIT, f"TP1 reached on closed bar {b.timestamp_utc}.")
                                if t1:
                                    trs.append(t1)
                            sig.hit_tp2 = True
                            t2 = self.transition(sig, FuturesSignalLifecycle.TP2_HIT, f"TP2 hit on closed bar {b.timestamp_utc}.")
                            if t2:
                                trs.append(t2)
                            sig.outcome = "WIN_TP2"
                            sig.realized_r = round(0.5 * (sig.risk_reward_tp1 or 1.5) + 0.5 * (sig.risk_reward_tp2 or 2.5), 3) if risk > 0 else 0.0
                            sig.realized_net_r = round(sig.realized_r - (sig.estimated_total_cost_r or 0.0), 4)
                            sig.exit_price = sig.tp2
                            sig.resolution_source = "BINANCE_FUTURES_CLOSED_CANDLE"
                            sig.resolution_candle_timestamp_utc = b.timestamp_utc
                            sig.closed_at_utc = b_close_dt.isoformat()
                            sig.holding_minutes = round(max(1.0, (b_close_dt - entry_bar_open_dt).total_seconds() / 60.0), 1)
                            resolved += 1
                            break
                        if hit_tp1 and not sig.hit_tp1:
                            sig.hit_tp1 = True
                            sig.partial_tp1_exit_price = sig.tp1
                            t1 = self.transition(sig, FuturesSignalLifecycle.TP1_HIT, f"TP1 hit on closed bar {b.timestamp_utc}.")
                            if t1:
                                trs.append(t1)

            if sig.lifecycle_state not in TERMINAL_STATES and now >= exp_dt:
                t_e = self.transition(sig, FuturesSignalLifecycle.EXPIRED, "Signal TTL expired before terminal target/stop.")
                if t_e:
                    trs.append(t_e)
                if sig.hit_tp1:
                    sig.realized_r = round(0.5 * (sig.risk_reward_tp1 or 1.0), 3)
                    sig.realized_net_r = round(sig.realized_r - (sig.estimated_total_cost_r or 0.0), 4)
                    sig.outcome = "WIN_TP1" if sig.realized_net_r > 0.05 else "BREAKEVEN"
                    sig.resolution_source = "PARTIAL_TP1_THEN_TTL_EXPIRY"
                else:
                    sig.outcome = "EXPIRED"
                    sig.resolution_source = "SIGNAL_TTL_EXPIRY"
                sig.closed_at_utc = now.isoformat()
                sig.holding_minutes = round(max(0.0, (now - gen_dt).total_seconds() / 60.0), 1)
                resolved += 1

            if trs:
                self.upsert_signal(sig, trs)
        return resolved

    def performance_summary(self, *, source_mode: str | None = None) -> dict[str, Any]:
        """Compute full Phase 3-6 statistical signal performance summary without synthetic sentinels."""
        sigs = self._load_all_signals(source_mode=source_mode)
        core = compute_bucket_metrics(sigs)
        cal = calibrate_probability_model(sigs)
        ten_view = build_ten_signal_view(sigs)
        validations = self.list_validations()
        strat_meta = {sid: s.metadata() for sid, s in STRATEGY_REGISTRY.items()}
        leaderboard = build_strategy_leaderboard(list(STRATEGY_REGISTRY.keys()), strat_meta, sigs, validations, cal)

        def _val_period(s: FuturesSignalRecord) -> str:
            return s.generation_timestamp_utc[:10] if s.generation_timestamp_utc else "UNKNOWN"

        return {
            **core,
            "source_mode_filter": source_mode.upper() if source_mode else "ALL",
            "calibration": cal,
            "ten_signal_view": ten_view,
            "strategy_leaderboard": leaderboard,
            "by_symbol": group_signals_by(sigs, lambda s: s.instrument),
            "by_timeframe": group_signals_by(sigs, lambda s: s.timeframe),
            "by_strategy": group_signals_by(sigs, lambda s: s.strategy_id),
            "by_direction": group_signals_by(sigs, lambda s: s.direction.value),
            "by_regime": group_signals_by(sigs, lambda s: s.market_regime),
            "by_rank_band": group_signals_by(sigs, rank_band_for_signal),
            "by_execution_mode": group_signals_by(sigs, execution_mode_for_signal),
            "by_validation_period": group_signals_by(sigs, _val_period),
            "sample_note": (
                "Resolved = wins + losses + breakeven. Win rate = wins / (wins + losses) * 100. "
                "Unresolved/ACTIVE/WAIT/EXPIRED/INVALIDATED signals are excluded from win rate, PF, and expectancy."
            ),
        }
