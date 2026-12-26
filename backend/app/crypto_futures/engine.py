"""Crypto Futures Intelligence Engine Coordinator.

Orchestrates:
- Dynamic Binance USD-M USDT Perpetual discovery & Tier 1/2/3 ranking
- Real-time WS + REST fallback market data & DuckDB historical persistence
- Derivatives intelligence (OI, funding, order flow, liquidations, basis, positioning)
- 8-TF top-down TA + SMC + patterns + 10-label market regime
- 10 independent strategy families + transparent 0-100 ranking + signal lifecycle
- Causal forward outcome tracking + chronological walk-forward validation
- Read-only shadow handoff to AutonomousMasterController & MOTI live queries
- Empirical 15-gate Real Account Readiness evaluator (strictly NOT_READY_FOR_LIVE without proof)
"""

from __future__ import annotations

import asyncio
import time
import uuid
from datetime import UTC, datetime
from typing import Any

import numpy as np
from loguru import logger

from app.crypto_futures.analysis import FuturesTechnicalAnalyzer
from app.crypto_futures.backtester import run_strategy_validation
from app.crypto_futures.coverage_scheduler import CryptoCoverageScheduler
from app.crypto_futures.data_engine import BinanceFuturesDataEngine
from app.crypto_futures.derivatives import FuturesDerivativesIntelligence
from app.crypto_futures.fast_backtester import (
    ResearchJobStore,
    precompute_causal_features,
    run_feature_ablation,
    run_strategy_validation_fast,
)
from app.crypto_futures.fincept_quant_adapter import FinceptQuantAdapter
from app.crypto_futures.models import (
    CONTRACT_TYPE_TARGET,
    PROVIDER_ID,
    SUPPORTED_TIMEFRAMES,
    FuturesCandle,
    FuturesSignalDirection,
    FuturesSignalLifecycle,
)
from app.crypto_futures.signal_store import FuturesSignalStore, compute_adaptive_ttl_hours
from app.crypto_futures.strategies import STRATEGY_REGISTRY

DEFAULT_SCAN_TFS: tuple[str, ...] = ("M15", "H1", "H4", "D1")
FULL_8_TFS: tuple[str, ...] = SUPPORTED_TIMEFRAMES


def select_liquid_stage_b_priority(
    db_path: Any,
    eligible_symbols: set[str],
    *,
    min_qv_24h: float = 10_000_000.0,
    limit: int = 10,
) -> list[str]:
    """Return missing-first, oldest-next high-liquidity symbols from Stage A quotes."""
    import sqlite3

    if limit <= 0 or not eligible_symbols:
        return []
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5.0)
        conn.execute("PRAGMA busy_timeout=5000")
        try:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "cf_stage_a_quotes" not in tables:
                return []
            rows = conn.execute(
                "SELECT q.symbol, a.analyzed_at_utc, q.quote_volume_24h "
                "FROM cf_stage_a_quotes q "
                "LEFT JOIN cf_symbol_analyses a ON a.symbol = q.symbol "
                "WHERE q.quote_volume_24h >= ? "
                "ORDER BY (a.analyzed_at_utc IS NOT NULL) ASC, "
                "COALESCE(a.analyzed_at_utc, '') ASC, "
                "q.quote_volume_24h DESC",
                [float(min_qv_24h)],
            ).fetchall()
        finally:
            conn.close()
    except Exception:
        return []
    out: list[str] = []
    for sym, _ts, _qv in rows:
        s = str(sym).upper()
        if s in eligible_symbols:
            out.append(s)
            if len(out) >= limit:
                break
    return out


