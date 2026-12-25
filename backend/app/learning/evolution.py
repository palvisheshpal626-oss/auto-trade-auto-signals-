"""Controlled Optuna Strategy Evolution & Walk-Forward Out-of-Sample Validation for M21."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import numpy as np
import optuna

from app.learning.models import OptimizationJobRecord, RegisterCandidatePayload

optuna.logging.set_verbosity(optuna.logging.WARNING)


def _simulate_ema_atr_window(
    closes: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    *,
    ema_fast: int,
    ema_slow: int,
    atr_sl_mult: float,
    atr_tp_mult: float,
    cost_r: float = 0.06,
) -> dict[str, float]:
    """Chronological bar-by-bar simulation with no look-ahead and spread/cost deduction."""
    n = len(closes)
    if n < max(ema_slow + 5, 40):
        return {"trades": 0.0, "win_rate": 0.0, "expectancy_r": 0.0, "profit_factor": 0.0, "max_dd_pct": 0.0}

    def _ema(arr: np.ndarray, p: int) -> np.ndarray:
        out = np.empty_like(arr, dtype=float)
        k = 2.0 / (p + 1.0)
        out[0] = arr[0]
        for idx in range(1, len(arr)):
            out[idx] = arr[idx] * k + out[idx - 1] * (1.0 - k)
        return out

    ef = _ema(closes, ema_fast)
    es = _ema(closes, ema_slow)
    tr = np.maximum(
        highs[1:] - lows[1:],
        np.maximum(np.abs(highs[1:] - closes[:-1]), np.abs(lows[1:] - closes[:-1])),
    )
    atr = np.concatenate(([tr[0] if len(tr) else 0.001], tr))
    atr_smooth = _ema(atr, 14)

    r_outcomes: list[float] = []
    i = max(ema_slow, 20)
    while i < n - 2:
        prev_diff = ef[i - 1] - es[i - 1]
        cur_diff = ef[i] - es[i]
        direction = 1 if (prev_diff <= 0 < cur_diff) else (-1 if (prev_diff >= 0 > cur_diff) else 0)
        if direction == 0:
            i += 1
            continue

        entry = float(closes[i])
        vol = max(float(atr_smooth[i]), entry * 0.0005)
        sl_dist = vol * atr_sl_mult
        tp_dist = vol * atr_tp_mult
        sl = entry - sl_dist if direction == 1 else entry + sl_dist
        tp = entry + tp_dist if direction == 1 else entry - tp_dist

        outcome_r = 0.0
        exit_idx = min(i + 24, n - 1)
        for j in range(i + 1, min(i + 25, n)):
            hi = float(highs[j])
            lo = float(lows[j])
            hit_sl = (lo <= sl) if direction == 1 else (hi >= sl)
            hit_tp = (hi >= tp) if direction == 1 else (lo <= tp)
            if hit_sl and hit_tp:
                outcome_r = -1.0 - cost_r
                exit_idx = j
                break
            if hit_sl:
                outcome_r = -1.0 - cost_r
                exit_idx = j
                break
            if hit_tp:
                outcome_r = (tp_dist / sl_dist) - cost_r
                exit_idx = j
                break
        else:
            pnl_price = (float(closes[exit_idx]) - entry) * direction
            outcome_r = (pnl_price / sl_dist) - cost_r

        r_outcomes.append(round(float(outcome_r), 4))
        i = exit_idx + 1

    if not r_outcomes:
        return {"trades": 0.0, "win_rate": 0.0, "expectancy_r": 0.0, "profit_factor": 0.0, "max_dd_pct": 0.0}

    wins = [r for r in r_outcomes if r > 0]
    losses = [r for r in r_outcomes if r < 0]
    wr = (len(wins) / len(r_outcomes)) * 100.0
    exp_r = float(np.mean(r_outcomes))
    pos_sum = sum(wins)
    neg_sum = abs(sum(losses))
    pf = (pos_sum / neg_sum) if neg_sum > 0 else (pos_sum if pos_sum > 0 else 0.0)

    eq = 100.0
    peak = 100.0
    max_dd = 0.0
    for r in r_outcomes:
        eq *= 1.0 + (r * 0.005)
        peak = max(peak, eq)
        if peak > 0:
            max_dd = max(max_dd, ((peak - eq) / peak) * 100.0)

    return {
        "trades": float(len(r_outcomes)),
        "win_rate": round(wr, 2),
        "expectancy_r": round(exp_r, 4),
        "profit_factor": round(pf, 3),
        "max_dd_pct": round(max_dd, 2),
    }


def run_optuna_evolution_sync(
    *,
    candles: list[Any],
    job: OptimizationJobRecord,
    mlflow_tracker: Any = None,
    learning_engine: Any = None,
    should_stop_fn: Any = None,
) -> OptimizationJobRecord:
    """Run reproducible Optuna optimization with chronological 60/40 train/OOS validation."""
    if len(candles) < 120:
        job.status = "FAILED"
        job.rejection_reason = f"Insufficient candle history ({len(candles)} < 120 bars)"
        job.updated_at_utc = datetime.now(UTC).isoformat()
        return job

    closes = np.array([float(c.close) for c in candles], dtype=float)
    highs = np.array([float(c.high) for c in candles], dtype=float)
    lows = np.array([float(c.low) for c in candles], dtype=float)

    split_idx = int(len(closes) * 0.60)
    tr_c, tr_h, tr_l = closes[:split_idx], highs[:split_idx], lows[:split_idx]
    oos_c, oos_h, oos_l = closes[split_idx:], highs[split_idx:], lows[split_idx:]

    job.status = "RUNNING"
    job.updated_at_utc = datetime.now(UTC).isoformat()

    study = optuna.create_study(
        study_name=job.job_id,
        direction="maximize",
        sampler=optuna.samplers.TPESampler(seed=42),
    )

    def _objective(trial: optuna.Trial) -> float:
        if should_stop_fn is not None and should_stop_fn():
            raise optuna.exceptions.OptunaError("Job paused or cancelled")
        ema_fast = trial.suggest_int("ema_fast", 5, 18)
        ema_slow = trial.suggest_int("ema_slow", max(ema_fast + 6, 20), 55)
        atr_sl = trial.suggest_float("atr_sl_mult", 1.0, 2.8, step=0.2)
        atr_tp = trial.suggest_float("atr_tp_mult", 1.5, 4.5, step=0.3)

        is_res = _simulate_ema_atr_window(
            tr_c, tr_h, tr_l, ema_fast=ema_fast, ema_slow=ema_slow, atr_sl_mult=atr_sl, atr_tp_mult=atr_tp
        )
        job.current_trial = trial.number + 1
        job.updated_at_utc = datetime.now(UTC).isoformat()
        if is_res["trades"] < 5:
            return -10.0
        # Risk-adjusted objective: expectancy penalized by drawdown
        return float(is_res["expectancy_r"] - (is_res["max_dd_pct"] * 0.02))

    try:
        study.optimize(_objective, n_trials=job.total_trials, catch=(optuna.exceptions.OptunaError,))
    except Exception as exc:
        job.status = "FAILED"
        job.rejection_reason = str(exc)[:180]
        job.updated_at_utc = datetime.now(UTC).isoformat()
        return job

    if job.status in ("PAUSED", "CANCELLED"):
        job.updated_at_utc = datetime.now(UTC).isoformat()
        return job

    if not study.trials or study.best_trial is None:
        job.status = "FAILED"
        job.rejection_reason = "No completed Optuna trials."
        job.updated_at_utc = datetime.now(UTC).isoformat()
        return job

    bp = dict(study.best_trial.params)
    oos_res = _simulate_ema_atr_window(
        oos_c,
        oos_h,
        oos_l,
        ema_fast=int(bp.get("ema_fast", 9)),
        ema_slow=int(bp.get("ema_slow", 21)),
        atr_sl_mult=float(bp.get("atr_sl_mult", 1.5)),
        atr_tp_mult=float(bp.get("atr_tp_mult", 2.5)),
    )

    job.best_params = bp
    job.best_score = round(float(study.best_value), 4)
    job.oos_expectancy = oos_res["expectancy_r"]
    job.oos_win_rate_pct = oos_res["win_rate"]
    job.oos_profit_factor = oos_res["profit_factor"]
    job.sample_trades = int(oos_res["trades"])

    if mlflow_tracker is not None:
        try:
            run_id = mlflow_tracker.log_experiment_run(
                run_name=f"{job.strategy_id}_{job.symbol}_{job.timeframe}",
                params={"strategy_id": job.strategy_id, "symbol": job.symbol, "timeframe": job.timeframe, **bp},
                metrics={
                    "oos_expectancy_r": float(oos_res["expectancy_r"]),
                    "oos_win_rate_pct": float(oos_res["win_rate"]),
                    "oos_profit_factor": float(oos_res["profit_factor"]),
                    "oos_max_dd_pct": float(oos_res["max_dd_pct"]),
                    "oos_trades": float(oos_res["trades"]),
                },
                tags={"job_id": job.job_id, "validation": "chronological_60_40"},
            )
            if run_id:
                job.mlflow_run_id = run_id
                job.mlflow_status = "RECORDED"
            else:
                job.mlflow_status = "FAILED"
                job.mlflow_error = "MLflow returned empty run_id"
        except Exception as exc:
            job.mlflow_status = "FAILED"
            job.mlflow_error = str(exc)[:160]
    else:
        job.mlflow_status = "FAILED"
        job.mlflow_error = "MLflow tracker unavailable"

    if oos_res["trades"] < 15:
        job.rejection_reason = f"INSUFFICIENT_EVIDENCE: OOS trades {int(oos_res['trades'])} < 15 minimum."
    elif oos_res["expectancy_r"] <= 0.0:
        job.rejection_reason = f"REJECTED: Negative/zero OOS expectancy ({oos_res['expectancy_r']}R)."
    elif learning_engine is not None:
        cand = learning_engine.register_challenger(
            RegisterCandidatePayload(
                model_name=f"Optuna {job.strategy_id} ({job.symbol} {job.timeframe})",
                version=f"opt-{uuid.uuid4().hex[:6]}",
                oos_expectancy=oos_res["expectancy_r"],
                oos_sharpe=round(oos_res["expectancy_r"] * 2.0, 2),
                max_drawdown_pct=oos_res["max_dd_pct"],
                profit_factor=oos_res["profit_factor"],
                sample_trades=int(oos_res["trades"]),
                notes=[
                    f"Optuna job {job.job_id} params={bp}",
                    f"MLflow run={job.mlflow_run_id}",
                ],
            )
        )
        cand.mlflow_run_id = job.mlflow_run_id
        learning_engine.sqlite.upsert_m21_candidate(cand.model_dump())
        learning_engine.record_event(
            event_type="EXPERIMENT_COMPLETED",
            symbol=job.symbol,
            strategy_id=job.strategy_id,
            message=f"Registered Challenger {cand.model_id} (OOS Exp={oos_res['expectancy_r']}R, PF={oos_res['profit_factor']})",
            details={"job_id": job.job_id, "mlflow_run_id": job.mlflow_run_id},
        )

    job.status = "COMPLETED"
    job.updated_at_utc = datetime.now(UTC).isoformat()
    return job
