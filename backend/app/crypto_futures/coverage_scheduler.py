"""Persistent Priority + Round-Robin Coverage Scheduler for Crypto Futures (Phase 18.2 §3).

Reuses the existing CryptoFuturesEngine universe and SQLite store so that:
- High-liquidity contracts receive priority monitoring slots every cycle.
- Every eligible USD-M USDT perpetual contract is visited sequentially via a persistent
  round-robin cursor (no lower-priority contract is permanently starved).
- Restart recovery preserves cursor position, per-symbol timestamps, and failure backoff.
- Rate-limit headroom and a circuit breaker prevent exchange API exhaustion.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from loguru import logger

from app.persistence.sqlite_store import SQLiteStore

DEFAULT_COVERAGE_WINDOW_SEC = 6 * 3600.0  # 6-hour rolling coverage window
DEFAULT_RATE_LIMIT_SOFT_CAP = 1800  # Leave 600 weight/min headroom below 2400 hard limit
DEFAULT_CIRCUIT_BREAKER_FAILS = 5
DEFAULT_CIRCUIT_COOLDOWN_SEC = 180.0

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS cf_coverage_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    rr_cursor INTEGER NOT NULL DEFAULT 0,
    cycle_count INTEGER NOT NULL DEFAULT 0,
    window_started_utc TEXT NOT NULL,
    last_batch_json TEXT NOT NULL DEFAULT '[]',
    last_scan_utc TEXT,
    next_scheduled_utc TEXT,
    circuit_open_until_utc TEXT,
    consecutive_errors INTEGER NOT NULL DEFAULT 0,
    updated_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cf_coverage_symbols (
    symbol TEXT PRIMARY KEY,
    liquidity_tier TEXT NOT NULL DEFAULT 'TIER_3',
    last_attempt_utc TEXT,
    last_success_utc TEXT,
    last_status TEXT NOT NULL DEFAULT 'PENDING',
    last_duration_ms REAL,
    last_error TEXT,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    fail_count INTEGER NOT NULL DEFAULT 0,
    backoff_until_utc TEXT
);

CREATE TABLE IF NOT EXISTS cf_universe_screen (
    symbol TEXT PRIMARY KEY,
    screen_id TEXT NOT NULL,
    last_price REAL NOT NULL DEFAULT 0,
    mark_price REAL,
    index_price REAL,
    price_change_24h_pct REAL NOT NULL DEFAULT 0,
    volume_24h REAL NOT NULL DEFAULT 0,
    quote_volume_24h REAL NOT NULL DEFAULT 0,
    bid_price REAL,
    ask_price REAL,
    spread_bps REAL,
    funding_rate REAL,
    range_24h_pct REAL,
    liquidity_tier TEXT NOT NULL DEFAULT 'TIER_3',
    screened_at_utc TEXT NOT NULL
);
"""


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except Exception:
        return None


