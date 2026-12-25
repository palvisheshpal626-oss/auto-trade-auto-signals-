"""Persistent SQLite storage for M02 multi-provider scan cycles and per-symbol analyses."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from loguru import logger

from app.persistence.sqlite_store import SQLiteStore

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS m02_scanner_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    universe_cursor INTEGER NOT NULL,
    batch_number INTEGER NOT NULL,
    updated_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS m02_scan_cycles (
    scan_id TEXT PRIMARY KEY,
    provider_id TEXT NOT NULL,
    market_category TEXT NOT NULL,
    started_at_utc TEXT NOT NULL,
    completed_at_utc TEXT NOT NULL,
    duration_ms REAL NOT NULL DEFAULT 0,
    discovered_count INTEGER NOT NULL DEFAULT 0,
    selected_count INTEGER NOT NULL DEFAULT 0,
    scanned_count INTEGER NOT NULL DEFAULT 0,
    tick_ok_count INTEGER NOT NULL DEFAULT 0,
    tick_failed_count INTEGER NOT NULL DEFAULT 0,
    historical_ok_count INTEGER NOT NULL DEFAULT 0,
    ta_analyzed_count INTEGER NOT NULL DEFAULT 0,
    mtf_analyzed_count INTEGER NOT NULL DEFAULT 0,
    patterns_detected_count INTEGER NOT NULL DEFAULT 0,
    signals_generated_count INTEGER NOT NULL DEFAULT 0,
    signals_rejected_count INTEGER NOT NULL DEFAULT 0,
    ranked_opportunities_count INTEGER NOT NULL DEFAULT 0,
    stale_count INTEGER NOT NULL DEFAULT 0,
    market_closed_count INTEGER NOT NULL DEFAULT 0,
    timeframes_json TEXT NOT NULL DEFAULT '[]',
    failure_reasons_json TEXT NOT NULL DEFAULT '{}',
    error TEXT
);
CREATE INDEX IF NOT EXISTS idx_m02_cycles_prov_ts ON m02_scan_cycles(provider_id, completed_at_utc DESC);
CREATE INDEX IF NOT EXISTS idx_m02_cycles_ts ON m02_scan_cycles(completed_at_utc DESC);

CREATE TABLE IF NOT EXISTS m02_symbol_analyses (
    provider_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    market TEXT NOT NULL,
    category TEXT NOT NULL,
    data_state TEXT NOT NULL,
    scanner_status TEXT NOT NULL,
    bid REAL,
    ask REAL,
    mid_price REAL,
    spread REAL,
    volume_type TEXT NOT NULL DEFAULT 'UNAVAILABLE',
    last_tick_utc TEXT,
    freshness_seconds REAL,
    candle_count INTEGER NOT NULL DEFAULT 0,
    latest_candle_utc TEXT,
    timeframes_json TEXT NOT NULL DEFAULT '[]',
    indicator_status TEXT NOT NULL DEFAULT 'NOT_RUN',
    indicators_json TEXT NOT NULL DEFAULT '{}',
    mtf_agreement TEXT NOT NULL DEFAULT 'UNKNOWN',
    mtf_conflicting INTEGER NOT NULL DEFAULT 0,
    market_regime TEXT NOT NULL DEFAULT 'UNKNOWN',
    patterns_count INTEGER NOT NULL DEFAULT 0,
    patterns_json TEXT NOT NULL DEFAULT '[]',
    signal_id TEXT,
    signal_direction TEXT NOT NULL DEFAULT 'WAIT',
    signal_lifecycle TEXT,
    rejection_reasons_json TEXT NOT NULL DEFAULT '[]',
    ranking_score REAL NOT NULL DEFAULT 0,
    execution_eligible INTEGER NOT NULL DEFAULT 0,
    analysis_error TEXT,
    analyzed_at_utc TEXT NOT NULL,
    snapshot_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (provider_id, symbol)
);
CREATE INDEX IF NOT EXISTS idx_m02_sym_cat ON m02_symbol_analyses(category, ranking_score DESC);
CREATE INDEX IF NOT EXISTS idx_m02_sym_mkt ON m02_symbol_analyses(market, ranking_score DESC);
CREATE INDEX IF NOT EXISTS idx_m02_sym_ts ON m02_symbol_analyses(analyzed_at_utc DESC);
"""


def _safe_loads(raw: Any, default: Any) -> Any:
    if raw is None:
        return default
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(str(raw))
    except Exception:
        return default


