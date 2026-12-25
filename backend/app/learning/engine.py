"""M21 Self-Learning Engine — Post-Trade Evaluation, Drift & Champion/Challenger."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from loguru import logger
from scipy.stats import ks_2samp

from app.learning.evolution import run_optuna_evolution_sync
from app.learning.models import (
    DriftReport,
    LearningEventRecord,
    ModelCandidateRecord,
    ModelRoleStatus,
    OptimizationJobRecord,
    PostTradeEvaluation,
    RegisterCandidatePayload,
    RollbackRecord,
    StrategyIntelligenceProfile,
    TradeIntelligenceRecord,
)
from app.learning.online_ml import (
    LocalMLflowTracker,
    RiverOnlineLearner,
    evaluate_distribution_drift,
    evaluate_evidently_drift,
)
from app.learning.shadow_tracker import ShadowOpportunityTracker
from app.paper_trading.engine import PaperTradingEngine
from app.persistence.sqlite_store import SQLiteStore


class SelfLearningEngine:
    """Evaluates closed trades, detects drift, and enforces human-gated Champion/Challenger."""

    def __init__(
        self,
        paper_engine: PaperTradingEngine,
        sqlite_store: SQLiteStore,
    ) -> None:
        self.paper = paper_engine
        self.sqlite = sqlite_store
        self.evaluations: list[PostTradeEvaluation] = []
        self.candidates: dict[str, ModelCandidateRecord] = {}
        self.champion_history: list[str] = []
        self.rollbacks: list[RollbackRecord] = []
        self.last_drift: DriftReport | None = None
        self.last_feature_drift: dict[str, Any] | None = None
        self.execution: Any = None
        self.chart_ta: Any = None
        self._started = False

        # Autonomous M21 state (strictly decoupled from MT5 trading / open positions)
        self.learning_paused: bool = False
        self.optimization_paused: bool = False
        self.monitoring_active: bool = True
        self.last_learning_update_utc: str | None = None
        self.last_training_utc: str | None = None

        self.river_learner = RiverOnlineLearner()
        self.mlflow_tracker = LocalMLflowTracker()
        self.shadow_tracker = ShadowOpportunityTracker(sqlite_store)
        self.trade_intelligence: list[TradeIntelligenceRecord] = []
        self.learning_events: list[LearningEventRecord] = []
        self.optimization_jobs: dict[str, OptimizationJobRecord] = {}
        self._opt_tasks: dict[str, asyncio.Task[None]] = {}
        self._ensure_m21_extended_tables()

    def _ensure_m21_extended_tables(self) -> None:
        if self.sqlite is None:
            return
        try:
            with self.sqlite.transaction() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS m21_learning_events (
                        event_id TEXT PRIMARY KEY,
                        event_type TEXT NOT NULL,
                        symbol TEXT,
                        strategy_id TEXT,
                        timestamp_utc TEXT NOT NULL,
                        payload_json TEXT NOT NULL
                    );
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS m21_trade_intelligence (
                        trade_id TEXT PRIMARY KEY,
                        strategy_id TEXT NOT NULL,
                        symbol TEXT NOT NULL,
                        outcome TEXT NOT NULL,
                        closed_at_utc TEXT NOT NULL,
                        payload_json TEXT NOT NULL
                    );
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS m21_optimization_jobs (
                        job_id TEXT PRIMARY KEY,
                        strategy_id TEXT NOT NULL,
                        status TEXT NOT NULL,
                        updated_at_utc TEXT NOT NULL,
                        payload_json TEXT NOT NULL
                    );
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS m21_drift_reports (
                        drift_id TEXT PRIMARY KEY,
                        drift_detected INTEGER NOT NULL,
                        library TEXT NOT NULL,
                        checked_at_utc TEXT NOT NULL,
                        payload_json TEXT NOT NULL
                    );
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS m21_entry_snapshots (
                        snapshot_key TEXT PRIMARY KEY,
                        position_ticket INTEGER,
                        symbol TEXT NOT NULL,
                        strategy_id TEXT NOT NULL,
                        captured_at_utc TEXT NOT NULL,
                        payload_json TEXT NOT NULL
                    );
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS m21_mistake_lessons (
                        lesson_id TEXT PRIMARY KEY,
                        trade_id TEXT UNIQUE NOT NULL,
                        symbol TEXT NOT NULL,
                        strategy_id TEXT NOT NULL,
                        category TEXT NOT NULL,
                        avoidable INTEGER NOT NULL,
                        net_pnl REAL NOT NULL,
                        lesson_text TEXT NOT NULL,
                        created_at_utc TEXT NOT NULL,
                        payload_json TEXT NOT NULL
                    );
                    """
                )
        except Exception as exc:
            logger.warning("M21 extended table setup warning: {}", exc)

    def record_event(
        self,
        *,
        event_type: str,
        message: str,
        symbol: str | None = None,
        strategy_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> LearningEventRecord:
        ev = LearningEventRecord(
            event_id=f"lev_{uuid.uuid4().hex[:10]}",
            event_type=event_type,
            symbol=symbol,
            strategy_id=strategy_id,
            message=message,
            details=details or {},
        )
        self.learning_events.insert(0, ev)
        if len(self.learning_events) > 200:
            self.learning_events = self.learning_events[:200]
        if self.sqlite is not None:
            try:
                with self.sqlite.transaction() as conn:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO m21_learning_events (
                            event_id, event_type, symbol, strategy_id, timestamp_utc, payload_json
                        ) VALUES (?, ?, ?, ?, ?, ?);
                        """,
                        (
                            ev.event_id,
                            ev.event_type,
                            ev.symbol,
                            ev.strategy_id,
                            ev.timestamp_utc,
                            json.dumps(ev.model_dump()),
                        ),
                    )
            except Exception:
                pass
        return ev

    async def start(self) -> None:
        if self._started:
            return
        try:
            for row in self.sqlite.list_m21_candidates(limit=100):
                c = ModelCandidateRecord(**row)
                self.candidates[c.model_id] = c
                if c.role == ModelRoleStatus.CHAMPION and c.model_id not in self.champion_history:
                    self.champion_history.append(c.model_id)
        except Exception as exc:
            logger.warning("M21 SQLite recovery warning: {}", exc)

        # Ensure an initial baseline Champion record exists without overriding strategies
        if not self.candidates:
            champ = ModelCandidateRecord(
                model_id="mdl_champion_baseline",
                model_name="AITS Baseline Ensemble",
                version="1.0.0",
                role=ModelRoleStatus.CHAMPION,
                human_approved=True,
                notes=["Initial baseline Champion registered at Phase 15 startup."],
            )
            self.candidates[champ.model_id] = champ
            self.champion_history.append(champ.model_id)
            self.sqlite.upsert_m21_candidate(champ.model_dump())
        self.evaluate_closed_trades()
        self._started = True
        logger.info("M21 SelfLearningEngine started ({} models)", len(self.candidates))

    async def stop(self) -> None:
        self._started = False

    def evaluate_closed_trades(self) -> list[PostTradeEvaluation]:
        seen_tids = {e.trade_id for e in self.evaluations}
        new_evals: list[PostTradeEvaluation] = []
        for t in self.paper.broker.trades:
            if t.trade_id in seen_tids:
                continue
            outcome = "WIN" if t.net_pnl > 0 else ("LOSS" if t.net_pnl < 0 else "BREAKEVEN")
            ev = PostTradeEvaluation(
                eval_id=f"peval_{uuid.uuid4().hex[:10]}",
                trade_id=t.trade_id,
                strategy_id=t.strategy_id,
                symbol=t.symbol,
                direction=t.direction,
                net_pnl=t.net_pnl,
                outcome=outcome,
                holding_seconds=t.holding_seconds,
            )
            new_evals.append(ev)
            self.evaluations.insert(0, ev)
            seen_tids.add(t.trade_id)

        if self.execution is not None:
            for mt in getattr(self.execution, "trades", []):
                tid = getattr(mt, "trade_id", None)
                if not tid or tid in seen_tids:
                    continue
                pnl_raw = getattr(mt, "realized_pnl", None)
                if pnl_raw is None:
                    pnl_raw = getattr(mt, "net_pnl", 0.0)
                net = float(pnl_raw or 0.0)
                outcome = "WIN" if net > 0 else ("LOSS" if net < 0 else "BREAKEVEN")
                ev = PostTradeEvaluation(
                    eval_id=f"peval_{uuid.uuid4().hex[:10]}",
                    trade_id=tid,
                    strategy_id=str(getattr(mt, "strategy_id", "MT5_DEMO") or "MT5_DEMO"),
                    symbol=str(getattr(mt, "symbol", "UNKNOWN")),
                    direction=str(getattr(mt, "direction", "BUY")),
                    net_pnl=net,
                    outcome=outcome,
                    holding_seconds=int(getattr(mt, "holding_seconds", 0) or 0),
                )
                new_evals.append(ev)
                self.evaluations.insert(0, ev)
                seen_tids.add(tid)

        if len(self.evaluations) > 500:
            self.evaluations = self.evaluations[:500]

        # Feed River online learner & persist TradeIntelligenceRecord strictly for verified completed trades
        if not self.learning_paused:
            known_ti = {r.trade_id for r in self.trade_intelligence}
            for ev in new_evals:
                if ev.trade_id in known_ti:
                    continue
                ti = TradeIntelligenceRecord(
                    trade_id=ev.trade_id,
                    symbol=ev.symbol,
                    strategy_id=ev.strategy_id,
                    direction=ev.direction,
                    net_pnl=ev.net_pnl,
                    holding_seconds=ev.holding_seconds,
                    outcome=ev.outcome,
                    reconciliation_status="RECONCILED" if ev.strategy_id != "UNKNOWN" else "LOCAL_ONLY",
                )
                self.trade_intelligence.insert(0, ti)
                known_ti.add(ev.trade_id)
                learned = self.river_learner.learn_from_closed_trade(ti.model_dump())
                if learned:
                    self.last_learning_update_utc = datetime.now(UTC).isoformat()
                    self.record_event(
                        event_type="TRADE_LEARNED",
                        symbol=ev.symbol,
                        strategy_id=ev.strategy_id,
                        message=f"River learned {ev.outcome} on {ev.symbol} ({ev.strategy_id}, net=${ev.net_pnl:.2f})",
                        details={"trade_id": ev.trade_id, "samples": self.river_learner.samples_learned},
                    )
                if ev.outcome == "LOSS":
                    self.analyze_loss_and_record_lesson(ti)
                if self.sqlite is not None:
                    try:
                        with self.sqlite.transaction() as conn:
                            conn.execute(
                                """
                                INSERT OR IGNORE INTO m21_trade_intelligence (
                                    trade_id, strategy_id, symbol, outcome, closed_at_utc, payload_json
                                ) VALUES (?, ?, ?, ?, ?, ?);
                                """,
                                (ti.trade_id, ti.strategy_id, ti.symbol, ti.outcome, ti.closed_at_utc, json.dumps(ti.model_dump())),
                            )
                    except Exception:
                        pass
        return new_evals

    def check_drift(self, pnls_override: list[float] | None = None) -> DriftReport:
        pnls = (
            pnls_override
            if pnls_override is not None
            else [t.net_pnl for t in reversed(self.paper.broker.trades)]
        )
        if len(pnls) < 10:
            rep = DriftReport(
                drift_id=f"drf_{uuid.uuid4().hex[:8]}",
                drift_detected=False,
                baseline_win_rate=0.0,
                recent_win_rate=0.0,
                ks_statistic=0.0,
                p_value=1.0,
                recommendation="Insufficient trade sample (<10) for statistical drift detection.",
            )
            self.last_drift = rep
            return rep

        mid = len(pnls) // 2
        base = pnls[:mid]
        recent = pnls[mid:]
        stat, pval = ks_2samp(base, recent)
        b_wr = (sum(1 for x in base if x > 0) / len(base)) * 100.0
        r_wr = (sum(1 for x in recent if x > 0) / len(recent)) * 100.0
        drifted = bool(pval < 0.05 and (b_wr - r_wr) > 15.0)
        feat_drift = evaluate_distribution_drift(base, recent, feature_name="trade_net_pnl")
        ref_rows = [
            {
                "net_pnl": float(x),
                "holding_seconds": float(ti.holding_seconds) if i < len(self.trade_intelligence) else 0.0,
                "win_flag": 1.0 if x > 0 else 0.0,
            }
            for i, (x, ti) in enumerate(zip(base, list(reversed(self.trade_intelligence))[: len(base)] + [TradeIntelligenceRecord(trade_id="b", symbol="X", strategy_id="X", direction="BUY")] * len(base)))
        ]
        cur_rows = [
            {
                "net_pnl": float(x),
                "holding_seconds": float(ti.holding_seconds) if i < len(self.trade_intelligence) else 0.0,
                "win_flag": 1.0 if x > 0 else 0.0,
            }
            for i, (x, ti) in enumerate(zip(recent, self.trade_intelligence[: len(recent)] + [TradeIntelligenceRecord(trade_id="c", symbol="X", strategy_id="X", direction="BUY")] * len(recent)))
        ]
        ev_drift = evaluate_evidently_drift(ref_rows, cur_rows)
        feat_drift["evidently"] = ev_drift
        self.last_feature_drift = feat_drift
        if (feat_drift.get("drift_detected") or ev_drift.get("drift_detected")) and not drifted and len(pnls) >= 20:
            drifted = True
        rec = (
            "Significant performance drift detected; human review & "
            "Challenger comparison recommended."
            if drifted
            else "No statistically significant degradation detected."
        )
        rep = DriftReport(
            drift_id=f"drf_{uuid.uuid4().hex[:8]}",
            drift_detected=drifted,
            baseline_win_rate=round(b_wr, 2),
            recent_win_rate=round(r_wr, 2),
            ks_statistic=round(float(stat), 4),
            p_value=round(float(pval), 4),
            recommendation=rec,
        )
        self.last_drift = rep
        if self.sqlite is not None:
            try:
                with self.sqlite.transaction() as conn:
                    conn.execute(
                        "INSERT OR IGNORE INTO m21_drift_reports (drift_id, drift_detected, library, checked_at_utc, payload_json) VALUES (?, ?, ?, ?, ?);",
                        (rep.drift_id, 1 if drifted else 0, str(ev_drift.get("library", "scipy")), rep.checked_at_utc, json.dumps({"report": rep.model_dump(), "evidently": ev_drift})),
                    )
            except Exception:
                pass
        if drifted:
            for c in self.candidates.values():
                if c.role == ModelRoleStatus.CHAMPION:
                    c.drift_detected = True
                    self.sqlite.upsert_m21_candidate(c.model_dump())
            self.record_event(
                event_type="DRIFT_DETECTED",
                message=f"Drift detected ({ev_drift.get('library', 'scipy')}, KS={rep.ks_statistic}, p={rep.p_value}, PSI={feat_drift.get('psi')})",
                details=feat_drift,
            )
        return rep

    def register_challenger(self, payload: RegisterCandidatePayload) -> ModelCandidateRecord:
        cand = ModelCandidateRecord(
            model_id=f"mdl_{uuid.uuid4().hex[:10]}",
            model_name=payload.model_name,
            version=payload.version,
            role=ModelRoleStatus.CHALLENGER,
            oos_expectancy=payload.oos_expectancy,
            oos_sharpe=payload.oos_sharpe,
            max_drawdown_pct=payload.max_drawdown_pct,
            profit_factor=payload.profit_factor,
            sample_trades=payload.sample_trades,
            human_approved=False,
            notes=payload.notes,
        )
        self.candidates[cand.model_id] = cand
        self.sqlite.upsert_m21_candidate(cand.model_dump())
        return cand

    def promote_challenger(
        self, model_id: str, confirm: bool = False, reason: str = "Operator promotion"
    ) -> ModelCandidateRecord:
        if not confirm:
            raise ValueError(
                "Mandatory human approval gate: explicit confirm=True is required "
                "to promote Challenger."
            )
        target = self.candidates.get(model_id)
        if target is None:
            raise ValueError(f"Candidate '{model_id}' not found.")

        for c in self.candidates.values():
            if c.role == ModelRoleStatus.CHAMPION and c.model_id != model_id:
                c.role = ModelRoleStatus.ARCHIVED
                c.updated_at_utc = datetime.now(UTC).isoformat()
                self.sqlite.upsert_m21_candidate(c.model_dump())

        target.role = ModelRoleStatus.CHAMPION
        target.human_approved = True
        target.notes.append(f"Promoted to CHAMPION: {reason}")
        target.updated_at_utc = datetime.now(UTC).isoformat()
        self.champion_history.append(target.model_id)
        self.sqlite.upsert_m21_candidate(target.model_dump())
        return target

    def rollback_champion(
        self, confirm: bool = False, reason: str = "Performance degradation rollback"
    ) -> RollbackRecord:
        if not confirm:
            raise ValueError("Explicit confirm=True is required to execute Champion rollback.")
        if len(self.champion_history) < 2:
            raise ValueError("No previous Champion available to roll back to.")

        cur_id = self.champion_history[-1]
        prev_id = self.champion_history[-2]
        cur = self.candidates.get(cur_id)
        prev = self.candidates.get(prev_id)
        if cur:
            cur.role = ModelRoleStatus.ROLLED_BACK
            cur.updated_at_utc = datetime.now(UTC).isoformat()
            self.sqlite.upsert_m21_candidate(cur.model_dump())
        if prev:
            prev.role = ModelRoleStatus.CHAMPION
            prev.updated_at_utc = datetime.now(UTC).isoformat()
            self.sqlite.upsert_m21_candidate(prev.model_dump())
            self.champion_history.append(prev.model_id)

        rb = RollbackRecord(
            rollback_id=f"rb_{uuid.uuid4().hex[:8]}",
            from_model_id=cur_id,
            to_model_id=prev_id,
            reason=reason,
        )
        self.rollbacks.insert(0, rb)
        return rb

    def get_strategy_profiles(self) -> list[dict[str, Any]]:
        """Build StrategyIntelligenceProfile per strategy, strictly separating actual vs shadow."""
        by_strat_actual: dict[str, list[PostTradeEvaluation]] = {}
        for ev in self.evaluations:
            by_strat_actual.setdefault(ev.strategy_id or "UNKNOWN", []).append(ev)

        shadow_recs = self.shadow_tracker.list_records(limit=300)
        by_strat_shadow: dict[str, list[Any]] = {}
        for sr in shadow_recs:
            by_strat_shadow.setdefault(sr.strategy_id or "UNKNOWN", []).append(sr)

        all_strats = sorted(set(by_strat_actual.keys()) | set(by_strat_shadow.keys()))
        profiles: list[dict[str, Any]] = []
        for sid in all_strats:
            acts = by_strat_actual.get(sid, [])
            shds = [s for s in by_strat_shadow.get(sid, []) if s.hypothetical_outcome in ("WIN", "LOSS")]
            n_act = len(acts)
            wins = [a.net_pnl for a in acts if a.net_pnl > 0]
            losses = [a.net_pnl for a in acts if a.net_pnl < 0]
            be = sum(1 for a in acts if a.net_pnl == 0)
            non_be = len(wins) + len(losses)
            wr = round((len(wins) / n_act) * 100.0, 2) if n_act > 0 else None
            non_be_wr = round((len(wins) / non_be) * 100.0, 2) if non_be > 0 else None
            be_rate = round((be / n_act) * 100.0, 2) if n_act > 0 else None
            exp = round(sum(a.net_pnl for a in acts) / n_act, 2) if n_act > 0 else 0.0
            pos_s = sum(wins)
            neg_s = abs(sum(losses))
            pf = round(pos_s / neg_s, 2) if neg_s > 0 else (round(pos_s, 2) if pos_s > 0 else 0.0)
            avg_w = round(pos_s / len(wins), 2) if wins else 0.0
            avg_l = round(sum(losses) / len(losses), 2) if losses else 0.0

            consec_l = 0
            max_consec_l = 0
            for a in reversed(acts):
                if a.net_pnl < 0:
                    consec_l += 1
                    max_consec_l = max(max_consec_l, consec_l)
                else:
                    consec_l = 0

            shd_wr = (
                round((sum(1 for s in shds if s.hypothetical_outcome == "WIN") / len(shds)) * 100.0, 2)
                if shds
                else None
            )
            ev_q = "RELIABLE" if n_act >= 20 else ("SMALL_SAMPLE" if n_act >= 5 else "INSUFFICIENT_EVIDENCE")
            if n_act == 0:
                status = "SHADOW_ONLY"
            elif n_act < 5:
                status = "INSUFFICIENT_EVIDENCE"
            elif n_act < 10:
                status = "MONITORING"
            elif exp > 0 and pf >= 1.15:
                status = "ACTIVE"
            elif exp < 0:
                status = "DEGRADED"
            else:
                status = "MONITORING"

            profiles.append(
                StrategyIntelligenceProfile(
                    strategy_id=sid,
                    actual_trades=n_act,
                    wins=len(wins),
                    losses=len(losses),
                    breakeven=be,
                    win_rate_pct=wr,
                    non_breakeven_win_rate_pct=non_be_wr,
                    breakeven_rate_pct=be_rate,
                    net_expectancy=exp,
                    profit_factor=pf,
                    avg_win=avg_w,
                    avg_loss=avg_l,
                    consecutive_losses=max_consec_l,
                    shadow_observations=len(by_strat_shadow.get(sid, [])),
                    shadow_win_rate_pct=shd_wr,
                    evidence_quality=ev_q,
                    status=status,
                ).model_dump()
            )
        return profiles

    async def start_optimization_job(
        self,
        *,
        strategy_id: str,
        symbol: str = "EURUSD",
        timeframe: str = "M15",
        total_trials: int = 12,
    ) -> OptimizationJobRecord:
        job = OptimizationJobRecord(
            job_id=f"opt_{uuid.uuid4().hex[:10]}",
            strategy_id=strategy_id,
            symbol=symbol,
            timeframe=timeframe,
            total_trials=max(3, min(total_trials, 50)),
            status="QUEUED",
        )
        self.optimization_jobs[job.job_id] = job

        async def _runner() -> None:
            try:
                candles = (
                    await asyncio.to_thread(self.chart_ta.get_candles, symbol, timeframe, 1200)
                    if self.chart_ta is not None
                    else []
                )
                await asyncio.to_thread(
                    run_optuna_evolution_sync,
                    candles=candles,
                    job=job,
                    mlflow_tracker=self.mlflow_tracker,
                    learning_engine=self,
                    should_stop_fn=lambda: job.status in ("PAUSED", "CANCELLED") or self.optimization_paused,
                )
                self.last_training_utc = datetime.now(UTC).isoformat()
            except Exception as exc:
                job.status = "FAILED"
                job.rejection_reason = str(exc)[:180]
            if self.sqlite is not None:
                try:
                    with self.sqlite.transaction() as conn:
                        conn.execute(
                            """
                            INSERT INTO m21_optimization_jobs (job_id, strategy_id, status, updated_at_utc, payload_json)
                            VALUES (?, ?, ?, ?, ?)
                            ON CONFLICT(job_id) DO UPDATE SET status = excluded.status, updated_at_utc = excluded.updated_at_utc, payload_json = excluded.payload_json;
                            """,
                            (job.job_id, job.strategy_id, job.status, job.updated_at_utc, json.dumps(job.model_dump())),
                        )
                except Exception:
                    pass

        self._opt_tasks[job.job_id] = asyncio.create_task(_runner(), name=f"m21-opt-{job.job_id}")
        return job

    def control_optimization_job(self, job_id: str, action: str) -> OptimizationJobRecord | None:
        job = self.optimization_jobs.get(job_id)
        if job is None:
            return None
        act = action.strip().upper()
        if act == "PAUSE":
            job.status = "PAUSED"
        elif act == "CANCEL":
            job.status = "CANCELLED"
        elif act == "RESUME" and job.status == "PAUSED":
            job.status = "RUNNING"
        job.updated_at_utc = datetime.now(UTC).isoformat()
        return job

    def control_autonomous_ops(self, action: str) -> dict[str, Any]:
        act = action.strip().upper()
        if act == "PAUSE_LEARNING":
            self.learning_paused = True
        elif act == "RESUME_LEARNING":
            self.learning_paused = False
        elif act == "PAUSE_OPTIMIZATION":
            self.optimization_paused = True
        elif act == "RESUME_OPTIMIZATION":
            self.optimization_paused = False
        elif act == "START_MONITORING":
            self.monitoring_active = True
        elif act == "STOP_MONITORING":
            self.monitoring_active = False
        return {
            "learning_paused": self.learning_paused,
            "optimization_paused": self.optimization_paused,
            "monitoring_active": self.monitoring_active,
        }

    def get_river_reconciliation(self) -> dict[str, Any]:
        """Return trade-by-trade River reconciliation, sample accounting, and baseline comparison."""
        records: list[dict[str, Any]] = []
        for ti in self.trade_intelligence:
            status = (
                "SKIPPED_BREAKEVEN"
                if ti.outcome == "BREAKEVEN"
                else ("LEARNED" if ti.trade_id in self.river_learner.learned_trade_ids else "SKIPPED")
            )
            records.append(
                {
                    "trade_id": ti.trade_id,
                    "symbol": ti.symbol,
                    "strategy_id": ti.strategy_id,
                    "direction": ti.direction,
                    "net_pnl": ti.net_pnl,
                    "outcome": ti.outcome,
                    "reconciliation_status": ti.reconciliation_status,
                    "river_status": status,
                    "closed_at_utc": ti.closed_at_utc,
                }
            )
        return {
            "verified_training_trades": len(self.trade_intelligence),
            "metrics": self.river_learner.get_metrics(),
            "trades": records,
        }

    def capture_entry_snapshot(
        self,
        *,
        position_ticket: int | None,
        symbol: str,
        strategy_id: str,
        snapshot: dict[str, Any],
    ) -> str:
        """Persist real entry-time indicators/SMC/order-flow/regime snapshot for future loss analysis."""
        key = f"pos_{position_ticket}" if position_ticket else f"sym_{symbol}_{uuid.uuid4().hex[:8]}"
        now_iso = datetime.now(UTC).isoformat()
        if self.sqlite is not None:
            try:
                with self.sqlite.transaction() as conn:
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO m21_entry_snapshots (
                            snapshot_key, position_ticket, symbol, strategy_id, captured_at_utc, payload_json
                        ) VALUES (?, ?, ?, ?, ?, ?);
                        """,
                        (key, position_ticket, symbol, strategy_id, now_iso, json.dumps(snapshot, default=str)),
                    )
            except Exception:
                pass
        return key

    def analyze_loss_and_record_lesson(self, ti: TradeIntelligenceRecord) -> dict[str, Any] | None:
        """Classify a losing trade into a root-cause mistake category and persist lesson."""
        if ti.outcome != "LOSS":
            return None
        entry_snap: dict[str, Any] = {}
        if self.sqlite is not None:
            try:
                conn = self.sqlite._connect()
                row = conn.execute(
                    "SELECT payload_json FROM m21_entry_snapshots WHERE symbol = ? AND strategy_id = ? ORDER BY captured_at_utc DESC LIMIT 1;",
                    (ti.symbol, ti.strategy_id),
                ).fetchone()
                conn.close()
                if row:
                    entry_snap = json.loads(row["payload_json"])
            except Exception:
                entry_snap = {}

        spread = float(entry_snap.get("spread_points") or ti.entry_spread or 0.0)
        regime = str(entry_snap.get("regime") or ti.entry_regime or "UNKNOWN")
        rr = float(entry_snap.get("risk_reward") or 0.0)
        if spread >= 60.0:
            cat = "HIGH_SPREAD"
            avoidable = True
            lesson = f"High entry spread ({spread:.1f} pts) degraded {ti.symbol} {ti.strategy_id}."
        elif regime in ("UNCERTAIN", "SIDEWAYS", "RANGE_BOUND") and ti.strategy_id.startswith("TF_"):
            cat = "WRONG_MARKET_REGIME"
            avoidable = True
            lesson = f"Trend strategy {ti.strategy_id} traded in {regime} regime on {ti.symbol}."
        elif 0.0 < rr < 1.2:
            cat = "BAD_RISK_REWARD"
            avoidable = True
            lesson = f"Low planned R:R ({rr:.2f}) on {ti.symbol} {ti.strategy_id}."
        elif ti.holding_seconds > 0 and ti.holding_seconds < 180:
            cat = "POOR_STOP_PLACEMENT"
            avoidable = True
            lesson = f"Rapid stop-out ({ti.holding_seconds:.0f}s) on {ti.symbol} {ti.strategy_id}."
        else:
            cat = "STRATEGY_FAILURE"
            avoidable = False
            lesson = f"Normal strategy variance loss (${ti.net_pnl:.2f}) on {ti.symbol} {ti.strategy_id}."

        lid = f"les_{uuid.uuid4().hex[:10]}"
        now_iso = datetime.now(UTC).isoformat()
        payload = {
            "lesson_id": lid,
            "trade_id": ti.trade_id,
            "symbol": ti.symbol,
            "strategy_id": ti.strategy_id,
            "category": cat,
            "avoidable": avoidable,
            "net_pnl": ti.net_pnl,
            "regime": regime,
            "lesson_text": lesson,
            "has_entry_snapshot": bool(entry_snap),
            "created_at_utc": now_iso,
        }
        if self.sqlite is not None:
            try:
                with self.sqlite.transaction() as conn:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO m21_mistake_lessons (
                            lesson_id, trade_id, symbol, strategy_id, category, avoidable,
                            net_pnl, lesson_text, created_at_utc, payload_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            lid,
                            ti.trade_id,
                            ti.symbol,
                            ti.strategy_id,
                            cat,
                            1 if avoidable else 0,
                            ti.net_pnl,
                            lesson,
                            now_iso,
                            json.dumps(payload),
                        ),
                    )
            except Exception:
                pass
        return payload

    def get_loss_lessons_summary(self) -> dict[str, Any]:
        rows: list[dict[str, Any]] = []
        if self.sqlite is not None:
            self._ensure_m21_extended_tables()
            conn = self.sqlite._connect()
            try:
                db_rows = conn.execute(
                    "SELECT payload_json FROM m21_mistake_lessons ORDER BY created_at_utc DESC LIMIT 100;"
                ).fetchall()
                rows = [json.loads(r["payload_json"]) for r in db_rows]
            finally:
                conn.close()
        cats: dict[str, int] = {}
        for r in rows:
            c = str(r.get("category") or "UNKNOWN")
            cats[c] = cats.get(c, 0) + 1
        recurring = [{"category": k, "count": v} for k, v in sorted(cats.items(), key=lambda kv: -kv[1]) if v >= 2]
        avoidable_n = sum(1 for r in rows if r.get("avoidable"))
        return {
            "total_losses_analyzed": len(rows),
            "avoidable_count": avoidable_n,
            "valid_strategy_losses_count": len(rows) - avoidable_n,
            "category_counts": cats,
            "recurring_mistakes": recurring,
            "recent_lessons": rows[:25],
        }

    def overview(self) -> dict[str, Any]:
        champs = [c for c in self.candidates.values() if c.role == ModelRoleStatus.CHAMPION]
        challengers = [c for c in self.candidates.values() if c.role == ModelRoleStatus.CHALLENGER]
        shadow_all = self.shadow_tracker.list_records(limit=200)
        shadow_total = len(shadow_all)
        try:
            conn = self.sqlite._connect()
            try:
                sr = conn.execute("SELECT COUNT(*) FROM m21_shadow_outcomes;").fetchone()
                if sr is not None:
                    shadow_total = max(shadow_total, int(sr[0]))
            finally:
                conn.close()
        except Exception:
            pass
        return {
            "champion": champs[0].model_dump() if champs else None,
            "current_challenger": challengers[0].model_dump() if challengers else None,
            "candidates": [c.model_dump() for c in self.candidates.values()],
            "evaluations_count": len(self.evaluations),
            "verified_training_trades": len(self.trade_intelligence),
            "shadow_observations_count": shadow_total,
            "shadow_observations_loaded": len(shadow_all),
            "river_online": self.river_learner.get_metrics(),
            "last_drift": self.last_drift.model_dump() if self.last_drift else None,
            "last_feature_drift": self.last_feature_drift,
            "rollbacks": [r.model_dump() for r in self.rollbacks[:20]],
            "human_gate_enforced": True,
            "learning_paused": self.learning_paused,
            "optimization_paused": self.optimization_paused,
            "monitoring_active": self.monitoring_active,
            "last_learning_update_utc": self.last_learning_update_utc,
            "last_training_utc": self.last_training_utc,
            "optimization_jobs": [j.model_dump() for j in list(self.optimization_jobs.values())[:20]],
        }
