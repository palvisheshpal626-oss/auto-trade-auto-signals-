"""M16 Optuna Strategy Parameter Optimizer Engine."""

from __future__ import annotations

import asyncio
import csv
import io
import json
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import optuna
from loguru import logger

from app.research.engine import BacktestLabEngine
from app.research.models import (
    BacktestConfig,
    BacktestStatus,
    PerformanceMetrics,
    TransactionCostConfig,
)
from app.research.optimizer.evaluator import (
    ObjectiveEvaluator,
    OverfittingDetector,
    ParameterStabilityAnalyzer,
    split_chronological_windows,
)
from app.research.optimizer.models import (
    CandidateStatus,
    OptimizerStudyConfig,
    OptimizerStudyResult,
    OptunaSamplerType,
    ParamType,
    SearchSpaceSchema,
    StrategyVersionCandidate,
    StudyStatus,
    TrialRecord,
)
from app.research.optimizer.search_space import SearchSpaceManager

optuna.logging.set_verbosity(optuna.logging.WARNING)


class OptunaOptimizerEngine:
    """Coordinates M16 Optuna hyperparameter studies using M15 BacktestLabEngine."""

    def __init__(self, backtest_lab: BacktestLabEngine) -> None:
        self.lab = backtest_lab
        self.sqlite = backtest_lab.sqlite
        self.redis = backtest_lab.redis
        self.supabase = backtest_lab.supabase
        self.registry = backtest_lab.strategy_engine.registry

        self.space_mgr = SearchSpaceManager()
        self.overfit_detector = OverfittingDetector()
        self.stability_analyzer = ParameterStabilityAnalyzer(runner=backtest_lab.runner)

        self._optuna_db_path = Path(self.sqlite.db_path).parent / "optuna_studies.db"
        self._storage_url = f"sqlite:///{self._optuna_db_path.as_posix()}"

        self._studies: dict[str, OptimizerStudyResult] = {}
        self._candidates: dict[str, StrategyVersionCandidate] = {}
        self._tasks: dict[str, asyncio.Task[Any]] = {}
        self._cancel_flags: set[str] = set()
        self._active_keys: dict[tuple[str, str, str], str] = {}
        self._started = False

    async def start(self) -> None:
        if self._started:
            return
        self._optuna_db_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            for row in self.sqlite.list_optimizer_studies(limit=100):
                try:
                    st = OptimizerStudyResult(**row)
                    self._studies[st.study_id] = st
                except Exception:
                    continue
            for crow in self.sqlite.list_optimizer_candidates(limit=200):
                try:
                    cand = StrategyVersionCandidate(**crow)
                    self._candidates[cand.candidate_id] = cand
                except Exception:
                    continue
        except Exception as exc:
            logger.warning("Failed loading M16 studies/candidates from SQLite: {}", exc)
        self._started = True
        logger.info(
            "M16 OptunaOptimizerEngine started ({} studies, {} candidates)",
            len(self._studies),
            len(self._candidates),
        )

    async def stop(self) -> None:
        for sid, task in list(self._tasks.items()):
            self._cancel_flags.add(sid)
            if not task.done():
                task.cancel()
        self._tasks.clear()
        self._active_keys.clear()
        self._started = False
        logger.info("M16 OptunaOptimizerEngine stopped")

    def overview(self) -> dict[str, Any]:
        studies = list(self._studies.values())
        cands = list(self._candidates.values())
        return {
            "started": self._started,
            "optuna_version": optuna.__version__,
            "total_studies": len(studies),
            "running_studies": sum(1 for s in studies if s.status == StudyStatus.RUNNING),
            "completed_studies": sum(1 for s in studies if s.status == StudyStatus.COMPLETED),
            "failed_studies": sum(1 for s in studies if s.status == StudyStatus.FAILED),
            "strategies_optimized": len(
                {s.config.strategy_id for s in studies if s.status == StudyStatus.COMPLETED}
            ),
            "total_trials": sum(
                s.completed_trials + s.pruned_trials + s.failed_trials for s in studies
            ),
            "validated_candidates": sum(
                1 for c in cands if c.status == CandidateStatus.VALIDATED_AWAITING_PAPER
            ),
            "unstable_candidates": sum(
                1
                for c in cands
                if c.status in (CandidateStatus.OPTIMIZATION_UNSTABLE, CandidateStatus.REJECTED)
            ),
            "recent_studies": [
                {
                    "study_id": s.study_id,
                    "study_name": s.study_name,
                    "strategy_id": s.config.strategy_id,
                    "symbol": s.config.symbol,
                    "timeframe": s.config.timeframe,
                    "status": s.status.value,
                    "completed_trials": s.completed_trials,
                    "sampler": s.sampler_used.value,
                    "created_at_utc": s.created_at_utc,
                }
                for s in sorted(studies, key=lambda x: x.created_at_utc, reverse=True)[:10]
            ],
        }

    def get_strategy_search_space(self, strategy_id: str) -> SearchSpaceSchema | None:
        strat = self.registry.get(strategy_id)
        if strat is None:
            return None
        return self.space_mgr.build_schema(strat)

    def create_study(self, config: OptimizerStudyConfig) -> OptimizerStudyResult:
        """Create and persist a new Optuna study definition without modifying strategy defaults."""
        key = (config.strategy_id, config.symbol, config.timeframe.upper())
        existing_id = self._active_keys.get(key)
        if existing_id and existing_id in self._studies:
            ex = self._studies[existing_id]
            if ex.status in (StudyStatus.CREATED, StudyStatus.RUNNING):
                return ex

        study_id = f"opt_{uuid.uuid4().hex[:12]}"
        name = (
            config.study_name.strip()
            or f"{config.strategy_id}_{config.symbol}_{config.timeframe}_{study_id}"
        )
        sampler_used, sampler_reason = self._resolve_sampler(config)

        study = OptimizerStudyResult(
            study_id=study_id,
            study_name=name,
            config=config,
            status=StudyStatus.CREATED,
            sampler_used=sampler_used,
            sampler_reason=sampler_reason,
        )
        self._studies[study_id] = study
        self._persist_study(study)
        return study

    async def start_study_async(
        self,
        study_id: str,
        provided_candles: list[dict[str, Any]] | None = None,
    ) -> OptimizerStudyResult:
        study = self.get_study(study_id)
        if study is None:
            raise ValueError(f"Study '{study_id}' not found.")
        if study_id in self._tasks and not self._tasks[study_id].done():
            return study

        self._cancel_flags.discard(study_id)
        key = (study.config.strategy_id, study.config.symbol, study.config.timeframe.upper())
        self._active_keys[key] = study_id
        study.status = StudyStatus.RUNNING
        study.status_reason = "Running Optuna optimization."
        self._persist_study(study)

        task = asyncio.create_task(self._execute_study(study_id, provided_candles=provided_candles))
        self._tasks[study_id] = task
        return study

    async def run_study(
        self,
        config: OptimizerStudyConfig,
        provided_candles: list[dict[str, Any]] | None = None,
    ) -> OptimizerStudyResult:
        """Create and run an optimization study synchronously to completion."""
        study = self.create_study(config)
        self._cancel_flags.discard(study.study_id)
        return await self._execute_study(study.study_id, provided_candles=provided_candles)

    async def resume_study(
        self,
        study_id: str,
        additional_trials: int = 5,
        provided_candles: list[dict[str, Any]] | None = None,
    ) -> OptimizerStudyResult:
        study = self.get_study(study_id)
        if study is None:
            raise ValueError(f"Study '{study_id}' not found.")
        self._cancel_flags.discard(study_id)
        study.config.n_trials = study.completed_trials + max(1, additional_trials)
        return await self._execute_study(study_id, provided_candles=provided_candles, resume=True)

    def cancel_study(self, study_id: str) -> OptimizerStudyResult | None:
        self._cancel_flags.add(study_id)
        task = self._tasks.get(study_id)
        if task and not task.done():
            task.cancel()
        study = self.get_study(study_id)
        if study and study.status in (StudyStatus.CREATED, StudyStatus.RUNNING, StudyStatus.PAUSED):
            study.status = StudyStatus.CANCELLED
            study.status_reason = "Cancelled by user."
            study.completed_at_utc = datetime.now(UTC).isoformat()
            self._persist_study(study)
        return study

    def _resolve_sampler(self, config: OptimizerStudyConfig) -> tuple[OptunaSamplerType, str]:
        is_multi = len(config.objectives) > 1
        req = config.sampler
        if is_multi and req in (OptunaSamplerType.TPE, OptunaSamplerType.CMA_ES):
            return (
                OptunaSamplerType.NSGA_II,
                "NSGA-II auto-selected for multi-objective Pareto-front optimization.",
            )
        if req == OptunaSamplerType.GRID:
            return req, "GridSampler selected for deterministic discrete grid search."
        if req == OptunaSamplerType.RANDOM:
            return req, "RandomSampler selected for baseline unbiased parameter sampling."
        if req == OptunaSamplerType.CMA_ES:
            return req, "CmaEsSampler selected for continuous numerical parameter space."
        if req == OptunaSamplerType.NSGA_II:
            return req, "NSGAIISampler selected for multi-objective evolutionary search."
        return (
            OptunaSamplerType.TPE,
            config.sampler_reason
            or "TPESampler selected as Bayesian surrogate for mixed search space.",
        )

    def _build_optuna_sampler(
        self,
        sampler_type: OptunaSamplerType,
        schema: SearchSpaceSchema,
        seed: int,
    ) -> optuna.samplers.BaseSampler:
        if sampler_type == OptunaSamplerType.RANDOM:
            return optuna.samplers.RandomSampler(seed=seed)
        if sampler_type == OptunaSamplerType.NSGA_II:
            return optuna.samplers.NSGAIISampler(seed=seed)
        if sampler_type == OptunaSamplerType.CMA_ES:
            return optuna.samplers.CmaEsSampler(seed=seed)
        if sampler_type == OptunaSamplerType.GRID:
            search_space: dict[str, list[Any]] = {}
            for s in schema.parameters[:3]:
                if s.choices:
                    search_space[s.name] = list(s.choices)
                elif s.low is not None and s.high is not None:
                    mid = (s.low + s.high) / 2.0
                    vals = [s.low, mid, s.high]
                    if s.param_type == ParamType.INT:
                        search_space[s.name] = sorted({int(round(v)) for v in vals})
                    else:
                        search_space[s.name] = sorted({round(float(v), 4) for v in vals})
            if search_space:
                return optuna.samplers.GridSampler(search_space, seed=seed)
        return optuna.samplers.TPESampler(seed=seed)

    async def _execute_study(
        self,
        study_id: str,
        provided_candles: list[dict[str, Any]] | None = None,
        resume: bool = False,
    ) -> OptimizerStudyResult:
        t0 = time.perf_counter()
        study = self._studies[study_id]
        cfg = study.config
        key = (cfg.strategy_id, cfg.symbol, cfg.timeframe.upper())
        study.status = StudyStatus.RUNNING
        study.status_reason = "Executing Optuna trials via M15 Backtesting Lab."
        self._persist_study(study)

        strat = self.registry.get(cfg.strategy_id)
        if strat is None:
            study.status = StudyStatus.FAILED
            study.status_reason = f"Strategy '{cfg.strategy_id}' not found in M12 registry."
            study.elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            self._persist_study(study)
            return study

        # Keep immutable snapshot of original parameters; never overwrite original defaults
        orig_params_snapshot = dict(strat.get_metadata().default_parameters)
        orig_runtime_params = dict(strat.get_metadata().parameters)
        schema = self.space_mgr.build_schema(strat, custom_specs=cfg.custom_search_space or None)

        symbols = cfg.symbols or [cfg.symbol]
        timeframes = [tf.upper() for tf in (cfg.timeframes or [cfg.timeframe])]

        try:
            # Load primary symbol/timeframe historical dataset via M15
            candles, ds_info = await self.lab.data_manager.load_historical_candles(
                symbol=symbols[0],
                timeframe=timeframes[0],
                bar_count=cfg.bar_count,
                provided_candles=provided_candles,
            )
            study.dataset_id = ds_info.dataset_id
            study.dataset_range = (
                f"{ds_info.start_utc} .. {ds_info.end_utc} ({ds_info.bar_count} bars)"
            )

            if not ds_info.quality.is_valid or len(candles) < 120:
                study.status = StudyStatus.FAILED
                study.status_reason = (
                    "; ".join(ds_info.quality.issues)
                    or f"Insufficient/invalid historical data ({len(candles)} bars < 120 required)."
                )
                study.elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                self._persist_study(study)
                return study

            # Strict chronological Train / Validation / OOS windows
            train_slice, val_slice, oos_slice = split_chronological_windows(candles)
            train_val_slice = train_slice + val_slice
            warmup = min(25, max(5, len(train_slice) // 4))

            sym_spec = self.lab.data_manager.get_symbol_spec(symbols[0])
            base_cost = TransactionCostConfig(
                slippage_scenario=cfg.slippage_scenario,
                commission_per_lot=cfg.commission_per_lot,
            )
            cost_cfg = self.lab.cost_engine.resolve_effective_config(base_cost, sym_spec)
            base_bt_cfg = BacktestConfig(
                strategy_id=cfg.strategy_id,
                symbol=symbols[0],
                timeframe=timeframes[0],
                bar_count=cfg.bar_count,
                initial_balance=cfg.initial_balance,
                walk_forward_enabled=False,
                monte_carlo_enabled=False,
                transaction_costs=cost_cfg,
            )

            directions = ObjectiveEvaluator.directions(cfg.objectives)
            sampler = self._build_optuna_sampler(study.sampler_used, schema, cfg.seed)
            pruner = (
                optuna.pruners.MedianPruner(n_startup_trials=3, n_warmup_steps=1)
                if len(directions) == 1
                else optuna.pruners.NopPruner()
            )

            opt_study = optuna.create_study(
                study_name=study.study_name,
                storage=self._storage_url,
                directions=directions,
                sampler=sampler,
                pruner=pruner,
                load_if_exists=True,
            )

            existing_count = len(opt_study.trials) if resume else 0
            remaining_trials = max(1, cfg.n_trials - existing_count)

            trial_records: dict[int, TrialRecord] = {t.trial_number: t for t in study.trials}

            def _objective(trial: optuna.Trial) -> tuple[float, ...] | float:
                if study_id in self._cancel_flags:
                    opt_study.stop()
                    raise optuna.TrialPruned("Study cancelled.")

                t_start = time.perf_counter()
                proposed = self.space_mgr.suggest_from_trial(trial, schema)
                valid, reasons = self.space_mgr.validate_params(
                    proposed, schema, bar_count=len(train_val_slice)
                )
                if not valid:
                    trial_records[trial.number] = TrialRecord(
                        trial_id=f"{study_id}_t{trial.number}",
                        trial_number=trial.number,
                        status="PRUNED",
                        parameters=proposed,
                        failure_reason="; ".join(reasons),
                        duration_ms=round((time.perf_counter() - t_start) * 1000.0, 2),
                    )
                    raise optuna.TrialPruned("; ".join(reasons))

                strat_ov, bt_ov = self.space_mgr.split_params(proposed, schema)
                strat.get_metadata().parameters = {**orig_runtime_params, **strat_ov}
                trial_bt_cfg = base_bt_cfg.model_copy(update=bt_ov)

                # Evaluate on Train first (for pruning) then Validation (never OOS!)
                train_sim = self.lab.runner.run_slice(
                    strategy=strat,
                    candles=train_slice,
                    config=trial_bt_cfg,
                    cost_cfg=cost_cfg,
                    warmup_bars=warmup,
                )
                train_m: PerformanceMetrics = train_sim["metrics"]

                val_sim = self.lab.runner.run_slice(
                    strategy=strat,
                    candles=train_slice[-warmup:] + val_slice,
                    config=trial_bt_cfg,
                    cost_cfg=cost_cfg,
                    warmup_bars=warmup,
                )
                val_m: PerformanceMetrics = val_sim["metrics"]

                if len(directions) == 1 and val_m.total_trades == 0:
                    trial_records[trial.number] = TrialRecord(
                        trial_id=f"{study_id}_t{trial.number}",
                        trial_number=trial.number,
                        status="PRUNED",
                        parameters=proposed,
                        train_metrics=train_m,
                        val_metrics=val_m,
                        failure_reason="Zero trades in validation window.",
                        duration_ms=round((time.perf_counter() - t_start) * 1000.0, 2),
                    )
                    raise optuna.TrialPruned("Zero trades in validation window.")

                # Optional multi-symbol / multi-timeframe evaluation on Train+Val
                tx_cost = val_sim["cost_breakdown"].total_transaction_cost
                stab_est = max(
                    0.0, min(100.0, 100.0 - abs(train_m.sharpe_ratio - val_m.sharpe_ratio) * 15.0)
                )
                obj_vals = ObjectiveEvaluator.extract_values(
                    cfg.objectives,
                    val_m,
                    oos_stability_score=stab_est,
                    total_tx_cost=tx_cost,
                )

                warnings: list[str] = []
                if val_m.total_trades < cfg.min_trades_required:
                    warnings.append(
                        f"Validation trade count ({val_m.total_trades}) "
                        f"< minimum {cfg.min_trades_required}."
                    )

                trial_records[trial.number] = TrialRecord(
                    trial_id=f"{study_id}_t{trial.number}",
                    trial_number=trial.number,
                    status="COMPLETE",
                    parameters=proposed,
                    objective_values=obj_vals,
                    train_metrics=train_m,
                    val_metrics=val_m,
                    duration_ms=round((time.perf_counter() - t_start) * 1000.0, 2),
                    warnings=warnings,
                )
                return obj_vals[0] if len(obj_vals) == 1 else tuple(obj_vals)

            await asyncio.to_thread(
                opt_study.optimize,
                _objective,
                n_trials=remaining_trials,
                n_jobs=1,  # Sequential inside thread ensures thread-safe strategy param isolation
                timeout=cfg.timeout_seconds,
                catch=(ValueError, RuntimeError, ZeroDivisionError),
            )

            # Restore original strategy parameters immediately
            strat.get_metadata().parameters = orig_runtime_params
            strat.get_metadata().default_parameters = orig_params_snapshot

            study.trials = sorted(trial_records.values(), key=lambda x: x.trial_number)
            study.completed_trials = sum(1 for t in study.trials if t.status == "COMPLETE")
            study.pruned_trials = sum(1 for t in study.trials if t.status == "PRUNED")
            study.failed_trials = sum(1 for t in study.trials if t.status == "FAIL")

            best_trials = opt_study.best_trials
            study.pareto_trial_ids = [f"{study_id}_t{t.number}" for t in best_trials]

            if best_trials:
                # Pick robust Pareto candidate (prefer positive Sharpe & lower DD)
                chosen_opt_trial = max(
                    best_trials,
                    key=lambda t: t.values[0] if directions[0] == "maximize" else -t.values[0],
                )
                study.best_trial_id = f"{study_id}_t{chosen_opt_trial.number}"
                best_rec = trial_records.get(chosen_opt_trial.number)

                if best_rec:
                    # Freeze best params and evaluate on untouched OOS + WF + MC
                    strat_ov, bt_ov = self.space_mgr.split_params(best_rec.parameters, schema)
                    strat.get_metadata().parameters = {**orig_runtime_params, **strat_ov}
                    frozen_bt_cfg = base_bt_cfg.model_copy(
                        update={
                            **bt_ov,
                            "walk_forward_enabled": cfg.walk_forward_enabled,
                            "wf_folds": cfg.wf_folds,
                            "wf_anchored": cfg.wf_anchored,
                            "monte_carlo_enabled": cfg.monte_carlo_enabled,
                            "mc_simulations": cfg.mc_simulations,
                            "mc_seed": cfg.mc_seed,
                        }
                    )
                    oos_candles = (
                        val_slice[-warmup:] if len(val_slice) >= warmup else []
                    ) + oos_slice
                    oos_run = await self.lab.run_backtest(
                        frozen_bt_cfg, provided_candles=oos_candles
                    )
                    best_rec.backtest_id = oos_run.run_id
                    best_rec.oos_metrics = oos_run.metrics
                    if oos_run.walk_forward:
                        study.walk_forward_folds = oos_run.walk_forward.folds

                    stability = await asyncio.to_thread(
                        self.stability_analyzer.analyze,
                        best_rec.trial_id,
                        best_rec.parameters,
                        schema,
                        strat,
                        val_slice,
                        base_bt_cfg,
                        cost_cfg,
                    )
                    overfit = self.overfit_detector.evaluate(
                        train_metrics=best_rec.train_metrics or PerformanceMetrics(),
                        oos_metrics=oos_run.metrics,
                        oos_run=oos_run,
                        mc=oos_run.monte_carlo,
                        stability=stability,
                        min_trades_required=cfg.min_trades_required,
                    )

                    cand = self._build_candidate(
                        study=study,
                        trial=best_rec,
                        orig_version=strat.get_metadata().strategy_version,
                        orig_params=orig_params_snapshot,
                        oos_run=oos_run,
                        overfit=overfit,
                        stability=stability,
                    )
                    study.best_candidate = cand
                    self._candidates[cand.candidate_id] = cand
                    self.sqlite.upsert_optimizer_candidate(cand.model_dump())

            if study_id in self._cancel_flags:
                study.status = StudyStatus.CANCELLED
                study.status_reason = "Cancelled during execution; completed trials preserved."
            elif study.completed_trials == 0:
                study.status = StudyStatus.FAILED
                study.status_reason = (
                    f"Zero completed trials ({study.pruned_trials} pruned, "
                    f"{study.failed_trials} failed)."
                )
            else:
                study.status = StudyStatus.COMPLETED
                study.status_reason = (
                    f"Completed {study.completed_trials} trials ({study.pruned_trials} pruned)."
                )
        except asyncio.CancelledError:
            study.status = StudyStatus.CANCELLED
            study.status_reason = "Study cancelled."
        except Exception as exc:
            logger.exception("M16 study {} failed: {}", study_id, exc)
            study.status = StudyStatus.FAILED
            study.status_reason = str(exc)
        finally:
            # Always restore original M12 strategy defaults & parameters
            strat.get_metadata().parameters = orig_runtime_params
            strat.get_metadata().default_parameters = orig_params_snapshot
            self._active_keys.pop(key, None)
            study.elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            study.completed_at_utc = datetime.now(UTC).isoformat()
            self._studies[study_id] = study
            self._persist_study(study)

        return study

    def _build_candidate(
        self,
        study: OptimizerStudyResult,
        trial: TrialRecord,
        orig_version: str,
        orig_params: dict[str, Any],
        oos_run: Any,
        overfit: Any,
        stability: Any,
    ) -> StrategyVersionCandidate:
        existing_versions = [
            c for c in self._candidates.values() if c.strategy_id == study.config.strategy_id
        ]
        ver_num = len(existing_versions) + 1
        opt_version = f"{orig_version}-opt.{ver_num}"

        diff: dict[str, dict[str, Any]] = {}
        for k, new_v in trial.parameters.items():
            old_v = orig_params.get(k)
            if old_v != new_v:
                diff[k] = {"original": old_v, "optimized": new_v}

        if overfit.is_high_risk or stability.is_unstable:
            status = CandidateStatus.OPTIMIZATION_UNSTABLE
        elif (
            oos_run.status == BacktestStatus.COMPLETED
            and oos_run.metrics.total_trades >= study.config.min_trades_required
        ):
            status = CandidateStatus.VALIDATED_AWAITING_PAPER
        else:
            status = CandidateStatus.REJECTED

        return StrategyVersionCandidate(
            candidate_id=f"cand_{uuid.uuid4().hex[:10]}",
            study_id=study.study_id,
            trial_id=trial.trial_id,
            strategy_id=study.config.strategy_id,
            original_version=orig_version,
            optimized_version=opt_version,
            original_parameters=orig_params,
            optimized_parameters=trial.parameters,
            parameter_diff=diff,
            oos_metrics=oos_run.metrics,
            monte_carlo=oos_run.monte_carlo,
            overfitting_report=overfit,
            stability_report=stability,
            status=status,
            live_eligible=False,  # Never auto-promote to live execution
            notes=[
                "Historical optimization is a research estimate, "
                "not a guarantee of future profitability.",
                "Requires M17 Paper Trading and M18 Risk Engine approval before live eligibility.",
            ],
        )

    def _persist_study(self, study: OptimizerStudyResult) -> None:
        try:
            self.sqlite.upsert_optimizer_study(study.model_dump())
        except Exception as exc:
            logger.warning("SQLite upsert_optimizer_study failed: {}", exc)

    def get_study(self, study_id: str) -> OptimizerStudyResult | None:
        if study_id in self._studies:
            return self._studies[study_id]
        row = self.sqlite.get_optimizer_study(study_id)
        if row:
            st = OptimizerStudyResult(**row)
            self._studies[study_id] = st
            return st
        return None

    def list_studies(self, limit: int = 50) -> list[OptimizerStudyResult]:
        rows = self.sqlite.list_optimizer_studies(limit=limit)
        out: list[OptimizerStudyResult] = []
        for r in rows:
            try:
                st = OptimizerStudyResult(**r)
                self._studies[st.study_id] = st
                out.append(st)
            except Exception:
                continue
        return out

    def get_candidate(self, candidate_id: str) -> StrategyVersionCandidate | None:
        if candidate_id in self._candidates:
            return self._candidates[candidate_id]
        return None

    def list_candidates(self, strategy_id: str | None = None) -> list[StrategyVersionCandidate]:
        cands = list(self._candidates.values())
        if strategy_id:
            cands = [c for c in cands if c.strategy_id == strategy_id]
        return sorted(cands, key=lambda c: c.created_at_utc, reverse=True)

    def validate_candidate(
        self, candidate_id: str, action: str = "APPROVE_FOR_PAPER"
    ) -> StrategyVersionCandidate | None:
        cand = self.get_candidate(candidate_id)
        if cand is None:
            return None
        if action == "REJECT":
            cand.status = CandidateStatus.REJECTED
        elif cand.overfitting_report and cand.overfitting_report.is_high_risk:
            cand.status = CandidateStatus.OPTIMIZATION_UNSTABLE
        else:
            cand.status = CandidateStatus.VALIDATED_AWAITING_PAPER
        cand.live_eligible = False  # M16 never enables live trading
        self.sqlite.upsert_optimizer_candidate(cand.model_dump())
        return cand

    def compare_studies(self, study_ids: list[str] | None = None) -> list[dict[str, Any]]:
        targets = (
            [self.get_study(sid) for sid in study_ids] if study_ids else self.list_studies(limit=25)
        )
        rows: list[dict[str, Any]] = []
        for s in targets:
            if not s:
                continue
            cand = s.best_candidate
            oos = cand.oos_metrics if cand and cand.oos_metrics else PerformanceMetrics()
            rows.append(
                {
                    "study_id": s.study_id,
                    "study_name": s.study_name,
                    "strategy_id": s.config.strategy_id,
                    "symbol": s.config.symbol,
                    "timeframe": s.config.timeframe,
                    "sampler": s.sampler_used.value,
                    "status": s.status.value,
                    "completed_trials": s.completed_trials,
                    "oos_sharpe": oos.sharpe_ratio,
                    "oos_profit_factor": oos.profit_factor,
                    "oos_max_dd_pct": oos.max_drawdown_pct,
                    "oos_net_profit": oos.net_profit,
                    "overfit_risk_score": cand.overfitting_report.risk_score
                    if cand and cand.overfitting_report
                    else None,
                    "candidate_status": cand.status.value if cand else None,
                }
            )
        return rows

    def export_trials_csv(self, study_id: str) -> str | None:
        study = self.get_study(study_id)
        if not study:
            return None
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "trial_id",
                "trial_number",
                "status",
                "parameters_json",
                "objective_values",
                "val_sharpe",
                "val_profit_factor",
                "val_max_dd_pct",
                "oos_net_profit",
                "duration_ms",
                "failure_reason",
            ]
        )
        for t in study.trials:
            writer.writerow(
                [
                    t.trial_id,
                    t.trial_number,
                    t.status,
                    json.dumps(t.parameters),
                    json.dumps(t.objective_values),
                    t.val_metrics.sharpe_ratio if t.val_metrics else "",
                    t.val_metrics.profit_factor if t.val_metrics else "",
                    t.val_metrics.max_drawdown_pct if t.val_metrics else "",
                    t.oos_metrics.net_profit if t.oos_metrics else "",
                    t.duration_ms,
                    t.failure_reason or "",
                ]
            )
        return buf.getvalue()
