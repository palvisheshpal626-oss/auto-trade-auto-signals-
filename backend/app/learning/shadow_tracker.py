"""M21 Shadow Opportunity Learning Tracker (strictly isolated from real MT5 trade stats)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from app.learning.models import ShadowOpportunityRecord


class ShadowOpportunityTracker:
    """Persists rejected/non-executed candidates and evaluates hypothetical SL/TP outcomes."""

    def __init__(self, sqlite_store: Any) -> None:
        self.sqlite = sqlite_store
        self._ensure_table()

    def _ensure_table(self) -> None:
        if self.sqlite is None:
            return
        with self.sqlite.transaction() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS m21_shadow_outcomes (
                    shadow_id TEXT PRIMARY KEY,
                    candidate_id TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    strategy_id TEXT NOT NULL,
                    hypothetical_outcome TEXT NOT NULL,
                    signal_timestamp_utc TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );
                """
            )

    def record_rejected_candidate(
        self,
        *,
        candidate_id: str,
        symbol: str,
        timeframe: str,
        strategy_id: str,
        direction: str,
        entry_price: float,
        hypothetical_sl: float,
        hypothetical_tp: float,
        regime: str = "UNKNOWN",
        raw_probability: float | None = None,
        calibrated_probability: float | None = None,
        rejection_stage: str = "HUNTER_GATE",
        rejection_reason: str = "",
        spread_points: float = 0.0,
        volatility: float = 0.0,
        signal_timestamp_utc: str | None = None,
    ) -> ShadowOpportunityRecord | None:
        if direction not in ("BUY", "SELL") or entry_price <= 0 or hypothetical_sl <= 0 or hypothetical_tp <= 0:
            return None
        sid = f"shd_{uuid.uuid4().hex[:10]}"
        rec = ShadowOpportunityRecord(
            shadow_id=sid,
            candidate_id=candidate_id,
            symbol=symbol,
            timeframe=timeframe,
            strategy_id=strategy_id,
            direction=direction,
            signal_timestamp_utc=signal_timestamp_utc or datetime.now(UTC).isoformat(),
            entry_price=entry_price,
            hypothetical_sl=hypothetical_sl,
            hypothetical_tp=hypothetical_tp,
            regime=regime,
            raw_probability=raw_probability,
            calibrated_probability=calibrated_probability,
            rejection_stage=rejection_stage,
            rejection_reason=rejection_reason,
            spread_points=spread_points,
            volatility=volatility,
        )
        if self.sqlite is not None:
            with self.sqlite.transaction() as conn:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO m21_shadow_outcomes (
                        shadow_id, candidate_id, symbol, strategy_id,
                        hypothetical_outcome, signal_timestamp_utc, payload_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        rec.shadow_id,
                        rec.candidate_id,
                        rec.symbol,
                        rec.strategy_id,
                        rec.hypothetical_outcome,
                        rec.signal_timestamp_utc,
                        json.dumps(rec.model_dump()),
                    ),
                )
        return rec

    def list_records(self, limit: int = 100) -> list[ShadowOpportunityRecord]:
        if self.sqlite is None:
            return []
        self._ensure_table()
        conn = self.sqlite._connect()
        try:
            rows = conn.execute(
                "SELECT payload_json FROM m21_shadow_outcomes ORDER BY signal_timestamp_utc DESC LIMIT ?;",
                (max(1, min(limit, 500)),),
            ).fetchall()
            return [ShadowOpportunityRecord(**json.loads(r["payload_json"])) for r in rows]
        finally:
            conn.close()

    def evaluate_pending_with_candles(self, chart_ta: Any, max_eval: int = 25) -> int:
        """Evaluate pending shadow records using subsequent candles (no look-ahead)."""
        if chart_ta is None or self.sqlite is None:
            return 0
        # Query oldest PENDING records directly so a backlog of recent pending rows never starves older ones
        with self.sqlite.transaction() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM m21_shadow_outcomes "
                "WHERE hypothetical_outcome = 'PENDING' "
                "ORDER BY signal_timestamp_utc ASC LIMIT ?;",
                (max_eval,),
            ).fetchall()
        pending = [ShadowOpportunityRecord.model_validate_json(r[0]) for r in rows]
        updated = 0
        for rec in pending:
            try:
                sig_dt = datetime.fromisoformat(rec.signal_timestamp_utc.replace("Z", "+00:00"))
                candles = chart_ta.get_candles(rec.symbol, rec.timeframe, count=250)
                if not candles:
                    continue
                risk = abs(rec.entry_price - rec.hypothetical_sl)
                if risk <= 0:
                    continue
                outcome = "PENDING"
                net_r: float | None = None
                for c in candles:
                    cts = getattr(c, "timestamp", None) or getattr(c, "time", None)
                    if isinstance(cts, str):
                        cts = datetime.fromisoformat(cts.replace("Z", "+00:00"))
                    if isinstance(cts, datetime) and cts <= sig_dt:
                        continue
                    hi = float(c.high)
                    lo = float(c.low)
                    if rec.direction == "BUY":
                        hit_sl = lo <= rec.hypothetical_sl
                        hit_tp = hi >= rec.hypothetical_tp
                    else:
                        hit_sl = hi >= rec.hypothetical_sl
                        hit_tp = lo <= rec.hypothetical_tp
                    if hit_sl and hit_tp:
                        outcome = "AMBIGUOUS"
                        net_r = 0.0
                        break
                    if hit_sl:
                        outcome = "LOSS"
                        net_r = -1.05  # includes spread/cost friction
                        break
                    if hit_tp:
                        outcome = "WIN"
                        reward = abs(rec.hypothetical_tp - rec.entry_price)
                        net_r = round((reward / risk) - 0.05, 3)
                        break
                if outcome != "PENDING":
                    rec.hypothetical_outcome = outcome
                    rec.hypothetical_net_r = net_r
                    rec.evaluated_at_utc = datetime.now(UTC).isoformat()
                    with self.sqlite.transaction() as conn:
                        conn.execute(
                            "UPDATE m21_shadow_outcomes SET hypothetical_outcome = ?, payload_json = ? WHERE shadow_id = ?;",
                            (outcome, json.dumps(rec.model_dump()), rec.shadow_id),
                        )
                    updated += 1
            except Exception:
                continue
        return updated