class M02PersistenceStore:
    """Thread-safe SQLite repository for M02 scan cycles and per-symbol analyses."""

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
            logger.warning("M02 persistence schema init failed: {}", exc)

    def record_cycle(self, cycle: dict[str, Any]) -> None:
        self.ensure_schema()
        now = datetime.now(UTC).isoformat()
        try:
            with self.sqlite.transaction() as conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO m02_scan_cycles (
                        scan_id, provider_id, market_category, started_at_utc, completed_at_utc,
                        duration_ms, discovered_count, selected_count, scanned_count,
                        tick_ok_count, tick_failed_count, historical_ok_count,
                        ta_analyzed_count, mtf_analyzed_count, patterns_detected_count,
                        signals_generated_count, signals_rejected_count, ranked_opportunities_count,
                        stale_count, market_closed_count, timeframes_json, failure_reasons_json, error
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        str(cycle["scan_id"]),
                        str(cycle["provider_id"]),
                        str(cycle.get("market_category") or "MULTI"),
                        str(cycle.get("started_at_utc") or now),
                        str(cycle.get("completed_at_utc") or now),
                        float(cycle.get("duration_ms") or 0.0),
                        int(cycle.get("discovered_count") or 0),
                        int(cycle.get("selected_count") or 0),
                        int(cycle.get("scanned_count") or 0),
                        int(cycle.get("tick_ok_count") or 0),
                        int(cycle.get("tick_failed_count") or 0),
                        int(cycle.get("historical_ok_count") or 0),
                        int(cycle.get("ta_analyzed_count") or 0),
                        int(cycle.get("mtf_analyzed_count") or 0),
                        int(cycle.get("patterns_detected_count") or 0),
                        int(cycle.get("signals_generated_count") or 0),
                        int(cycle.get("signals_rejected_count") or 0),
                        int(cycle.get("ranked_opportunities_count") or 0),
                        int(cycle.get("stale_count") or 0),
                        int(cycle.get("market_closed_count") or 0),
                        json.dumps(list(cycle.get("timeframes") or []), default=str),
                        json.dumps(dict(cycle.get("failure_reasons") or {}), default=str),
                        cycle.get("error"),
                    ),
                )
        except Exception as exc:
            logger.warning("Failed to persist m02_scan_cycles row {}: {}", cycle.get("scan_id"), exc)

    def upsert_symbol_analysis(self, record: dict[str, Any]) -> None:
        self.upsert_symbol_analyses([record])

    def upsert_symbol_analyses(self, records: list[dict[str, Any]]) -> None:
        if not records:
            return
        self.ensure_schema()
        now = datetime.now(UTC).isoformat()
        rows = [
            (
                str(r["provider_id"]),
                str(r["symbol"]),
                str(r.get("market") or ""),
                str(r.get("category") or "OTHER"),
                str(r.get("data_state") or "DATA_UNAVAILABLE"),
                str(r.get("scanner_status") or "DATA_UNAVAILABLE"),
                r.get("bid"),
                r.get("ask"),
                r.get("mid_price"),
                r.get("spread"),
                str(r.get("volume_type") or "UNAVAILABLE"),
                r.get("last_tick_utc"),
                r.get("freshness_seconds"),
                int(r.get("candle_count") or 0),
                r.get("latest_candle_utc"),
                json.dumps(list(r.get("timeframes_analyzed") or []), default=str),
                str(r.get("indicator_status") or "NOT_RUN"),
                json.dumps(dict(r.get("indicators_summary") or {}), default=str),
                str(r.get("mtf_agreement") or "UNKNOWN"),
                1 if r.get("mtf_conflicting") else 0,
                str(r.get("market_regime") or "UNKNOWN"),
                int(r.get("patterns_count") or 0),
                json.dumps(list(r.get("patterns") or []), default=str),
                r.get("signal_id"),
                str(r.get("signal_direction") or "WAIT"),
                r.get("signal_lifecycle"),
                json.dumps(list(r.get("rejection_reasons") or []), default=str),
                float(r.get("ranking_score") or 0.0),
                1 if r.get("execution_eligible") else 0,
                r.get("analysis_error"),
                str(r.get("analyzed_at_utc") or now),
                json.dumps(r.get("snapshot") or {}, default=str),
            )
            for r in records
        ]
        try:
            with self.sqlite.transaction() as conn:
                conn.executemany(
                    """
                    INSERT INTO m02_symbol_analyses (
                        provider_id, symbol, market, category, data_state, scanner_status,
                        bid, ask, mid_price, spread, volume_type, last_tick_utc, freshness_seconds,
                        candle_count, latest_candle_utc, timeframes_json, indicator_status,
                        indicators_json, mtf_agreement, mtf_conflicting, market_regime,
                        patterns_count, patterns_json, signal_id, signal_direction,
                        signal_lifecycle, rejection_reasons_json, ranking_score,
                        execution_eligible, analysis_error, analyzed_at_utc, snapshot_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(provider_id, symbol) DO UPDATE SET
                        market=excluded.market,
                        category=excluded.category,
                        data_state=excluded.data_state,
                        scanner_status=excluded.scanner_status,
                        bid=COALESCE(excluded.bid, m02_symbol_analyses.bid),
                        ask=COALESCE(excluded.ask, m02_symbol_analyses.ask),
                        mid_price=COALESCE(excluded.mid_price, m02_symbol_analyses.mid_price),
                        spread=COALESCE(excluded.spread, m02_symbol_analyses.spread),
                        volume_type=excluded.volume_type,
                        last_tick_utc=COALESCE(excluded.last_tick_utc, m02_symbol_analyses.last_tick_utc),
                        freshness_seconds=excluded.freshness_seconds,
                        candle_count=CASE WHEN excluded.candle_count > 0 THEN excluded.candle_count ELSE m02_symbol_analyses.candle_count END,
                        latest_candle_utc=COALESCE(excluded.latest_candle_utc, m02_symbol_analyses.latest_candle_utc),
                        timeframes_json=excluded.timeframes_json,
                        indicator_status=excluded.indicator_status,
                        indicators_json=excluded.indicators_json,
                        mtf_agreement=excluded.mtf_agreement,
                        mtf_conflicting=excluded.mtf_conflicting,
                        market_regime=excluded.market_regime,
                        patterns_count=excluded.patterns_count,
                        patterns_json=excluded.patterns_json,
                        signal_id=excluded.signal_id,
                        signal_direction=excluded.signal_direction,
                        signal_lifecycle=excluded.signal_lifecycle,
                        rejection_reasons_json=excluded.rejection_reasons_json,
                        ranking_score=excluded.ranking_score,
                        execution_eligible=excluded.execution_eligible,
                        analysis_error=excluded.analysis_error,
                        analyzed_at_utc=excluded.analyzed_at_utc,
                        snapshot_json=excluded.snapshot_json;
                    """,
                    rows,
                )
        except Exception as exc:
            logger.warning("Failed to upsert m02_symbol_analyses ({} rows): {}", len(rows), exc)

    def _row_to_cycle(self, row: Any) -> dict[str, Any]:
        d = dict(row)
        d["timeframes"] = _safe_loads(d.pop("timeframes_json", "[]"), [])
        d["failure_reasons"] = _safe_loads(d.pop("failure_reasons_json", "{}"), {})
        return d

    def _row_to_analysis(self, row: Any) -> dict[str, Any]:
        d = dict(row)
        d["timeframes_analyzed"] = _safe_loads(d.pop("timeframes_json", "[]"), [])
        d["indicators_summary"] = _safe_loads(d.pop("indicators_json", "{}"), {})
        d["patterns"] = _safe_loads(d.pop("patterns_json", "[]"), [])
        d["rejection_reasons"] = _safe_loads(d.pop("rejection_reasons_json", "[]"), [])
        d["snapshot"] = _safe_loads(d.pop("snapshot_json", "{}"), {})
        d["mtf_conflicting"] = bool(d.get("mtf_conflicting"))
        d["execution_eligible"] = bool(d.get("execution_eligible"))
        return d

    def get_recent_cycles(self, provider_id: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        self.ensure_schema()
        conn = self.sqlite._connect()
        try:
            lim = max(1, min(limit, 200))
            if provider_id:
                rows = conn.execute(
                    "SELECT * FROM m02_scan_cycles WHERE provider_id = ? ORDER BY completed_at_utc DESC LIMIT ?;",
                    (provider_id, lim),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM m02_scan_cycles ORDER BY completed_at_utc DESC LIMIT ?;",
                    (lim,),
                ).fetchall()
            return [self._row_to_cycle(r) for r in rows]
        finally:
            conn.close()

    def get_latest_cycle_per_provider(self) -> list[dict[str, Any]]:
        self.ensure_schema()
        conn = self.sqlite._connect()
        try:
            rows = conn.execute(
                """
                SELECT c.* FROM m02_scan_cycles c
                INNER JOIN (
                    SELECT provider_id, MAX(completed_at_utc) AS max_ts
                    FROM m02_scan_cycles
                    GROUP BY provider_id
                ) latest
                ON c.provider_id = latest.provider_id AND c.completed_at_utc = latest.max_ts
                ORDER BY c.provider_id;
                """
            ).fetchall()
            return [self._row_to_cycle(r) for r in rows]
        finally:
            conn.close()

    def get_symbol_analysis(self, symbol: str, provider_id: str | None = None) -> dict[str, Any] | None:
        self.ensure_schema()
        conn = self.sqlite._connect()
        try:
            if provider_id:
                row = conn.execute(
                    "SELECT * FROM m02_symbol_analyses WHERE provider_id = ? AND UPPER(symbol) = UPPER(?) LIMIT 1;",
                    (provider_id, symbol),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM m02_symbol_analyses WHERE UPPER(symbol) = UPPER(?) ORDER BY analyzed_at_utc DESC LIMIT 1;",
                    (symbol,),
                ).fetchone()
            return self._row_to_analysis(row) if row is not None else None
        finally:
            conn.close()

    def list_symbol_analyses(
        self,
        *,
        provider_id: str | None = None,
        market: str | None = None,
        category: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        self.ensure_schema()
        clauses: list[str] = []
        params: list[Any] = []
        if provider_id:
            clauses.append("provider_id = ?")
            params.append(provider_id)
        if market:
            clauses.append("UPPER(market) = UPPER(?)")
            params.append(market)
        if category:
            cu = category.upper()
            if cu == "CRYPTO":
                clauses.append("(UPPER(category) = 'CRYPTO' OR UPPER(market) LIKE 'CRYPTO%')")
            elif cu in ("CRYPTO_SPOT", "CRYPTO_FUTURES"):
                clauses.append("UPPER(market) = ?")
                params.append(cu)
            else:
                clauses.append("UPPER(category) = ?")
                params.append(cu)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, min(limit, 500)))
        conn = self.sqlite._connect()
        try:
            rows = conn.execute(
                f"SELECT * FROM m02_symbol_analyses {where} ORDER BY ranking_score DESC, analyzed_at_utc DESC LIMIT ?;",
                tuple(params),
            ).fetchall()
            return [self._row_to_analysis(r) for r in rows]
        finally:
            conn.close()

    def get_provider_rollups_from_db(self) -> list[dict[str, Any]]:
        """Authoritative persisted rollup across m02_scan_cycles + m02_symbol_analyses + mm_* tables."""
        self.ensure_schema()
        conn = self.sqlite._connect()
        try:
            latest = {r["provider_id"]: self._row_to_cycle(r) for r in conn.execute(
                """
                SELECT c.* FROM m02_scan_cycles c
                INNER JOIN (
                    SELECT provider_id, MAX(completed_at_utc) AS max_ts
                    FROM m02_scan_cycles
                    GROUP BY provider_id
                ) x ON c.provider_id = x.provider_id AND c.completed_at_utc = x.max_ts;
                """
            ).fetchall()}

            # Real persisted counts per provider from m02_symbol_analyses
            sym_counts: dict[str, dict[str, int]] = {}
            for r in conn.execute(
                """
                SELECT provider_id,
                       COUNT(*) AS persisted_symbols,
                       SUM(CASE WHEN indicator_status = 'COMPLETED' THEN 1 ELSE 0 END) AS ta_ok,
                       SUM(CASE WHEN mtf_agreement != 'UNKNOWN' AND mtf_agreement != 'INSUFFICIENT_DATA' THEN 1 ELSE 0 END) AS mtf_ok,
                       SUM(CASE WHEN data_state = 'STALE' THEN 1 ELSE 0 END) AS stale_n,
                       SUM(CASE WHEN data_state = 'MARKET_CLOSED' THEN 1 ELSE 0 END) AS closed_n
                FROM m02_symbol_analyses
                GROUP BY provider_id;
                """
            ).fetchall():
                sym_counts[str(r["provider_id"])] = {
                    "persisted_symbols": int(r["persisted_symbols"] or 0),
                    "ta_ok": int(r["ta_ok"] or 0),
                    "mtf_ok": int(r["mtf_ok"] or 0),
                    "stale_n": int(r["stale_n"] or 0),
                    "closed_n": int(r["closed_n"] or 0),
                }

            pat_counts: dict[str, int] = {}
            try:
                for r in conn.execute(
                    "SELECT provider, COUNT(*) AS n FROM mm_detected_patterns GROUP BY provider;"
                ).fetchall():
                    pat_counts[str(r["provider"])] = int(r["n"] or 0)
            except Exception:
                pass

            sig_counts: dict[str, dict[str, int]] = {}
            try:
                for r in conn.execute(
                    """
                    SELECT provider,
                           COUNT(*) AS total,
                           SUM(CASE WHEN direction IN ('BUY', 'SELL') THEN 1 ELSE 0 END) AS directional,
                           SUM(CASE WHEN lifecycle_state = 'REJECTED' OR final_decision = 'REJECTED' THEN 1 ELSE 0 END) AS rejected
                    FROM mm_unified_signals
                    GROUP BY provider;
                    """
                ).fetchall():
                    sig_counts[str(r["provider"])] = {
                        "total": int(r["total"] or 0),
                        "directional": int(r["directional"] or 0),
                        "rejected": int(r["rejected"] or 0),
                    }
            except Exception:
                pass

            opp_counts: dict[str, int] = {}
            try:
                for r in conn.execute(
                    "SELECT provider_id, COUNT(*) AS n FROM mm_opportunities GROUP BY provider_id;"
                ).fetchall():
                    opp_counts[str(r["provider_id"])] = int(r["n"] or 0)
            except Exception:
                pass

            providers = [
                ("binance_spot_public", "CRYPTO_SPOT"),
                ("binance_futures_public", "CRYPTO_FUTURES"),
                ("biquote_market_data", "FOREX"),
                ("mt5_broker_terminal", "MT5_BROKER"),
            ]
            # Include any extra provider seen in DB
            seen = {p for p, _ in providers}
            for p in list(latest.keys()) + list(sym_counts.keys()):
                if p not in seen:
                    providers.append((p, latest.get(p, {}).get("market_category", "OTHER")))
                    seen.add(p)

            out: list[dict[str, Any]] = []
            for prov, default_cat in providers:
                cyc = latest.get(prov) or {}
                sc = sym_counts.get(prov) or {}
                sg = sig_counts.get(prov) or {}
                out.append(
                    {
                        "provider": prov,
                        "group": cyc.get("market_category") or default_cat,
                        "scan_id": cyc.get("scan_id"),
                        "total_available": int(cyc.get("discovered_count") or 0),
                        "total_selected": int(cyc.get("selected_count") or 0),
                        "total_scanned": int(cyc.get("scanned_count") or 0),
                        "succeeded": int(cyc.get("tick_ok_count") or 0),
                        "failed": int(cyc.get("tick_failed_count") or 0),
                        "skipped": max(0, int(cyc.get("discovered_count") or 0) - int(cyc.get("scanned_count") or 0)),
                        "stale": int(cyc.get("stale_count") or 0),
                        "market_closed": int(cyc.get("market_closed_count") or 0),
                        "historical_ok": int(cyc.get("historical_ok_count") or 0),
                        "ta_analyzed": int(cyc.get("ta_analyzed_count") or 0),
                        "mtf_analyzed": int(cyc.get("mtf_analyzed_count") or 0),
                        "patterns_detected_cycle": int(cyc.get("patterns_detected_count") or 0),
                        "patterns_persisted": int(pat_counts.get(prov, 0)),
                        "signals_generated": int(cyc.get("signals_generated_count") or 0),
                        "signals_rejected": int(cyc.get("signals_rejected_count") or 0),
                        "signals_persisted_total": int(sg.get("total", 0)),
                        "signals_persisted_directional": int(sg.get("directional", 0)),
                        "signals_persisted_rejected": int(sg.get("rejected", 0)),
                        "opportunity_count": int(opp_counts.get(prov, 0)),
                        "persisted_symbols": int(sc.get("persisted_symbols", 0)),
                        "persisted_ta_ok": int(sc.get("ta_ok", 0)),
                        "persisted_mtf_ok": int(sc.get("mtf_ok", 0)),
                        "timeframes": cyc.get("timeframes") or [],
                        "failure_reasons": cyc.get("failure_reasons") or {},
                        "duration_ms": float(cyc.get("duration_ms") or 0.0),
                        "last_scan_start_utc": cyc.get("started_at_utc"),
                        "last_scan_end_utc": cyc.get("completed_at_utc"),
                        "last_error": cyc.get("error"),
                        "source": "SQLITE_AUTHORITATIVE",
                    }
                )
            return out
        finally:
            conn.close()