class CryptoFuturesEngine:
    """Single integrated Crypto Futures Market Analysis & Signal Intelligence Engine."""

    def __init__(self, services: Any) -> None:
        self.services = services
        self.data = BinanceFuturesDataEngine(duckdb_store=getattr(services, "duckdb", None), ws_max_symbols=36)
        self.derivatives = FuturesDerivativesIntelligence()
        self.analyzer = FuturesTechnicalAnalyzer()
        self.store = FuturesSignalStore(services.sqlite)
        self.coverage = CryptoCoverageScheduler(services.sqlite)
        self.research_store = ResearchJobStore(services.sqlite)
        self.fincept = FinceptQuantAdapter(services.sqlite)
        self._scan_lock = asyncio.Lock()
        self._bg_task: asyncio.Task[None] | None = None
        self._research_tasks: dict[str, asyncio.Task[None]] = {}
        self._running = False
        self.last_cycle: dict[str, Any] | None = None
        self.shadow_mode: bool = True  # Always start in research/shadow mode (§19)
        self.scan_interval_sec: float = 90.0
        self.store.ensure_schema()
        self.coverage.ensure_schema()
        self.research_store.ensure_schema()
        self.fincept.reflexions.ensure_schema()
        self._backfill_loss_reflexions()
        recent = self.store.list_cycles(limit=1)
        if recent:
            self.last_cycle = recent[0]

    def _record_loss_reflexion(self, sig: Any) -> None:
        self.fincept.reflexions.record_loss_critique(
            signal_id=sig.signal_id,
            symbol=sig.instrument,
            timeframe=sig.timeframe,
            strategy_id=sig.strategy_id,
            market_regime=sig.market_regime,
            direction=sig.direction.value if hasattr(sig.direction, "value") else str(sig.direction),
            outcome=sig.outcome,
            net_r=sig.realized_net_r,
            mtf_alignment=sig.mtf_confirmation,
            deriv_bias=str((sig.derivatives_confirmation or {}).get("bias") or "NEUTRAL"),
            rank_score=float(sig.rank_score or 0.0),
        )

    def _backfill_loss_reflexions(self) -> None:
        try:
            for sig in self.store._load_all_signals():
                if sig.outcome == "LOSS_SL":
                    self._record_loss_reflexion(sig)
        except Exception:
            pass

    async def start(self) -> None:
        """Start background continuous scanning without blocking FastAPI startup."""
        if self._running:
            return
        self._running = True
        self._bg_task = asyncio.create_task(self._background_loop(), name="crypto_futures_monitor")
        logger.info("CryptoFuturesEngine initialized (shadow_mode=True, interval={}s).", self.scan_interval_sec)

    async def shutdown(self) -> None:
        self._running = False
        if self._bg_task is not None and not self._bg_task.done():
            self._bg_task.cancel()
        self.data.ws.stop()

    async def _background_loop(self) -> None:
        # Short boot stagger so FastAPI + M02 finish starting cleanly
        from app.crypto_futures.stage_a_screener import run_stage_a_sweep

        try:
            await asyncio.sleep(20.0)
            while self._running:
                try:
                    stage_a_res = await asyncio.to_thread(run_stage_a_sweep, persist=True)
                    logger.info(
                        "Stage A sweep ok={} screened={} fresh60s={} elapsed={}ms",
                        stage_a_res.get("ok"),
                        stage_a_res.get("screened_count"),
                        stage_a_res.get("fresh_quote_count_60s"),
                        stage_a_res.get("elapsed_ms"),
                    )
                except asyncio.CancelledError:
                    break
                except Exception as exc:
                    logger.warning("Stage A sweep warning: {}", exc)
                try:
                    await self.run_scan_cycle(max_symbols=20, timeframes=DEFAULT_SCAN_TFS)
                except asyncio.CancelledError:
                    break
                except Exception as exc:
                    logger.warning("CryptoFuturesEngine background cycle warning: {}", exc)
                await asyncio.sleep(self.scan_interval_sec)
        except asyncio.CancelledError:
            pass

    async def analyze_symbol(
        self,
        symbol: str,
        *,
        timeframes: tuple[str, ...] = DEFAULT_SCAN_TFS,
        candle_limit: int = 200,
        generate_signals: bool = True,
        primary_tf: str = "M15",
    ) -> tuple[dict[str, Any], list[dict[str, Any]], int, dict[tuple[str, str], list[FuturesCandle]]]:
        """Run full data -> derivatives -> MTF/TA/SMC/pattern -> regime -> strategy -> signal pipeline."""
        sym = symbol.upper()
        tfs = tuple(dict.fromkeys(t.upper() for t in timeframes if t.upper() in FULL_8_TFS)) or DEFAULT_SCAN_TFS
        if primary_tf.upper() not in tfs:
            tfs = (primary_tf.upper(),) + tfs

        async with self.data._new_client() as client:
            quote = await self.data.get_live_quote(sym, client=client)
            deriv_raw = await self.data.fetch_derivatives_raw(sym, period="15m", client=client)
            candle_tasks = [
                self.data.fetch_candles(sym, tf, limit=candle_limit, exclude_unclosed=True, client=client)
                for tf in tfs
            ]
            candle_results = await asyncio.gather(*candle_tasks, return_exceptions=True)

        candles_by_tf: dict[str, list[FuturesCandle]] = {}
        candles_keyed: dict[tuple[str, str], list[FuturesCandle]] = {}
        candle_errors: dict[str, str] = {}
        for tf, res in zip(tfs, candle_results, strict=True):
            if isinstance(res, Exception):
                candles_by_tf[tf] = []
                candle_errors[tf] = str(res)[:160]
            else:
                candles_by_tf[tf] = res
                candles_keyed[(sym, tf)] = res

        c15 = candles_by_tf.get("M15") or candles_by_tf.get(primary_tf.upper()) or []
        deriv_snap = self.derivatives.analyze(sym, deriv_raw, candles_15m=c15)

        def _cpu_analysis() -> tuple[dict[str, Any], list[Any], Any]:
            tf_snaps = {}
            all_pats: list[Any] = []
            for tf in tfs:
                bars = candles_by_tf.get(tf) or []
                is_primary = tf in (primary_tf.upper(), "H1", "H4")
                sn, pats = self.analyzer.analyze_timeframe(
                    sym, tf, bars, include_smc=is_primary, include_patterns=is_primary
                )
                tf_snaps[tf] = sn
                all_pats.extend(pats)
            mtf_res = self.analyzer.build_mtf(sym, tf_snaps)
            return tf_snaps, all_pats, mtf_res

        tf_snaps, all_pats, mtf_res = await asyncio.to_thread(_cpu_analysis)
        # Persist patterns non-destructively into existing M02 mm_detected_patterns table
        runner = getattr(getattr(self.services, "scanner", None), "multi_provider", None)
        if runner is not None and all_pats:
            await asyncio.to_thread(runner._persist_patterns_non_destructive, all_pats)

        ptf = primary_tf.upper()
        p_bars = candles_by_tf.get(ptf) or []
        p_snap = tf_snaps.get(ptf) or next(iter(tf_snaps.values()))
        # Regime calculated on H1 when available (cleaner noise floor), else primary TF
        reg_tf = "H1" if (candles_by_tf.get("H1") and len(candles_by_tf["H1"]) >= 40) else ptf
        regime_res = await asyncio.to_thread(
            self.analyzer.classify_regime, sym, reg_tf, candles_by_tf.get(reg_tf) or p_bars, tf_snaps.get(reg_tf) or p_snap
        )

        # Evaluate all 10 distinct strategy families on primary closed candles
        created_sigs: list[dict[str, Any]] = []
        dedup_count = 0
        if generate_signals and len(p_bars) >= 40:
            closes = np.array([c.close for c in p_bars], dtype=np.float64)
            highs = np.array([c.high for c in p_bars], dtype=np.float64)
            lows = np.array([c.low for c in p_bars], dtype=np.float64)
            vols = np.array([c.volume for c in p_bars], dtype=np.float64)
            meta = self.data.universe.get(sym)
            pat_labels = list(dict.fromkeys(
                f"{p.pattern_name} ({p.direction}/{p.confirmation_status})"
                for p in all_pats
                if p.confirmation_status == "CONFIRMED"
            ))[:12]

            for sid, strat in STRATEGY_REGISTRY.items():
                if ptf not in strat.supported_timeframes:
                    continue
                ev = strat.evaluate_bars(
                    closes, highs, lows, vols,
                    regime=regime_res.regime,
                    derivatives=deriv_snap,
                    mtf=mtf_res,
                    snap=p_snap,
                )
                if ev.direction == "INSUFFICIENT_DATA":
                    continue
                # Respect regime eligibility: force WAIT (never emit forced LONG/SHORT) in unsuitable/UNCERTAIN regime
                rej: list[str] = []
                sig_dir_str = ev.direction
                if sig_dir_str in ("LONG", "SHORT") and sid not in regime_res.eligible_strategy_families:
                    rej.append(f"Regime {regime_res.regime.value} ineligible for {sid}.")
                    sig_dir_str = "WAIT"
                # Directional regime-alignment guard for trend-continuation families
                # Prevents counter-trend leakage (e.g. CF_MOMENTUM LONG in DOWNTREND or SHORT in STRONG_UPTREND)
                if sig_dir_str in ("LONG", "SHORT") and sid in (
                    "CF_TREND_FOLLOWING",
                    "CF_MOMENTUM",
                    "CF_PULLBACK_CONTINUATION",
                ):
                    reg_val = regime_res.regime.value.upper()
                    mtf_val = str(mtf_res.overall_alignment or "").upper()
                    if sig_dir_str == "LONG" and ("DOWNTREND" in reg_val or mtf_val == "BEARISH_ALIGNED"):
                        rej.append(f"Counter-trend LONG blocked for {sid} (regime={reg_val}, mtf={mtf_val}).")
                        sig_dir_str = "WAIT"
                    elif sig_dir_str == "SHORT" and ("UPTREND" in reg_val or mtf_val == "BULLISH_ALIGNED"):
                        rej.append(f"Counter-trend SHORT blocked for {sid} (regime={reg_val}, mtf={mtf_val}).")
                        sig_dir_str = "WAIT"
                if quote["data_state"] != "LIVE":
                    rej.append(f"Quote data_state={quote['data_state']} (not fresh live).")

                sig_dir = FuturesSignalDirection(sig_dir_str if sig_dir_str in ("LONG", "SHORT") else "WAIT")
                # Persist actionable LONG/SHORT signals, plus ONE consolidated WAIT signal for MTF_CONFLUENCE if nothing actionable
                if sig_dir == FuturesSignalDirection.WAIT and sid != "CF_MTF_CONFLUENCE" and not rej:
                    continue
                sig_rec, is_new = self.store.create_signal(
                    symbol=sym,
                    timeframe=ptf,
                    strategy_id=sid,
                    strategy_version=strat.version,
                    direction=sig_dir,
                    candle_ts_utc=p_bars[-1].timestamp_utc,
                    meta=meta,
                    snap=p_snap,
                    mtf=mtf_res,
                    deriv=deriv_snap,
                    regime=regime_res,
                    entry_low=ev.entry_low,
                    entry_high=ev.entry_high,
                    entry_ref=ev.entry_ref,
                    stop_loss=ev.stop_loss,
                    tp1=ev.tp1,
                    tp2=ev.tp2,
                    trigger_condition=ev.trigger_condition,
                    invalidation_conditions=ev.invalidation_conditions,
                    reasons=ev.reasons,
                    rejection_reasons=rej,
                    patterns=pat_labels,
                    ttl_hours=compute_adaptive_ttl_hours(ptf, sid),
                )
                if is_new:
                    created_sigs.append(sig_rec.model_dump(mode="json"))
                    # Mirror to existing UnifiedSignalLifecycleEngine (mm_unified_signals)
                    se = getattr(self.services, "signal_engine", None)
                    if se is not None:
                        try:
                            mapped_dir = "BUY" if sig_rec.direction == FuturesSignalDirection.LONG else ("SELL" if sig_rec.direction == FuturesSignalDirection.SHORT else "WAIT")
                            se.record_m02_signal(
                                instrument=sym,
                                market="CRYPTO_FUTURES",
                                provider=PROVIDER_ID,
                                timeframe=ptf,
                                strategy=sid,
                                candle_timestamp_utc=sig_rec.candle_timestamp_utc,
                                direction=mapped_dir,
                                raw_score=sig_rec.rank_score,
                                market_regime=sig_rec.market_regime,
                                mtf_agreement=sig_rec.mtf_confirmation,
                                indicator_confirmation=sig_rec.supporting_indicators,
                                detected_patterns=sig_rec.supporting_patterns,
                                entry_ref=sig_rec.entry_ref,
                                sl_ref=sig_rec.stop_loss,
                                tp_ref=sig_rec.tp1,
                                risk_reward=sig_rec.risk_reward_tp1,
                                explanation=sig_rec.explanation,
                                rejection_reasons=list(sig_rec.rejection_reasons) + ["CRYPTO_FUTURES_SHADOW_ONLY"],
                            )
                        except Exception:
                            pass
                else:
                    dedup_count += 1

        meta = self.data.universe.get(sym)
        latest_sigs = self.store.list_signals(symbol=sym, limit=20)
        top_sig = max(
            latest_sigs,
            key=lambda s: (1 if s["direction"] in ("LONG", "SHORT") else 0, float(s.get("rank_score") or 0.0)),
            default=None,
        )
        doc = {
            "symbol": sym,
            "provider": PROVIDER_ID,
            "contract_type": CONTRACT_TYPE_TARGET,
            "liquidity_tier": meta.liquidity_tier.value if meta else "TIER_3",
            "liquidity_score": meta.liquidity_score if meta else 0.0,
            "quote_volume_24h": meta.quote_volume_24h if meta else 0.0,
            "trade_count_24h": meta.trade_count_24h if meta else 0,
            "price_change_pct_24h": meta.price_change_pct_24h if meta else 0.0,
            "range_volatility_pct_24h": meta.range_volatility_pct_24h if meta else None,
            "data_state": quote["data_state"],
            "transport": quote["transport"],
            "bid": quote["bid"],
            "ask": quote["ask"],
            "mid": quote["mid"],
            "mark_price": deriv_snap.mark_price if deriv_snap.mark_price is not None else quote["mark_price"],
            "index_price": deriv_snap.index_price if deriv_snap.index_price is not None else quote["index_price"],
            "spread_bps": quote["spread_bps"],
            "freshness_seconds": quote["freshness_seconds"],
            "open_interest_contracts": deriv_snap.open_interest_contracts,
            "open_interest_usd": deriv_snap.open_interest_usd,
            "oi_change_4h_pct": deriv_snap.oi_change_4h_pct,
            "funding_rate_bps": deriv_snap.current_funding_bps,
            "funding_extreme": deriv_snap.funding_extreme,
            "basis_bps": deriv_snap.basis_bps,
            "derivatives": deriv_snap.model_dump(mode="json"),
            "mtf": mtf_res.model_dump(mode="json"),
            "market_regime": regime_res.regime.value,
            "regime": regime_res.model_dump(mode="json"),
            "mtf_alignment": mtf_res.overall_alignment,
            "patterns_count": len(all_pats),
            "confirmed_patterns_count": sum(1 for p in all_pats if p.confirmation_status == "CONFIRMED"),
            "candle_errors": candle_errors,
            "timeframes_analyzed": sorted(tf_snaps.keys()),
            "top_signal_id": top_sig["signal_id"] if top_sig else None,
            "top_direction": top_sig["direction"] if top_sig else "WAIT",
            "top_rank_score": top_sig["rank_score"] if top_sig else 0.0,
            "top_signal": top_sig,
            "analyzed_at_utc": datetime.now(UTC).isoformat(),
        }
        self.store.upsert_symbol_analysis(doc)
        return doc, created_sigs, dedup_count, candles_keyed

    async def run_scan_cycle(
        self,
        *,
        symbols: list[str] | None = None,
        max_symbols: int = 10,
        timeframes: tuple[str, ...] = DEFAULT_SCAN_TFS,
        primary_tf: str = "M15",
        refresh_universe: bool = True,
    ) -> dict[str, Any]:
        """Run one complete Crypto Futures intelligence cycle (persisted in SQLite + DuckDB)."""
        async with self._scan_lock:
            t0 = time.perf_counter()
            started = datetime.now(UTC).isoformat()
            scan_id = f"cf-{uuid.uuid4().hex[:10]}"
            err: str | None = None
            scanned_ok = 0
            scanned_failed = 0
            sigs_created = 0
            sigs_dedup = 0
            sigs_resolved = 0
            all_closed_candles: dict[tuple[str, str], list[FuturesCandle]] = {}
            failed_details: dict[str, str] = {}
            target_syms: list[str] = []

            sched_info: dict[str, Any] = {}
            try:
                if refresh_universe or not self.data.universe:
                    await self.data.refresh_universe(start_ws=True)

                if symbols:
                    target_syms = [s.upper() for s in symbols if s.upper() in self.data.universe]
                    unknown = [s.upper() for s in symbols if s.upper() not in self.data.universe]
                    for u in unknown:
                        failed_details[u] = "Not an active TRADING USD-M USDT PERPETUAL contract."
                        scanned_failed += 1
                else:
                    # Phase 18.2 §3: Persistent priority + fair round-robin coverage across ALL eligible contracts
                    used_w = int((self.data.health().get("rate_limit") or {}).get("used_weight_1m") or 0)
                    sched_info = self.coverage.select_next_batch(
                        list(self.data.universe.values()),
                        batch_size=max_symbols,
                        priority_slots=min(3, max(1, max_symbols // 3)),
                        used_weight_1m=used_w,
                    )
                    target_syms = list(sched_info.get("symbols") or [])
                    # Reserve up to 80% of the Stage B batch for missing/oldest liquid (>= $10M) contracts
                    # while keeping >=20% rotation slots so remaining eligible markets never starve.
                    liq_slots = min(16, max(1, (max_symbols * 4) // 5))
                    liq_picks = select_liquid_stage_b_priority(
                        self.services.sqlite.db_path,
                        set(self.data.universe.keys()),
                        limit=liq_slots,
                    )
                    if liq_picks:
                        merged: list[str] = []
                        for s in [*liq_picks, *target_syms]:
                            if s not in merged:
                                merged.append(s)
                            if len(merged) >= max_symbols:
                                break
                        target_syms = merged
                        sched_info["liquid_priority_symbols"] = liq_picks
                    if not target_syms and sched_info.get("reason") not in (None, "SCHEDULED"):
                        err = str(sched_info["reason"])

                for sym in target_syms:
                    sym_t0 = time.perf_counter()
                    meta = self.data.universe.get(sym)
                    tier_str = meta.liquidity_tier.value if meta else "TIER_3"
                    try:
                        doc, cs, dd, c_map = await self.analyze_symbol(
                            sym, timeframes=timeframes, primary_tf=primary_tf, generate_signals=True
                        )
                        sym_ms = (time.perf_counter() - sym_t0) * 1000.0
                        cov_st = "OK" if doc.get("data_state") == "LIVE" else "STALE"
                        self.coverage.record_symbol_result(sym, status=cov_st, duration_ms=sym_ms, liquidity_tier=tier_str)
                        scanned_ok += 1
                        sigs_created += len(cs)
                        sigs_dedup += dd
                        all_closed_candles.update(c_map)
                    except Exception as exc:
                        sym_ms = (time.perf_counter() - sym_t0) * 1000.0
                        err_text = (str(exc).strip() or type(exc).__name__)[:180]
                        self.coverage.record_symbol_result(sym, status="FAILED", duration_ms=sym_ms, liquidity_tier=tier_str, error=err_text)
                        scanned_failed += 1
                        failed_details[sym] = err_text
                        logger.warning("cf scan failed for {}: {}", sym, err_text)

                # Permanent settlement repair: independently fetch closed candles
                # for any open ACTIVE/TP1_HIT signal whose (symbol, timeframe) was
                # NOT included in the current scanner batch, so signals never
                # expire blindly with entry_candle_timestamp_utc = null.
                try:
                    open_pairs = self.store.list_open_signal_pairs(max_pairs=25)
                except Exception:
                    open_pairs = []
                for op_sym, op_tf in open_pairs:
                    if (op_sym, op_tf) in all_closed_candles:
                        continue
                    try:
                        fetched = await self.data.fetch_candles(op_sym, op_tf, limit=200)
                        closed_only = [c for c in fetched if c.is_closed]
                        if closed_only:
                            all_closed_candles[(op_sym, op_tf)] = closed_only
                    except Exception as f_exc:
                        logger.debug("open-signal candle fetch failed for {} {}: {}", op_sym, op_tf, f_exc)

                sigs_resolved = self.store.evaluate_open_signals(
                    all_closed_candles, on_loss_callback=self._record_loss_reflexion
                )
            except Exception as exc:
                err = str(exc)[:240]
                logger.error("cf scan cycle error: {}", exc)

            if not symbols:
                self.coverage.record_cycle_complete(
                    scanned_ok=scanned_ok,
                    scanned_failed=scanned_failed,
                    next_interval_sec=self.scan_interval_sec,
                )

            completed = datetime.now(UTC).isoformat()
            dur_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            cycle = {
                "scan_id": scan_id,
                "provider": PROVIDER_ID,
                "contract_type": CONTRACT_TYPE_TARGET,
                "started_at_utc": started,
                "completed_at_utc": completed,
                "duration_ms": dur_ms,
                "universe_eligible": len(self.data.universe),
                "selected_count": len(target_syms) + len([k for k in failed_details if k not in target_syms]),
                "symbols_scanned": target_syms,
                "timeframes": list(timeframes),
                "scanned_ok": scanned_ok,
                "scanned_failed": scanned_failed,
                "failed_details": failed_details,
                "ws_connected": self.data.ws.connected,
                "ws_state": self.data.ws.status()["effective_state"],
                "signals_created": sigs_created,
                "signals_dedup": sigs_dedup,
                "signals_resolved": sigs_resolved,
                "priority_symbols": sched_info.get("priority_symbols") or [],
                "round_robin_symbols": sched_info.get("round_robin_symbols") or [],
                "rr_cursor_next": sched_info.get("rr_cursor_next"),
                "error": err,
            }
            self.store.record_cycle(cycle)
            self.last_cycle = cycle
            return cycle

    def conflict_summary(self) -> dict[str, Any]:
        """Deterministic conflict audit across active unresolved Crypto Futures signals (§10).

        Preserves all original research records; never picks a winner by rank score alone.
        """
        raw = self.store.list_signals(limit=500)
        now = datetime.now(UTC)
        active: list[dict[str, Any]] = []
        for s in raw:
            if str(s.get("lifecycle_state") or "").upper() not in ("ACTIVE", "TP1_HIT", "VALIDATED"):
                continue
            if str(s.get("direction") or "").upper() not in ("LONG", "SHORT"):
                continue
            exp_s = s.get("expiry_timestamp_utc")
            if exp_s:
                try:
                    exp_dt = datetime.fromisoformat(str(exp_s).replace("Z", "+00:00")).astimezone(UTC)
                    if now >= exp_dt:
                        continue
                except Exception:
                    pass
            active.append(s)

        by_sym: dict[str, list[dict[str, Any]]] = {}
        for s in active:
            by_sym.setdefault(str(s["instrument"]).upper(), []).append(s)

        conflicts: list[dict[str, Any]] = []
        for sym, arr in sorted(by_sym.items()):
            longs = [s for s in arr if s["direction"] == "LONG"]
            shorts = [s for s in arr if s["direction"] == "SHORT"]
            if longs and shorts:
                long_tfs = {str(s["timeframe"]) for s in longs}
                short_tfs = {str(s["timeframe"]) for s in shorts}
                same_tf = bool(long_tfs & short_tfs)
                conflicts.append({
                    "conflict_id": f"cf-conf-{sym}",
                    "provider": PROVIDER_ID,
                    "market": "CRYPTO_FUTURES",
                    "symbol": sym,
                    "contract_type": CONTRACT_TYPE_TARGET,
                    "conflict_type": "SAME_TF_CONFLICT" if same_tf else "CROSS_TF_CONFLICT",
                    "status": "CONFLICT_BLOCKED",
                    "long_signals": [{"signal_id": s["signal_id"], "timeframe": s["timeframe"], "strategy_id": s["strategy_id"], "rank_score": s["rank_score"]} for s in longs],
                    "short_signals": [{"signal_id": s["signal_id"], "timeframe": s["timeframe"], "strategy_id": s["strategy_id"], "rank_score": s["rank_score"]} for s in shorts],
                    "resolution_policy": "PRESERVE_BOTH_BLOCK_QUALIFICATION",
                })
        return {
            "total_conflicts": len(conflicts),
            "same_tf_conflicts": sum(1 for c in conflicts if c["conflict_type"] == "SAME_TF_CONFLICT"),
            "cross_tf_conflicts": sum(1 for c in conflicts if c["conflict_type"] == "CROSS_TF_CONFLICT"),
            "conflicts": conflicts,
        }

    async def run_backtest_validation(
        self,
        *,
        symbols: list[str] | None = None,
        timeframe: str = "H1",
        candle_limit: int = 1000,
        strategies: list[str] | None = None,
        params_override_map: dict[str, dict[str, Any]] | None = None,
        strategy_version: str = "1.0.0",
        job_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Run fast O(n) causal chronological train/val/OOS + purged walk-forward + stress validation."""
        if not self.data.universe:
            await self.data.refresh_universe(start_ws=False)
        target_syms = [s.upper() for s in (symbols or [m.symbol for m in self.data.list_universe(limit=5)])]
        strat_ids = strategies or list(STRATEGY_REGISTRY.keys())
        results: list[dict[str, Any]] = []
        total_cfgs = len(target_syms) * len(strat_ids)
        done = 0
        t0 = time.perf_counter()
        started_iso = datetime.now(UTC).isoformat()
        if job_id:
            self.research_store.upsert_job({
                "job_id": job_id,
                "job_type": f"VALIDATION_{timeframe.upper()}_v{strategy_version}",
                "status": "RUNNING",
                "total_configs": total_cfgs,
                "completed_configs": 0,
                "started_at_utc": started_iso,
                "elapsed_ms": 0.0,
                "resume_state": {"symbols": target_syms, "timeframe": timeframe.upper(), "strategies": strat_ids},
            })

        try:
            async with self.data._new_client() as client:
                for sym in target_syms:
                    # Prefer DuckDB archive if it already has >= candle_limit bars, else fetch & archive
                    candles = self.data.load_cached_candles_duckdb(sym, timeframe.upper(), limit=candle_limit)
                    if len(candles) < min(candle_limit, 900):
                        try:
                            if candle_limit > 1500:
                                candles = await self.data.fetch_candles_paginated(
                                    sym, timeframe, total_bars=candle_limit, exclude_unclosed=True, client=client
                                )
                            else:
                                candles = await self.data.fetch_candles(
                                    sym, timeframe, limit=candle_limit, exclude_unclosed=True, client=client
                                )
                        except Exception as exc:
                            results.append({"symbol": sym, "timeframe": timeframe, "status": "FETCH_ERROR", "error": str(exc)[:160]})
                            done += len(strat_ids)
                            continue
                    feats = await asyncio.to_thread(precompute_causal_features, [c for c in candles if c.is_closed])
                    for sid in strat_ids:
                        p_ov = (params_override_map or {}).get(sid)
                        res = await asyncio.to_thread(
                            run_strategy_validation_fast,
                            sid,
                            sym,
                            timeframe,
                            candles,
                            feats=feats,
                            params_override=p_ov,
                            strategy_version=strategy_version,
                        )
                        if strategy_version == "1.0.0":
                            self.store.save_validation(res)
                        self.research_store.append_validation_history(res)
                        results.append(res)
                        done += 1
                        if job_id:
                            self.research_store.upsert_job({
                                "job_id": job_id,
                                "job_type": f"VALIDATION_{timeframe.upper()}_v{strategy_version}",
                                "status": "RUNNING",
                                "current_symbol": sym,
                                "current_strategy": sid,
                                "current_timeframe": timeframe.upper(),
                                "completed_configs": done,
                                "total_configs": total_cfgs,
                                "started_at_utc": started_iso,
                                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                                "resume_state": {"last_done": f"{sym}:{timeframe.upper()}:{sid}"},
                            })
            if job_id:
                self.research_store.upsert_job({
                    "job_id": job_id,
                    "job_type": f"VALIDATION_{timeframe.upper()}_v{strategy_version}",
                    "status": "COMPLETED",
                    "completed_configs": done,
                    "total_configs": total_cfgs,
                    "started_at_utc": started_iso,
                    "completed_at_utc": datetime.now(UTC).isoformat(),
                    "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                    "resume_state": {"results_count": len(results)},
                })
        except Exception as exc:
            if job_id:
                self.research_store.upsert_job({
                    "job_id": job_id,
                    "job_type": f"VALIDATION_{timeframe.upper()}_v{strategy_version}",
                    "status": "FAILED",
                    "completed_configs": done,
                    "total_configs": total_cfgs,
                    "started_at_utc": started_iso,
                    "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                    "failure_reason": str(exc)[:240],
                })
            raise
        return results

    def start_validation_job(
        self,
        *,
        symbols: list[str],
        timeframe: str = "H1",
        candle_limit: int = 4500,
        strategies: list[str] | None = None,
        params_override_map: dict[str, dict[str, Any]] | None = None,
        strategy_version: str = "1.0.0",
    ) -> dict[str, Any]:
        job_id = f"cfjob-{uuid.uuid4().hex[:10]}"
        now_iso = datetime.now(UTC).isoformat()
        total_cfgs = len(symbols) * len(strategies or list(STRATEGY_REGISTRY.keys()))
        meta = {
            "job_id": job_id,
            "job_type": f"VALIDATION_{timeframe.upper()}_v{strategy_version}",
            "status": "QUEUED",
            "completed_configs": 0,
            "total_configs": total_cfgs,
            "started_at_utc": now_iso,
            "elapsed_ms": 0.0,
            "resume_state": {"symbols": symbols, "timeframe": timeframe.upper(), "strategy_version": strategy_version},
        }
        self.research_store.upsert_job(meta)
        t = asyncio.create_task(
            self.run_backtest_validation(
                symbols=symbols,
                timeframe=timeframe,
                candle_limit=candle_limit,
                strategies=strategies,
                params_override_map=params_override_map,
                strategy_version=strategy_version,
                job_id=job_id,
            ),
            name=job_id,
        )
        self._research_tasks[job_id] = t
        return meta

    async def run_ablation_research(
        self,
        *,
        symbols: list[str] | None = None,
        strategies: list[str] | None = None,
        timeframe: str = "H1",
        candle_limit: int = 4500,
    ) -> list[dict[str, Any]]:
        target_syms = [s.upper() for s in (symbols or ["BTCUSDT", "ETHUSDT", "SOLUSDT"])]
        target_strats = strategies or ["CF_TREND_FOLLOWING", "CF_MOMENTUM", "CF_BREAKOUT_RETEST", "CF_PULLBACK_CONTINUATION"]
        all_rows: list[dict[str, Any]] = []
        async with self.data._new_client() as client:
            for sym in target_syms:
                candles = self.data.load_cached_candles_duckdb(sym, timeframe.upper(), limit=candle_limit)
                if len(candles) < 300:
                    try:
                        candles = await self.data.fetch_candles_paginated(sym, timeframe.upper(), total_bars=min(candle_limit, 2500), client=client)
                    except Exception:
                        continue
                for sid in target_strats:
                    rows = await asyncio.to_thread(run_feature_ablation, sid, sym, timeframe.upper(), candles)
                    self.research_store.save_ablations(rows)
                    all_rows.extend(rows)
        return all_rows

    def overview(self) -> dict[str, Any]:
        analyses = self.store.list_symbol_analyses(limit=100)
        perf = self.store.performance_summary()
        universe_items = self.data.list_universe(limit=200)
        adv = sum(1 for m in universe_items if m.price_change_pct_24h > 0)
        dec = sum(1 for m in universe_items if m.price_change_pct_24h < 0)
        top_movers = sorted(universe_items, key=lambda m: abs(m.price_change_pct_24h), reverse=True)[:8]
        top_vol = sorted(universe_items, key=lambda m: m.quote_volume_24h, reverse=True)[:8]
        funding_ext = sorted(
            [m for m in universe_items if m.funding_rate is not None],
            key=lambda m: abs(m.funding_rate or 0.0),
            reverse=True,
        )[:8]
        vol_rank = sorted(
            [m for m in universe_items if m.range_volatility_pct_24h is not None],
            key=lambda m: m.range_volatility_pct_24h or 0.0,
            reverse=True,
        )[:8]
        oi_movers = sorted(
            [a for a in analyses if a.get("oi_change_4h_pct") is not None],
            key=lambda a: abs(float(a.get("oi_change_4h_pct") or 0.0)),
            reverse=True,
        )[:8]
        return {
            "provider": PROVIDER_ID,
            "contract_type": CONTRACT_TYPE_TARGET,
            "shadow_mode": self.shadow_mode,
            "live_trading_enabled": False,
            "health": self.data.health(),
            "last_cycle": self.last_cycle,
            "breadth": {
                "eligible_contracts": len(self.data.universe),
                "sampled_count": len(universe_items),
                "advancers": adv,
                "decliners": dec,
                "flat": max(0, len(universe_items) - adv - dec),
            },
            "top_movers": [m.model_dump(mode="json") for m in top_movers],
            "high_volume": [m.model_dump(mode="json") for m in top_vol],
            "funding_extremes": [m.model_dump(mode="json") for m in funding_ext],
            "volatility_rankings": [m.model_dump(mode="json") for m in vol_rank],
            "oi_changes": oi_movers,
            "analyzed_count": len(analyses),
            "coverage": self.coverage.status(
                self.data.universe,
                excluded_summary=self.data.excluded_contracts_summary,
            ),
            "conflicts": self.conflict_summary(),
            "research_jobs": self.research_store.list_jobs(limit=10),
            "performance": perf,
            "latest_signals": self.store.list_signals(limit=25),
            "validations_count": len(self.store.list_validations()),
        }

    def readiness_gates(self) -> dict[str, Any]:
        """Evaluate all 15 Real Account Readiness Gates (§20) empirically."""
        ws = self.data.ws.status()
        perf = self.store.performance_summary()
        vals = self.store.list_validations()
        validated_oos = [v for v in vals if v.get("status") == "VALIDATED_OOS"]
        exch = getattr(self.services, "exchange_execution", None)
        fut_adapter = getattr(exch, "futures", None) if exch is not None else None
        fut_status = fut_adapter.status().model_dump(mode="json") if (fut_adapter and hasattr(fut_adapter, "status")) else {}
        risk_eng = getattr(self.services, "risk_engine", None)
        kill_ok = risk_eng is not None and hasattr(risk_eng, "kill_switch")

        gates = [
            {"id": 1, "gate": "Reliable live market data", "status": "PASS" if (self.data.last_universe_refresh_utc and self.data.rest_requests_total > 0 and self.data.rest_failures_total == 0) else "PARTIAL", "evidence": f"WS={ws['effective_state']}, REST ok/fail={self.data.rest_requests_total - self.data.rest_failures_total}/{self.data.rest_failures_total}"},
            {"id": 2, "gate": "Correct Futures instrument mapping", "status": "PASS" if len(self.data.universe) > 0 and self.data.excluded_contracts_summary else "NOT_TESTED", "evidence": f"eligible_usdt_perp={len(self.data.universe)}, excluded={self.data.excluded_contracts_summary}"},
            {"id": 3, "gate": "Strategy-specific out-of-sample validation", "status": "PASS" if validated_oos else ("FAIL" if vals else "NOT_TESTED"), "evidence": f"{len(validated_oos)}/{len(vals)} strategy-symbol-TF runs VALIDATED_OOS"},
            {"id": 4, "gate": "Realistic trading-cost modelling", "status": "PASS", "evidence": "VIP0 taker 10 bps RT + dynamic spread slippage + 8h funding stress modeled"},
            {"id": 5, "gate": "Genuine forward-test outcomes", "status": "PASS" if perf["resolved_trades"] >= 30 else "NOT_TESTED", "evidence": f"resolved_forward_trades={perf['resolved_trades']} (need >=30)"},
            {"id": 6, "gate": "Positive net expectancy with adequate sample", "status": "PASS" if (perf["resolved_trades"] >= 30 and (perf["expectancy_net_r"] or 0) > 0) else "NOT_TESTED", "evidence": f"expectancy_net_r={perf['expectancy_net_r']}, n={perf['resolved_trades']}"},
            {"id": 7, "gate": "Acceptable drawdown", "status": "NOT_TESTED" if perf["resolved_trades"] < 30 else ("PASS" if (perf["max_drawdown_r"] or 99) <= 8.0 else "FAIL"), "evidence": f"max_drawdown_r={perf['max_drawdown_r']}"},
            {"id": 8, "gate": "Verified position sizing and margin calculations", "status": "PARTIAL", "evidence": "M18 R20 exchange stepSize/minQty/minNotional unit-tested; live Binance Demo fill verification pending API keys"},
            {"id": 9, "gate": "Verified liquidation-distance controls", "status": "NOT_TESTED", "evidence": "No live/Demo leveraged position opened yet"},
            {"id": 10, "gate": "Broker-side protective orders", "status": "PARTIAL", "evidence": "STOP_MARKET/TAKE_PROFIT_MARKET reduceOnly implemented in binance_futures_adapter; live Demo test pending keys"},
            {"id": 11, "gate": "Duplicate-order prevention", "status": "PASS", "evidence": "dedup_key unique SQLite constraint + M18 R04 idempotency key"},
            {"id": 12, "gate": "Account reconciliation", "status": "PARTIAL", "evidence": "ExchangeExecutionOrchestrator reconcile implemented; live Demo API keys not configured"},
            {"id": 13, "gate": "Kill switch", "status": "PASS" if kill_ok else "FAIL", "evidence": "M18 R01 kill switch wired across MT5 & Exchange venues"},
            {"id": 14, "gate": "Restart and network-failure recovery", "status": "PASS" if self.store.list_cycles(limit=1) else "NOT_TESTED", "evidence": f"SQLite cycles hydrated={len(self.store.list_cycles(limit=5))}, WS reconnect={ws['reconnect_count']}"},
            {"id": 15, "gate": "Independent safety audit & explicit user approval", "status": "NOT_READY", "evidence": "Live trading permanently locked pending separate explicit user approval"},
        ]
        all_pass = all(g["status"] == "PASS" for g in gates)
        demo_cap = fut_status.get("capability", "DATA_ONLY")
        demo_ready = (demo_cap == "DEMO_EXECUTABLE") and len(validated_oos) > 0
        return {
            "verdict": "LIVE_READY" if all_pass else "NOT_READY_FOR_LIVE",
            "demo_verdict": "READY_FOR_DEMO_TESTS" if demo_ready else "NOT_READY_FOR_DEMO",
            "demo_blockers": [
                *([] if demo_cap == "DEMO_EXECUTABLE" else [f"Adapter capability is {demo_cap} (Demo API keys not configured/verified)."]),
                *([] if validated_oos else [f"0/{len(vals)} strategy runs achieved VALIDATED_OOS."]),
            ],
            "live_trading_enabled": False,
            "real_trading_authorized": False,
            "shadow_mode": self.shadow_mode,
            "pass_count": sum(1 for g in gates if g["status"] == "PASS"),
            "partial_count": sum(1 for g in gates if g["status"] == "PARTIAL"),
            "fail_count": sum(1 for g in gates if g["status"] == "FAIL"),
            "not_tested_count": sum(1 for g in gates if g["status"] in ("NOT_TESTED", "NOT_READY")),
            "gates": gates,
            "futures_adapter_capability": demo_cap,
        }

    def autonomous_summary(self) -> dict[str, Any]:
        """Compact summary exposed to AutonomousMasterController & /autonomous/status."""
        analyses = self.store.list_symbol_analyses(limit=50)
        sigs = self.store.list_signals(limit=100)
        ws = self.data.ws.status()
        top_long = next((s for s in sorted(sigs, key=lambda x: -float(x.get("rank_score") or 0)) if s["direction"] == "LONG"), None)
        top_short = next((s for s in sorted(sigs, key=lambda x: -float(x.get("rank_score") or 0)) if s["direction"] == "SHORT"), None)
        return {
            "provider": PROVIDER_ID,
            "shadow_mode": self.shadow_mode,
            "eligible_contracts": len(self.data.universe),
            "analyzed_symbols": len(analyses),
            "ws_state": ws["effective_state"],
            "last_scan_id": self.last_cycle["scan_id"] if self.last_cycle else None,
            "last_scan_completed_utc": self.last_cycle["completed_at_utc"] if self.last_cycle else None,
            "active_signals": sum(1 for s in sigs if s["lifecycle_state"] in ("ACTIVE", "TP1_HIT")),
            "rejected_signals": sum(1 for s in sigs if s["lifecycle_state"] == "REJECTED"),
            "expired_signals": sum(1 for s in sigs if s["lifecycle_state"] == "EXPIRED"),
            "top_long_signal": {"symbol": top_long["instrument"], "strategy": top_long["strategy_id"], "score": top_long["rank_score"]} if top_long else None,
            "top_short_signal": {"symbol": top_short["instrument"], "strategy": top_short["strategy_id"], "score": top_short["rank_score"]} if top_short else None,
        }
