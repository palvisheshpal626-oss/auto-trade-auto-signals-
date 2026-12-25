"""Unified Multi-Market Lifecycle Signal Engine (Integrates M01-M14 + Patterns + M10 + M18).

Single source of truth for analytical & DEMO-candidate signals across Crypto Spot,
Crypto Futures, Forex (external feed), and MT5 Broker. Zero second pipelines; zero
fabricated calibrated probabilities; M18 Risk Firewall & M19 Execution stay mandatory.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any

from loguru import logger
from pydantic import BaseModel, Field


class SignalLifecycle(StrEnum):
    DETECTED = "DETECTED"
    ANALYSING = "ANALYSING"
    VALIDATED = "VALIDATED"
    WAITING_FOR_CONFIRMATION = "WAITING_FOR_CONFIRMATION"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    INVALIDATED = "INVALIDATED"
    EXECUTION_PENDING = "EXECUTION_PENDING"
    EXECUTED = "EXECUTED"
    CLOSED = "CLOSED"


class SignalTransition(BaseModel):
    from_state: str | None = None
    to_state: str
    timestamp_utc: str
    reason: str


class UnifiedSignalRecord(BaseModel):
    signal_id: str
    dedup_key: str
    instrument: str
    market: str
    provider: str
    timeframe: str
    strategy: str
    strategy_version: str = "1.0.0"
    candle_timestamp_utc: str
    detection_time_utc: str
    direction: str  # BUY | SELL | WAIT | REJECTED | INSUFFICIENT_DATA
    entry_ref: float | None = None
    sl_ref: float | None = None
    tp_ref: float | None = None
    risk_reward: float | None = None
    raw_score: float = 0.0
    calibrated_probability: float | None = None
    calibration_status: str = "UNAVAILABLE"
    expected_gross_value_r: float | None = None
    estimated_cost_r: float | None = None
    expected_net_value_r: float | None = None
    market_regime: str = "UNCERTAIN"
    detected_patterns: list[str] = Field(default_factory=list)
    indicator_confirmation: dict[str, Any] = Field(default_factory=dict)
    mtf_agreement: str = "UNKNOWN"
    expiration_utc: str
    lifecycle_state: SignalLifecycle = SignalLifecycle.DETECTED
    final_decision: str  # BUY | SELL | WAIT | REJECTED | INSUFFICIENT_DATA
    execution_eligible: bool = False
    m18_required: bool = True
    explanation: str
    rejection_reasons: list[str] = Field(default_factory=list)
    overlay_lines: list[dict[str, Any]] = Field(default_factory=list)
    transitions: list[SignalTransition] = Field(default_factory=list)


class UnifiedSignalLifecycleEngine:
    """Persists deduplicated multi-market signals with explicit lifecycle transitions."""

    def __init__(self, services: Any) -> None:
        self.services = services
        self.signals: dict[str, UnifiedSignalRecord] = {}
        self._dedup_index: dict[str, str] = {}
        self._db_ready = False

    def _hydrate_from_db(self) -> None:
        sq = getattr(self.services, "sqlite", None)
        if sq is None:
            return
        try:
            conn = sq._connect()
            try:
                rows = conn.execute(
                    "SELECT payload_json FROM mm_unified_signals ORDER BY updated_at_utc DESC LIMIT 300;"
                ).fetchall()
            finally:
                conn.close()
            for r in rows:
                try:
                    sig = UnifiedSignalRecord.model_validate_json(r["payload_json"])
                    self.signals[sig.signal_id] = sig
                    self._dedup_index[sig.dedup_key] = sig.signal_id
                except Exception:
                    continue
        except Exception as exc:
            logger.debug("mm_unified_signals hydrate warning: {}", exc)

    def _ensure_db(self) -> None:
        sq = getattr(self.services, "sqlite", None)
        if sq is None or self._db_ready:
            return
        try:
            conn = sq._connect()
            try:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS mm_unified_signals (
                        signal_id TEXT PRIMARY KEY,
                        dedup_key TEXT NOT NULL UNIQUE,
                        instrument TEXT NOT NULL,
                        market TEXT NOT NULL,
                        provider TEXT NOT NULL,
                        timeframe TEXT NOT NULL,
                        strategy TEXT NOT NULL,
                        direction TEXT NOT NULL,
                        lifecycle_state TEXT NOT NULL,
                        final_decision TEXT NOT NULL,
                        execution_eligible INTEGER NOT NULL DEFAULT 0,
                        raw_score REAL NOT NULL DEFAULT 0,
                        expiration_utc TEXT NOT NULL,
                        payload_json TEXT NOT NULL,
                        updated_at_utc TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS mm_signal_transitions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        signal_id TEXT NOT NULL,
                        from_state TEXT,
                        to_state TEXT NOT NULL,
                        reason TEXT NOT NULL,
                        timestamp_utc TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS idx_mm_sig_sym ON mm_unified_signals(instrument, lifecycle_state);
                    """
                )
            finally:
                conn.close()
            self._db_ready = True
            self._hydrate_from_db()
        except Exception as exc:
            logger.debug("mm_unified_signals init warning: {}", exc)

    def _persist_signal(self, sig: UnifiedSignalRecord, new_transitions: list[SignalTransition]) -> None:
        sq = getattr(self.services, "sqlite", None)
        if sq is None:
            return
        self._ensure_db()
        try:
            with sq.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO mm_unified_signals (
                        signal_id, dedup_key, instrument, market, provider, timeframe,
                        strategy, direction, lifecycle_state, final_decision,
                        execution_eligible, raw_score, expiration_utc, payload_json, updated_at_utc
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(signal_id) DO UPDATE SET
                        lifecycle_state=excluded.lifecycle_state,
                        final_decision=excluded.final_decision,
                        execution_eligible=excluded.execution_eligible,
                        payload_json=excluded.payload_json,
                        updated_at_utc=excluded.updated_at_utc;
                    """,
                    (
                        sig.signal_id,
                        sig.dedup_key,
                        sig.instrument,
                        sig.market,
                        sig.provider,
                        sig.timeframe,
                        sig.strategy,
                        sig.direction,
                        sig.lifecycle_state.value,
                        sig.final_decision,
                        1 if sig.execution_eligible else 0,
                        sig.raw_score,
                        sig.expiration_utc,
                        json.dumps(sig.model_dump(mode="json"), default=str),
                        datetime.now(UTC).isoformat(),
                    ),
                )
                if new_transitions:
                    conn.executemany(
                        """
                        INSERT INTO mm_signal_transitions (signal_id, from_state, to_state, reason, timestamp_utc)
                        VALUES (?, ?, ?, ?, ?);
                        """,
                        [
                            (sig.signal_id, t.from_state, t.to_state, t.reason, t.timestamp_utc)
                            for t in new_transitions
                        ],
                    )
        except Exception as exc:
            logger.debug("mm_unified_signals persist warning: {}", exc)

    def _add_transition(self, sig: UnifiedSignalRecord, to_state: SignalLifecycle, reason: str) -> SignalTransition:
        prev = sig.lifecycle_state.value if sig.transitions else None
        tr = SignalTransition(
            from_state=prev,
            to_state=to_state.value,
            timestamp_utc=datetime.now(UTC).isoformat(),
            reason=reason,
        )
        sig.lifecycle_state = to_state
        sig.transitions.append(tr)
        return tr

    def expire_stale_signals(self, now_utc: datetime | None = None) -> int:
        now = now_utc or datetime.now(UTC)
        expired_count = 0
        for sig in list(self.signals.values()):
            if sig.lifecycle_state in (
                SignalLifecycle.EXPIRED,
                SignalLifecycle.INVALIDATED,
                SignalLifecycle.CLOSED,
                SignalLifecycle.REJECTED,
            ):
                continue
            try:
                exp_dt = datetime.fromisoformat(sig.expiration_utc.replace("Z", "+00:00")).astimezone(UTC)
                if now >= exp_dt:
                    tr = self._add_transition(sig, SignalLifecycle.EXPIRED, "Signal TTL expired before execution approval.")
                    self._persist_signal(sig, [tr])
                    expired_count += 1
            except Exception:
                pass
        return expired_count

    async def generate_from_multi_market(self, *, run_pattern_scan: bool = False) -> dict[str, Any]:
        """Generate unified deduplicated signals across Crypto Spot/Futures, Forex & MT5."""
        self.expire_stale_signals()
        di = getattr(self.services, "data_intelligence", None)
        mm = getattr(di, "multi_market", None) if di is not None else None
        ps = getattr(self.services, "pattern_scanner", None)
        nm = getattr(self.services, "news_macro", None)

        if mm is None:
            return {"generated": 0, "deduplicated": 0, "total": len(self.signals)}
        if run_pattern_scan and ps is not None:
            await ps.scan_universe(timeframes=("M15", "H1", "H4"))

        opps = list(mm.ranked_opportunities or [])
        if not opps:
            opps = await mm.refresh_ranked_opportunities(sample_symbols=8)

        now = datetime.now(UTC)
        generated = 0
        deduplicated = 0

        for opp in opps:
            sym = str(opp.get("symbol") or "").upper()
            mkt = str(opp.get("market") or "").upper()
            prov = str(opp.get("provider") or "")
            tf = "H1"
            strat = (
                "VOL_EXPANSION_BREAKOUT"
                if (sym == "XAUUSD" and mkt in ("METALS", "MT5_BROKER"))
                else "MULTI_TIMEFRAME_CONFLUENCE_ANALYTICAL"
            )
            candle_ts = str(opp.get("analyzed_at_utc") or now.isoformat())[:13] + ":00:00+00:00"
            dedup_raw = f"{sym}|{prov}|{tf}|{strat}|{candle_ts}"
            dedup_key = hashlib.sha256(dedup_raw.encode("utf-8")).hexdigest()[:20]

            if dedup_key in self._dedup_index:
                deduplicated += 1
                continue

            # Pull matched patterns & overlays from PatternScanner
            matched_pats = []
            overlays: list[dict[str, Any]] = []
            if ps is not None:
                matched_pats = [
                    p
                    for p in ps.patterns
                    if p.instrument == sym and p.timeframe in ("M15", "H1", "H4")
                ]
                for p in matched_pats[:4]:
                    overlays.extend(p.overlay_lines)

            an = mm.analysis_cache.get(f"{mkt}:{sym}") or {}
            h1 = (an.get("timeframes") or {}).get("H1") or {}
            ind_conf = {
                "rsi14": h1.get("rsi14"),
                "macd_hist": h1.get("macd_hist"),
                "ema20": h1.get("ema20"),
                "ema50": h1.get("ema50"),
                "adx14": h1.get("adx14"),
                "atr14": h1.get("atr14"),
                "volume_type": h1.get("volume_type"),
                "volume_spike_ratio": h1.get("volume_spike_ratio"),
            }

            direction = str(opp.get("direction") or "WAIT").upper()
            rej: list[str] = list(opp.get("rejection_reasons") or [])

            # Check M10 high-impact economic event lockout
            if nm is not None and mkt in ("FOREX", "METALS", "MT5_BROKER"):
                for fl in nm.calendar.compute_lockout_flags(symbol=sym, now_utc=now):
                    if fl.active:
                        rej.append(f"M10 HIGH-IMPACT NEWS LOCKOUT: {fl.event_name}")

            # External feeds are strictly data-only (never route Binance/biquote to MT5!)
            is_mt5 = prov == "mt5_broker_terminal"
            if not is_mt5:
                rej.append(f"Provider '{prov}' is DATA_ONLY (no authorized broker execution adapter).")

            est_cost_r = 0.08 if "CRYPTO" in mkt else 0.12
            sig = UnifiedSignalRecord(
                signal_id=f"sig-{uuid.uuid4().hex[:10]}",
                dedup_key=dedup_key,
                instrument=sym,
                market=mkt,
                provider=prov,
                timeframe=tf,
                strategy=strat,
                strategy_version="1.0.0",
                candle_timestamp_utc=candle_ts,
                detection_time_utc=now.isoformat(),
                direction=direction,
                entry_ref=opp.get("entry_ref"),
                sl_ref=opp.get("sl_ref"),
                tp_ref=opp.get("tp_ref"),
                risk_reward=opp.get("rr_ref"),
                raw_score=float(opp.get("rank_score") or 0.0),
                calibrated_probability=None,  # Never fabricate calibrated probability
                calibration_status="UNAVAILABLE",
                expected_gross_value_r=None,
                estimated_cost_r=est_cost_r,
                expected_net_value_r=None,
                market_regime=str(opp.get("regime") or "UNCERTAIN"),
                detected_patterns=[f"{p.pattern_name} ({p.confirmation_status})" for p in matched_pats[:8]],
                indicator_confirmation=ind_conf,
                mtf_agreement=str(opp.get("mtf_alignment") or "UNKNOWN"),
                expiration_utc=(now + timedelta(hours=2)).isoformat(),
                lifecycle_state=SignalLifecycle.DETECTED,
                final_decision="REJECTED" if (rej and direction in ("BUY", "SELL")) else direction,
                execution_eligible=False,
                m18_required=True,
                explanation=str(opp.get("explanation") or ""),
                rejection_reasons=rej,
                overlay_lines=overlays,
            )

            # Explicit lifecycle transitions
            new_trs: list[SignalTransition] = []
            new_trs.append(
                SignalTransition(
                    from_state=None,
                    to_state=SignalLifecycle.DETECTED.value,
                    timestamp_utc=now.isoformat(),
                    reason=f"Detected via {prov} MTF analysis + pattern scanner.",
                )
            )
            sig.transitions.append(new_trs[-1])
            new_trs.append(
                self._add_transition(
                    sig,
                    SignalLifecycle.ANALYSING,
                    f"Indicators/MTF={sig.mtf_agreement}, patterns={len(matched_pats)}, regime={sig.market_regime}.",
                )
            )
            if direction in ("WAIT", "INSUFFICIENT_DATA"):
                new_trs.append(
                    self._add_transition(
                        sig,
                        SignalLifecycle.WAITING_FOR_CONFIRMATION,
                        sig.explanation or "Insufficient MTF/pattern confluence.",
                    )
                )
            elif rej:
                new_trs.append(
                    self._add_transition(
                        sig,
                        SignalLifecycle.REJECTED,
                        "; ".join(rej[:3]),
                    )
                )
            else:
                new_trs.append(
                    self._add_transition(
                        sig,
                        SignalLifecycle.VALIDATED,
                        "Passed analytical gates; awaiting M18 Risk Firewall & broker confirmation.",
                    )
                )

            self.signals[sig.signal_id] = sig
            self._dedup_index[dedup_key] = sig.signal_id
            self._persist_signal(sig, new_trs)
            generated += 1

        return {
            "generated": generated,
            "deduplicated": deduplicated,
            "total": len(self.signals),
            "demo_approved_count": sum(
                1 for s in self.signals.values() if s.lifecycle_state == SignalLifecycle.APPROVED and s.execution_eligible
            ),
        }

    def record_m02_signal(
        self,
        *,
        instrument: str,
        market: str,
        provider: str,
        timeframe: str,
        strategy: str,
        candle_timestamp_utc: str,
        direction: str,
        raw_score: float,
        market_regime: str,
        mtf_agreement: str,
        indicator_confirmation: dict[str, Any],
        detected_patterns: list[str],
        entry_ref: float | None,
        sl_ref: float | None,
        tp_ref: float | None,
        risk_reward: float | None,
        explanation: str,
        rejection_reasons: list[str],
        overlay_lines: list[dict[str, Any]] | None = None,
    ) -> tuple[UnifiedSignalRecord, bool]:
        """Deduplicate and persist an M02-evaluated signal via the unified lifecycle engine."""
        self._ensure_db()
        sym = instrument.upper()
        tf = timeframe.upper()
        candle_bucket = str(candle_timestamp_utc or datetime.now(UTC).isoformat())[:16]
        dedup_raw = f"{sym}|{provider}|{tf}|{strategy}|{candle_bucket}"
        dedup_key = hashlib.sha256(dedup_raw.encode("utf-8")).hexdigest()[:20]
        existing_id = self._dedup_index.get(dedup_key)
        if existing_id and existing_id in self.signals:
            return self.signals[existing_id], False

        now = datetime.now(UTC)
        rej = list(rejection_reasons)
        if provider != "mt5_broker_terminal" and not any("DATA_ONLY" in r for r in rej):
            rej.append(f"Provider '{provider}' is DATA_ONLY (no authorized auto-execution adapter).")
        est_cost_r = 0.08 if "CRYPTO" in market.upper() else 0.12
        dir_up = direction.upper()
        sig = UnifiedSignalRecord(
            signal_id=f"sig-{uuid.uuid4().hex[:10]}",
            dedup_key=dedup_key,
            instrument=sym,
            market=market.upper(),
            provider=provider,
            timeframe=tf,
            strategy=strategy,
            strategy_version="1.0.0",
            candle_timestamp_utc=candle_timestamp_utc,
            detection_time_utc=now.isoformat(),
            direction=dir_up,
            entry_ref=entry_ref,
            sl_ref=sl_ref,
            tp_ref=tp_ref,
            risk_reward=risk_reward,
            raw_score=round(float(raw_score), 2),
            calibrated_probability=None,
            calibration_status="UNAVAILABLE",
            expected_gross_value_r=None,
            estimated_cost_r=est_cost_r,
            expected_net_value_r=None,
            market_regime=market_regime,
            detected_patterns=detected_patterns[:12],
            indicator_confirmation=indicator_confirmation,
            mtf_agreement=mtf_agreement,
            expiration_utc=(now + timedelta(hours=2)).isoformat(),
            lifecycle_state=SignalLifecycle.DETECTED,
            final_decision="REJECTED" if (rej and dir_up in ("BUY", "SELL")) else dir_up,
            execution_eligible=False,
            m18_required=True,
            explanation=explanation,
            rejection_reasons=rej,
            overlay_lines=(overlay_lines or [])[:20],
        )
        trs = [
            SignalTransition(
                from_state=None,
                to_state=SignalLifecycle.DETECTED.value,
                timestamp_utc=now.isoformat(),
                reason=f"Evaluated by M02 via {provider} ({tf}).",
            )
        ]
        sig.transitions.append(trs[0])
        trs.append(
            self._add_transition(
                sig,
                SignalLifecycle.ANALYSING,
                f"MTF={mtf_agreement}, regime={market_regime}, patterns={len(detected_patterns)}.",
            )
        )
        if dir_up in ("WAIT", "INSUFFICIENT_DATA"):
            trs.append(
                self._add_transition(
                    sig,
                    SignalLifecycle.WAITING_FOR_CONFIRMATION,
                    explanation or "Inconclusive confluence; waiting for confirmation.",
                )
            )
        elif rej:
            trs.append(self._add_transition(sig, SignalLifecycle.REJECTED, "; ".join(rej[:3])))
        else:
            trs.append(
                self._add_transition(
                    sig,
                    SignalLifecycle.VALIDATED,
                    "Passed analytical checks; awaiting M18 Risk Firewall & calibration gate.",
                )
            )
        self.signals[sig.signal_id] = sig
        self._dedup_index[dedup_key] = sig.signal_id
        self._persist_signal(sig, trs)
        return sig, True

    def list_signals(
        self,
        *,
        market: str | None = None,
        direction: str | None = None,
        state: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        self.expire_stale_signals()
        items = list(self.signals.values())
        if market and market.upper() != "ALL":
            mq = market.upper().replace(" ", "_").replace("/", "_")
            if mq == "CRYPTO":
                items = [s for s in items if "CRYPTO" in s.market]
            elif mq in ("FOREX_MT5", "FOREX__MT5", "MT5"):
                items = [s for s in items if s.provider == "mt5_broker_terminal" or s.market in ("FOREX", "METALS", "INDICES", "MT5_BROKER")]
            else:
                items = [s for s in items if s.market == mq]
        if direction and direction.upper() != "ALL":
            items = [s for s in items if s.direction == direction.upper()]
        if state and state.upper() != "ALL":
            items = [s for s in items if s.lifecycle_state.value == state.upper()]
        items.sort(key=lambda s: s.raw_score, reverse=True)
        return [s.model_dump(mode="json") for s in items[:limit]]

    def get_lifecycle(self, signal_id: str) -> dict[str, Any] | None:
        sig = self.signals.get(signal_id)
        if sig is None:
            return None
        return sig.model_dump(mode="json")