class CryptoCoverageScheduler:
    """Fair, rate-limit-aware scheduler guaranteeing progressive full-universe coverage."""

    def __init__(
        self,
        sqlite: SQLiteStore,
        *,
        coverage_window_sec: float = DEFAULT_COVERAGE_WINDOW_SEC,
        rate_limit_soft_cap: int = DEFAULT_RATE_LIMIT_SOFT_CAP,
        circuit_breaker_fails: int = DEFAULT_CIRCUIT_BREAKER_FAILS,
        circuit_cooldown_sec: float = DEFAULT_CIRCUIT_COOLDOWN_SEC,
    ) -> None:
        self.sqlite = sqlite
        self.coverage_window_sec = float(coverage_window_sec)
        self.rate_limit_soft_cap = int(rate_limit_soft_cap)
        self.circuit_breaker_fails = int(circuit_breaker_fails)
        self.circuit_cooldown_sec = float(circuit_cooldown_sec)
        self._ready = False
        self.rr_cursor: int = 0
        self.cycle_count: int = 0
        self.window_started_utc: str = datetime.now(UTC).isoformat()
        self.last_batch: list[str] = []
        self.last_scan_utc: str | None = None
        self.next_scheduled_utc: str | None = None
        self.circuit_open_until_utc: str | None = None
        self.consecutive_errors: int = 0

    def ensure_schema(self) -> None:
        if self._ready:
            return
        try:
            conn = self.sqlite._connect()
            try:
                conn.executescript(_SCHEMA_SQL)
                row = conn.execute("SELECT * FROM cf_coverage_state WHERE id = 1").fetchone()
                if row:
                    self.rr_cursor = int(row["rr_cursor"] or 0)
                    self.cycle_count = int(row["cycle_count"] or 0)
                    self.window_started_utc = str(row["window_started_utc"] or self.window_started_utc)
                    try:
                        self.last_batch = json.loads(row["last_batch_json"] or "[]")
                    except Exception:
                        self.last_batch = []
                    self.last_scan_utc = row["last_scan_utc"]
                    self.next_scheduled_utc = row["next_scheduled_utc"]
                    self.circuit_open_until_utc = row["circuit_open_until_utc"]
                    self.consecutive_errors = int(row["consecutive_errors"] or 0)
            finally:
                conn.close()
            self._ready = True
        except Exception as exc:
            logger.warning("cf_coverage_state schema init warning: {}", exc)

    def _persist_state(self) -> None:
        self.ensure_schema()
        now_iso = datetime.now(UTC).isoformat()
        with self.sqlite.transaction() as conn:
            conn.execute(
                """
                INSERT INTO cf_coverage_state (
                    id, rr_cursor, cycle_count, window_started_utc, last_batch_json,
                    last_scan_utc, next_scheduled_utc, circuit_open_until_utc,
                    consecutive_errors, updated_at_utc
                ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    rr_cursor=excluded.rr_cursor,
                    cycle_count=excluded.cycle_count,
                    window_started_utc=excluded.window_started_utc,
                    last_batch_json=excluded.last_batch_json,
                    last_scan_utc=excluded.last_scan_utc,
                    next_scheduled_utc=excluded.next_scheduled_utc,
                    circuit_open_until_utc=excluded.circuit_open_until_utc,
                    consecutive_errors=excluded.consecutive_errors,
                    updated_at_utc=excluded.updated_at_utc
                """,
                (
                    self.rr_cursor,
                    self.cycle_count,
                    self.window_started_utc,
                    json.dumps(self.last_batch),
                    self.last_scan_utc,
                    self.next_scheduled_utc,
                    self.circuit_open_until_utc,
                    self.consecutive_errors,
                    now_iso,
                ),
            )

    def is_circuit_open(self, now_utc: datetime | None = None) -> bool:
        self.ensure_schema()
        now = now_utc or datetime.now(UTC)
        dt = _parse_iso(self.circuit_open_until_utc)
        return dt is not None and now < dt

    def record_rate_limit_hit(
        self,
        *,
        status_code: int = 429,
        retry_after_sec: float | None = None,
        now_utc: datetime | None = None,
    ) -> dict[str, Any]:
        """Handle HTTP 429 (rate limit) / HTTP 418 (IP ban) safely via circuit breaker."""
        self.ensure_schema()
        now = now_utc or datetime.now(UTC)
        base_cd = 600.0 if status_code == 418 else self.circuit_cooldown_sec
        cooldown = max(base_cd, float(retry_after_sec or 0.0))
        self.consecutive_errors += 1
        self.circuit_open_until_utc = (now + timedelta(seconds=cooldown)).isoformat()
        self._persist_state()
        logger.warning("CryptoCoverageScheduler rate-limit hit HTTP {} — circuit open {}s", status_code, cooldown)
        return {
            "status_code": status_code,
            "cooldown_sec": cooldown,
            "circuit_open_until_utc": self.circuit_open_until_utc,
        }

    def save_universe_screen(self, rows: list[dict[str, Any]]) -> dict[str, Any]:
        """Persist Stage A lightweight full-universe screening snapshot (bulk REST)."""
        self.ensure_schema()
        now_iso = datetime.now(UTC).isoformat()
        if not rows:
            return {"saved": 0, "screened_at_utc": now_iso}
        with self.sqlite.transaction() as conn:
            conn.executemany(
                """
                INSERT INTO cf_universe_screen (
                    symbol, screen_id, last_price, mark_price, index_price,
                    price_change_24h_pct, volume_24h, quote_volume_24h,
                    bid_price, ask_price, spread_bps, funding_rate,
                    range_24h_pct, liquidity_tier, screened_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(symbol) DO UPDATE SET
                    screen_id=excluded.screen_id,
                    last_price=excluded.last_price,
                    mark_price=excluded.mark_price,
                    index_price=excluded.index_price,
                    price_change_24h_pct=excluded.price_change_24h_pct,
                    volume_24h=excluded.volume_24h,
                    quote_volume_24h=excluded.quote_volume_24h,
                    bid_price=excluded.bid_price,
                    ask_price=excluded.ask_price,
                    spread_bps=excluded.spread_bps,
                    funding_rate=excluded.funding_rate,
                    range_24h_pct=excluded.range_24h_pct,
                    liquidity_tier=excluded.liquidity_tier,
                    screened_at_utc=excluded.screened_at_utc
                """,
                [
                    (
                        str(r["symbol"]).upper(),
                        str(r.get("screen_id") or ""),
                        float(r.get("last_price") or 0.0),
                        float(r["mark_price"]) if r.get("mark_price") is not None else None,
                        float(r["index_price"]) if r.get("index_price") is not None else None,
                        float(r.get("price_change_24h_pct") or 0.0),
                        float(r.get("volume_24h") or 0.0),
                        float(r.get("quote_volume_24h") or 0.0),
                        float(r["bid_price"]) if r.get("bid_price") is not None else None,
                        float(r["ask_price"]) if r.get("ask_price") is not None else None,
                        float(r["spread_bps"]) if r.get("spread_bps") is not None else None,
                        float(r["funding_rate"]) if r.get("funding_rate") is not None else None,
                        float(r["range_24h_pct"]) if r.get("range_24h_pct") is not None else None,
                        str(r.get("liquidity_tier") or "TIER_3"),
                        str(r.get("screened_at_utc") or now_iso),
                    )
                    for r in rows
                ],
            )
        return {"saved": len(rows), "screened_at_utc": now_iso}

    def get_universe_screen(self, limit: int = 600) -> list[dict[str, Any]]:
        self.ensure_schema()
        conn = self.sqlite._connect()
        try:
            rows = conn.execute(
                "SELECT * FROM cf_universe_screen ORDER BY quote_volume_24h DESC LIMIT ?",
                (max(1, int(limit)),),
            ).fetchall()
            return [dict(r) for r in rows]
        except Exception:
            return []
        finally:
            conn.close()

    def select_next_batch(
        self,
        eligible_universe: list[Any],
        *,
        batch_size: int = 12,
        priority_slots: int = 3,
        used_weight_1m: int = 0,
        now_utc: datetime | None = None,
    ) -> dict[str, Any]:
        """Select a fair batch combining priority liquidity slots + round-robin sweep."""
        self.ensure_schema()
        now = now_utc or datetime.now(UTC)

        if self.is_circuit_open(now):
            return {
                "symbols": [],
                "reason": f"CIRCUIT_BREAKER_OPEN until {self.circuit_open_until_utc}",
                "rate_limit_throttled": False,
                "circuit_open": True,
                "priority_symbols": [],
                "round_robin_symbols": [],
            }

        if used_weight_1m >= self.rate_limit_soft_cap:
            return {
                "symbols": [],
                "reason": f"RATE_LIMIT_SOFT_CAP reached ({used_weight_1m} >= {self.rate_limit_soft_cap})",
                "rate_limit_throttled": True,
                "circuit_open": False,
                "priority_symbols": [],
                "round_robin_symbols": [],
            }

        if not eligible_universe:
            return {
                "symbols": [],
                "reason": "EMPTY_ELIGIBLE_UNIVERSE",
                "rate_limit_throttled": False,
                "circuit_open": False,
                "priority_symbols": [],
                "round_robin_symbols": [],
            }

        # Load backoff timestamps so failing symbols cool down without stalling the queue
        conn = self.sqlite._connect()
        try:
            backoff_rows = conn.execute(
                "SELECT symbol, backoff_until_utc FROM cf_coverage_symbols WHERE backoff_until_utc IS NOT NULL"
            ).fetchall()
        finally:
            conn.close()
        backed_off: set[str] = set()
        for r in backoff_rows:
            bdt = _parse_iso(r["backoff_until_utc"])
            if bdt is not None and now < bdt:
                backed_off.add(str(r["symbol"]).upper())

        # Stable deterministic ordering: liquidity_score DESC, symbol ASC
        ordered = sorted(
            eligible_universe,
            key=lambda m: (-float(getattr(m, "liquidity_score", 0.0) or 0.0), str(getattr(m, "symbol", "")).upper()),
        )
        all_syms = [str(getattr(m, "symbol", "")).upper() for m in ordered]
        n = len(all_syms)

        # 1. Priority slots (top liquid symbols not currently in backoff)
        priority_syms: list[str] = []
        p_cap = max(0, min(priority_slots, batch_size))
        for sym in all_syms:
            if len(priority_syms) >= p_cap:
                break
            if sym not in backed_off:
                priority_syms.append(sym)

        # 2. Fair round-robin slots sweeping sequentially through the ENTIRE eligible universe
        rr_syms: list[str] = []
        selected: set[str] = set(priority_syms)
        cursor = self.rr_cursor % n
        scanned_steps = 0
        while len(priority_syms) + len(rr_syms) < min(batch_size, n) and scanned_steps < n:
            cand = all_syms[cursor]
            cursor = (cursor + 1) % n
            scanned_steps += 1
            if cand in selected or cand in backed_off:
                continue
            selected.add(cand)
            rr_syms.append(cand)

        batch = priority_syms + rr_syms
        self.rr_cursor = cursor
        self.last_batch = batch
        self._persist_state()
        return {
            "symbols": batch,
            "reason": "SCHEDULED",
            "rate_limit_throttled": False,
            "circuit_open": False,
            "priority_symbols": priority_syms,
            "round_robin_symbols": rr_syms,
            "rr_cursor_next": self.rr_cursor,
            "backed_off_count": len(backed_off),
        }

    def record_symbol_result(
        self,
        symbol: str,
        *,
        status: str,  # OK | INCOMPLETE | STALE | FAILED
        duration_ms: float = 0.0,
        liquidity_tier: str = "TIER_3",
        error: str | None = None,
        now_utc: datetime | None = None,
    ) -> None:
        self.ensure_schema()
        now = now_utc or datetime.now(UTC)
        sym = symbol.upper()
        now_iso = now.isoformat()
        with self.sqlite.transaction() as conn:
            row = conn.execute(
                "SELECT attempt_count, fail_count, last_success_utc FROM cf_coverage_symbols WHERE symbol = ?",
                (sym,),
            ).fetchone()
            attempts = (int(row["attempt_count"]) if row else 0) + 1
            prev_fails = int(row["fail_count"]) if row else 0
            last_ok = row["last_success_utc"] if row else None
            if status == "OK":
                fails = 0
                last_ok = now_iso
                backoff_iso = None
            else:
                fails = prev_fails + 1
                backoff_sec = min(1800.0, 30.0 * (2 ** min(fails - 1, 5)))
                backoff_iso = (now + timedelta(seconds=backoff_sec)).isoformat()
            conn.execute(
                """
                INSERT INTO cf_coverage_symbols (
                    symbol, liquidity_tier, last_attempt_utc, last_success_utc,
                    last_status, last_duration_ms, last_error, attempt_count,
                    fail_count, backoff_until_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(symbol) DO UPDATE SET
                    liquidity_tier=excluded.liquidity_tier,
                    last_attempt_utc=excluded.last_attempt_utc,
                    last_success_utc=excluded.last_success_utc,
                    last_status=excluded.last_status,
                    last_duration_ms=excluded.last_duration_ms,
                    last_error=excluded.last_error,
                    attempt_count=excluded.attempt_count,
                    fail_count=excluded.fail_count,
                    backoff_until_utc=excluded.backoff_until_utc
                """,
                (sym, liquidity_tier, now_iso, last_ok, status, round(float(duration_ms), 1), error, attempts, fails, backoff_iso),
            )

    def record_cycle_complete(
        self,
        *,
        scanned_ok: int,
        scanned_failed: int,
        next_interval_sec: float = 180.0,
        now_utc: datetime | None = None,
    ) -> None:
        self.ensure_schema()
        now = now_utc or datetime.now(UTC)
        self.cycle_count += 1
        self.last_scan_utc = now.isoformat()
        self.next_scheduled_utc = (now + timedelta(seconds=max(10.0, next_interval_sec))).isoformat()
        if scanned_ok == 0 and scanned_failed > 0:
            self.consecutive_errors += 1
            if self.consecutive_errors >= self.circuit_breaker_fails:
                self.circuit_open_until_utc = (now + timedelta(seconds=self.circuit_cooldown_sec)).isoformat()
        else:
            self.consecutive_errors = 0
            self.circuit_open_until_utc = None
        self._persist_state()

    def status(
        self,
        eligible_universe: list[Any] | dict[str, Any] | None = None,
        *,
        excluded_summary: dict[str, int] | None = None,
        now_utc: datetime | None = None,
    ) -> dict[str, Any]:
        """Compute exact Phase 18.2 §3 coverage metrics separating universe vs fresh vs historical."""
        self.ensure_schema()
        now = now_utc or datetime.now(UTC)
        if isinstance(eligible_universe, dict):
            eligible_syms = {str(k).upper() for k in eligible_universe.keys()}
        elif eligible_universe is not None:
            eligible_syms = {str(getattr(m, "symbol", "")).upper() for m in eligible_universe}
        else:
            eligible_syms = set()
        eligible_count = len(eligible_syms)
        excluded_count = sum(int(v) for v in (excluded_summary or {}).values())

        conn = self.sqlite._connect()
        try:
            rows = conn.execute("SELECT * FROM cf_coverage_symbols").fetchall()
            try:
                analyses_rows = conn.execute("SELECT symbol, data_state, analyzed_at_utc FROM cf_symbol_analyses").fetchall()
            except Exception:
                analyses_rows = []
        finally:
            conn.close()

        # Merge historical cf_symbol_analyses timestamps so pre-Phase-18.2 analyses are counted honestly
        hist_by_sym: dict[str, tuple[str, str]] = {
            str(r["symbol"]).upper(): (str(r["data_state"] or "UNKNOWN"), str(r["analyzed_at_utc"] or ""))
            for r in analyses_rows
        }
        cov_by_sym = {str(r["symbol"]).upper(): dict(r) for r in rows}

        all_seen = set(hist_by_sym.keys()) | set(cov_by_sym.keys())
        if eligible_syms:
            seen_eligible = all_seen & eligible_syms
        else:
            seen_eligible = all_seen

        fresh_window_count = 0
        ok_count = 0
        failed_count = 0
        incomplete_count = 0
        stale_count = 0
        durations: list[float] = []

        for sym in seen_eligible:
            cr = cov_by_sym.get(sym)
            last_ok_str = (cr.get("last_success_utc") if cr else None) or (hist_by_sym.get(sym, ("", ""))[1] or None)
            last_ok_dt = _parse_iso(last_ok_str)
            if last_ok_dt is not None:
                ok_count += 1
                age = (now - last_ok_dt).total_seconds()
                if age <= self.coverage_window_sec:
                    fresh_window_count += 1
                else:
                    stale_count += 1
            if cr:
                st = str(cr.get("last_status") or "").upper()
                if st == "FAILED":
                    failed_count += 1
                elif st == "INCOMPLETE":
                    incomplete_count += 1
                elif st == "STALE" and last_ok_dt is None:
                    stale_count += 1
                if cr.get("last_duration_ms") is not None:
                    durations.append(float(cr["last_duration_ms"]))

        cov_pct = round((fresh_window_count / eligible_count) * 100.0, 2) if eligible_count > 0 else 0.0
        remaining = max(0, eligible_count - fresh_window_count)
        avg_ms = round(sum(durations) / len(durations), 1) if durations else None
        est_remaining_sec = round((remaining * avg_ms) / 1000.0, 1) if (avg_ms is not None and remaining > 0) else 0.0

        screened_count = 0
        last_screen_utc = None
        try:
            conn = self.sqlite._connect()
            try:
                sr = conn.execute(
                    "SELECT COUNT(*) AS c, MAX(screened_at_utc) AS mx FROM cf_universe_screen"
                ).fetchone()
                if sr:
                    screened_count = int(sr["c"] or 0)
                    last_screen_utc = sr["mx"]
            finally:
                conn.close()
        except Exception:
            pass

        return {
            "total_discovered": eligible_count + excluded_count,
            "eligible_universe": eligible_count,
            "excluded_instruments": excluded_count,
            "excluded_summary": dict(excluded_summary or {}),
            "stage_a_screened_count": screened_count,
            "stage_a_screen_pct": round((screened_count / eligible_count) * 100.0, 2) if eligible_count > 0 else 0.0,
            "stage_a_last_screen_utc": last_screen_utc,
            "current_batch": list(self.last_batch),
            "current_batch_size": len(self.last_batch),
            "unique_analyzed_historical": len(seen_eligible),
            "unique_analyzed_window": fresh_window_count,
            "freshly_analyzed_instruments": fresh_window_count,
            "successfully_analyzed_count": ok_count,
            "incomplete_count": incomplete_count,
            "stale_count": stale_count,
            "failed_count": failed_count,
            "remaining_instruments": remaining,
            "estimated_remaining_sweep_sec": est_remaining_sec,
            "coverage_pct": cov_pct,
            "full_coverage_claimed": bool(eligible_count > 0 and fresh_window_count >= eligible_count),
            "coverage_window_sec": self.coverage_window_sec,
            "avg_analysis_duration_ms": avg_ms,
            "rr_cursor": self.rr_cursor,
            "cycle_count": self.cycle_count,
            "circuit_open": self.is_circuit_open(now),
            "circuit_open_until_utc": self.circuit_open_until_utc,
            "consecutive_errors": self.consecutive_errors,
            "last_scan_utc": self.last_scan_utc,
            "next_scheduled_utc": self.next_scheduled_utc,
            "rate_limit_soft_cap": self.rate_limit_soft_cap,
        }
