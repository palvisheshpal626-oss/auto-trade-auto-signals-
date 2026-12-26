"""Statistical Signal Performance, Win-Rate, Confidence Interval & Probability Calibration Engine.

Strictly separates:
- Signal ranking score (0-100 structural heuristic)
- Historical observed win rate (wins / (wins + losses), breakeven reported separately)
- Profitable per 10 resolved signals (wins / resolved * 10, plus integer groups of 10)
- Profit factor (returns None + "UNDEFINED — NO LOSSES OBSERVED" when gross loss == 0; NEVER 99.0)
- Statistically calibrated win probability (chronological Platt scaling + Brier/log loss/reliability diagram)
"""

from __future__ import annotations

import math
from typing import Any

from app.crypto_futures.models import FuturesSignalDirection, FuturesSignalLifecycle, FuturesSignalRecord

PROB_MODEL_VERSION = "cf-platt-cal-v1.0.0"
MIN_CALIBRATION_FLOOR = 30
PROMOTED_CALIBRATION_MIN = 60
Z_95 = 1.959963984540054

PF_NO_LOSSES_LABEL = "UNDEFINED — NO LOSSES OBSERVED"
PF_NO_TRADES_LABEL = "NO_RESOLVED_TRADES"
WIN_PROB_UNAVAILABLE = "WIN PROBABILITY: UNAVAILABLE"

# Strategy status taxonomy required by Phase 5
STRATEGY_STATUS_SET = (
    "VALIDATED_OOS",
    "POSITIVE_BUT_INSUFFICIENT_SAMPLE",
    "NEGATIVE_EXPECTANCY",
    "FRAGILE_STRESS",
    "INSUFFICIENT_SAMPLE",
    "NOT_TESTED_NEEDS_DERIVATIVES",
    "SHADOW_ONLY",
    "SUSPENDED",
)


def wilson_ci_95(wins: int, trials: int) -> tuple[float | None, float | None]:
    """Wilson score 95% binomial confidence interval returned as percentages (0..100)."""
    if trials <= 0:
        return None, None
    p = max(0.0, min(1.0, wins / trials))
    z2 = Z_95 * Z_95
    denom = 1.0 + z2 / trials
    center = (p + z2 / (2.0 * trials)) / denom
    half = (Z_95 / denom) * math.sqrt((p * (1.0 - p) / trials) + (z2 / (4.0 * trials * trials)))
    lo = max(0.0, (center - half) * 100.0)
    hi = min(100.0, (center + half) * 100.0)
    return round(lo, 2), round(hi, 2)


def is_win(sig: FuturesSignalRecord) -> bool:
    return sig.outcome in ("WIN_TP1", "WIN_TP2")


def is_loss(sig: FuturesSignalRecord) -> bool:
    return sig.outcome == "LOSS_SL"


def is_breakeven(sig: FuturesSignalRecord) -> bool:
    return sig.outcome == "BREAKEVEN"


def is_resolved_trade(sig: FuturesSignalRecord) -> bool:
    return is_win(sig) or is_loss(sig) or is_breakeven(sig)


def signal_net_r(sig: FuturesSignalRecord) -> float:
    return float(sig.realized_net_r if sig.realized_net_r is not None else (sig.realized_r or 0.0))


def signal_gross_r(sig: FuturesSignalRecord) -> float:
    return float(sig.realized_r or 0.0)


def _rank_band(score: float) -> str:
    if score >= 75:
        return "75-100"
    if score >= 60:
        return "60-74"
    if score >= 45:
        return "45-59"
    return "0-44"


def _effective_mode(sig: FuturesSignalRecord) -> str:
    sm = (getattr(sig, "source_mode", None) or "").upper()
    if sm in ("BACKTEST", "SHADOW", "PAPER", "DEMO"):
        return sm
    em = (sig.execution_mode or "").upper()
    if "DEMO" in em and sig.execution_eligible:
        return "DEMO"
    if "PAPER" in em:
        return "PAPER"
    if "BACKTEST" in em:
        return "BACKTEST"
    return "SHADOW"


def _completed_groups_of_10(resolved_ordered: list[FuturesSignalRecord]) -> list[dict[str, Any]]:
    groups: list[dict[str, Any]] = []
    full_groups = len(resolved_ordered) // 10
    for idx in range(full_groups):
        chunk = resolved_ordered[idx * 10 : (idx + 1) * 10]
        gw = sum(1 for s in chunk if is_win(s))
        gl = sum(1 for s in chunk if is_loss(s))
        gb = sum(1 for s in chunk if is_breakeven(s))
        rs = [signal_net_r(s) for s in chunk]
        groups.append({
            "group": idx + 1,
            "count": 10,
            "wins": gw,
            "losses": gl,
            "breakeven": gb,
            "win_rate_pct": round(gw / (gw + gl) * 100.0, 2) if (gw + gl) > 0 else None,
            "profitable_of_10": gw,
            "net_r_sum": round(sum(rs), 4),
            "start_utc": chunk[0].closed_at_utc or chunk[0].generation_timestamp_utc,
            "end_utc": chunk[-1].closed_at_utc or chunk[-1].generation_timestamp_utc,
        })
    return groups


def compute_bucket_metrics(sigs: list[FuturesSignalRecord]) -> dict[str, Any]:
    """Compute exact Phase 3 performance metrics with zero synthetic sentinels."""
    ordered = sorted(sigs, key=lambda s: s.closed_at_utc or s.generation_timestamp_utc)
    total = len(sigs)
    n_long = sum(1 for s in sigs if s.direction == FuturesSignalDirection.LONG)
    n_short = sum(1 for s in sigs if s.direction == FuturesSignalDirection.SHORT)
    n_wait = sum(1 for s in sigs if s.direction == FuturesSignalDirection.WAIT)
    actionable = n_long + n_short

    wins = [s for s in ordered if is_win(s)]
    losses = [s for s in ordered if is_loss(s)]
    breakevens = [s for s in ordered if is_breakeven(s)]
    resolved = [s for s in ordered if is_resolved_trade(s)]
    expired = [s for s in sigs if s.outcome == "EXPIRED" or s.lifecycle_state == FuturesSignalLifecycle.EXPIRED]
    invalidated = [s for s in sigs if s.outcome == "INVALIDATED" or s.lifecycle_state == FuturesSignalLifecycle.INVALIDATED]
    cancelled = [s for s in sigs if s.outcome == "CANCELLED" or s.lifecycle_state == FuturesSignalLifecycle.CANCELLED]
    rejected = [s for s in sigs if s.lifecycle_state == FuturesSignalLifecycle.REJECTED]
    validated = [
        s for s in sigs
        if s.lifecycle_state in (
            FuturesSignalLifecycle.VALIDATED,
            FuturesSignalLifecycle.ACTIVE,
            FuturesSignalLifecycle.TP1_HIT,
            FuturesSignalLifecycle.TP2_HIT,
            FuturesSignalLifecycle.SL_HIT,
        )
    ]
    active = [s for s in sigs if s.lifecycle_state in (FuturesSignalLifecycle.ACTIVE, FuturesSignalLifecycle.TP1_HIT)]
    unresolved = [s for s in sigs if s.outcome == "UNRESOLVED"]

    wl_denom = len(wins) + len(losses)
    wr = round((len(wins) / wl_denom) * 100.0, 2) if wl_denom > 0 else None
    ci_lo, ci_hi = wilson_ci_95(len(wins), wl_denom)

    res_n = len(resolved)
    prof_per_10 = round((len(wins) / res_n) * 10.0, 2) if res_n > 0 else None
    loss_per_10 = round((len(losses) / res_n) * 10.0, 2) if res_n > 0 else None
    be_per_10 = round((len(breakevens) / res_n) * 10.0, 2) if res_n > 0 else None

    net_rs = [signal_net_r(s) for s in resolved]
    gross_rs = [signal_gross_r(s) for s in resolved]
    win_rs = [signal_net_r(s) for s in wins]
    loss_rs = [signal_net_r(s) for s in losses]

    gross_profit_r = round(sum(r for r in net_rs if r > 0), 4)
    gross_loss_r = round(abs(sum(r for r in net_rs if r < 0)), 4)
    net_pnl_r = round(sum(net_rs), 4) if resolved else None
    gross_pnl_r = round(sum(gross_rs), 4) if resolved else None

    if not resolved:
        pf = None
        pf_status = PF_NO_TRADES_LABEL
    elif gross_loss_r <= 1e-9:
        pf = None
        pf_status = PF_NO_LOSSES_LABEL if gross_profit_r > 0 else "UNDEFINED — ZERO PNL"
    else:
        pf = round(gross_profit_r / gross_loss_r, 3)
        pf_status = "DEFINED"

    exp_r = round(sum(net_rs) / res_n, 4) if res_n > 0 else None
    avg_win_r = round(sum(win_rs) / len(win_rs), 4) if win_rs else None
    avg_loss_r = round(sum(loss_rs) / len(loss_rs), 4) if loss_rs else None

    eq = peak = max_dd = 0.0
    for r in net_rs:
        eq += r
        peak = max(peak, eq)
        max_dd = max(max_dd, peak - eq)

    holds = [float(s.holding_minutes) for s in resolved if s.holding_minutes is not None]
    avg_hold = round(sum(holds) / len(holds), 1) if holds else None

    act_sigs = [s for s in sigs if s.direction != FuturesSignalDirection.WAIT]
    fees_sum = round(sum(s.estimated_fee_bps for s in act_sigs), 2)
    slip_sum = round(sum(s.estimated_slippage_bps for s in act_sigs), 2)
    fund_sum = round(sum(s.estimated_funding_bps for s in act_sigs), 2)
    cost_sum = round(sum(s.estimated_total_cost_bps for s in act_sigs), 2)

    return {
        "total_signals": total,
        "total": total,  # compat alias
        "actionable_signals": actionable,
        "long_signals": n_long,
        "long": n_long,
        "short_signals": n_short,
        "short": n_short,
        "wait_signals": n_wait,
        "wait": n_wait,
        "validated_signals": len(validated),
        "rejected_signals": len(rejected),
        "active_signals": len(active),
        "unresolved_signals": len(unresolved),
        "expired_signals": len(expired),
        "invalidated_signals": len(invalidated),
        "cancelled_signals": len(cancelled),
        "resolved_trades": res_n,
        "resolved_signals": res_n,
        "wins": len(wins),
        "losses": len(losses),
        "breakeven": len(breakevens),
        "win_rate_denominator": wl_denom,
        "win_rate_formula": "wins / (wins + losses) * 100",
        "win_rate_pct": wr,
        "wilson_ci_95": {"low_pct": ci_lo, "high_pct": ci_hi},
        "profitable_per_10": prof_per_10,
        "losses_per_10": loss_per_10,
        "breakeven_per_10": be_per_10,
        "full_10_sample_available": res_n >= 10,
        "completed_groups_of_10": _completed_groups_of_10(resolved),
        "gross_profit_r": gross_profit_r if resolved else None,
        "gross_loss_r": gross_loss_r if resolved else None,
        "gross_pnl_r": gross_pnl_r,
        "net_pnl_r": net_pnl_r,
        "profit_factor": pf,
        "profit_factor_status": pf_status,
        "expectancy_net_r": exp_r,
        "avg_r_multiple": exp_r,
        "avg_win_r": avg_win_r,
        "avg_loss_r": avg_loss_r,
        "max_drawdown_r": round(max_dd, 4) if resolved else None,
        "avg_holding_minutes": avg_hold,
        "fees_bps_sum": fees_sum,
        "slippage_bps_sum": slip_sum,
        "funding_bps_sum": fund_sum,
        "estimated_costs_bps_sum": cost_sum,
    }


def _window_slice(label: str, resolved_ordered: list[FuturesSignalRecord], target_n: int | None) -> dict[str, Any]:
    subset = resolved_ordered[-target_n:] if (target_n is not None and len(resolved_ordered) > target_n) else list(resolved_ordered)
    m = compute_bucket_metrics(subset)
    t_start = (subset[0].closed_at_utc or subset[0].generation_timestamp_utc) if subset else None
    t_end = (subset[-1].closed_at_utc or subset[-1].generation_timestamp_utc) if subset else None
    full_ok = True if target_n is None else len(subset) >= target_n
    return {
        "label": label,
        "target_window": target_n,
        "full_window_available": full_ok,
        "sample_note": (
            f"Showing actual smaller sample ({len(subset)} resolved; full {target_n}-signal window not yet available)."
            if (target_n is not None and not full_ok)
            else f"{len(subset)} resolved signal(s)."
        ),
        "window_start_utc": t_start,
        "window_end_utc": t_end,
        "resolved_signals": m["resolved_signals"],
        "wins": m["wins"],
        "losses": m["losses"],
        "breakeven": m["breakeven"],
        "win_rate_pct": m["win_rate_pct"],
        "wilson_ci_95": m["wilson_ci_95"],
        "profitable_per_10": m["profitable_per_10"],
        "losses_per_10": m["losses_per_10"],
        "breakeven_per_10": m["breakeven_per_10"],
        "profit_factor": m["profit_factor"],
        "profit_factor_status": m["profit_factor_status"],
        "expectancy_net_r": m["expectancy_net_r"],
        "net_pnl_r": m["net_pnl_r"],
        "completed_groups_of_10": m["completed_groups_of_10"],
    }


def build_ten_signal_view(sigs: list[FuturesSignalRecord]) -> dict[str, Any]:
    """Answer 'Out of 10 resolved signals, how many were profitable?' truthfully."""
    resolved = sorted(
        [s for s in sigs if is_resolved_trade(s)],
        key=lambda s: s.closed_at_utc or s.generation_timestamp_utc,
    )
    long_res = [s for s in resolved if s.direction == FuturesSignalDirection.LONG]
    short_res = [s for s in resolved if s.direction == FuturesSignalDirection.SHORT]
    return {
        "formula": "profitable_per_10 = wins / resolved * 10; win_rate = wins / (wins + losses) * 100",
        "data_source": "SQLite cf_signals (SHADOW/DEMO separated; unresolved excluded)",
        "last_10": _window_slice("Last 10 Resolved", resolved, 10),
        "last_50": _window_slice("Last 50 Resolved", resolved, 50),
        "last_100": _window_slice("Last 100 Resolved", resolved, 100),
        "all_time": _window_slice("All-Time Resolved", resolved, None),
        "long_only": _window_slice("LONG Resolved", long_res, None),
        "short_only": _window_slice("SHORT Resolved", short_res, None),
        "disclaimer": "Never mixes unresolved, WAIT, expired, or invalidated signals into win/loss counts.",
    }


def calibrate_probability_model(
    sigs: list[FuturesSignalRecord],
    *,
    min_floor: int = MIN_CALIBRATION_FLOOR,
    promoted_min: int = PROMOTED_CALIBRATION_MIN,
) -> dict[str, Any]:
    """Chronological Platt scaling calibration with Brier score, log loss & reliability diagram."""
    wl = sorted(
        [s for s in sigs if is_win(s) or is_loss(s)],
        key=lambda s: s.closed_at_utc or s.generation_timestamp_utc,
    )
    n = len(wl)
    n_wins = sum(1 for s in wl if is_win(s))
    n_losses = n - n_wins
    obs_wr = round(n_wins / n * 100.0, 2) if n > 0 else None
    ci_lo, ci_hi = wilson_ci_95(n_wins, n)

    base = {
        "model_version": PROB_MODEL_VERSION,
        "method": "Platt Scaling (chronological logistic regression on generation-time rank_score)",
        "sample_size": n,
        "wins": n_wins,
        "losses": n_losses,
        "min_floor_required": min_floor,
        "promoted_min_required": promoted_min,
        "observed_win_rate_pct": obs_wr,
        "wilson_ci_95": {"low_pct": ci_lo, "high_pct": ci_hi},
        "train_size": 0,
        "holdout_size": 0,
        "brier_score": None,
        "log_loss": None,
        "reliability_diagram": [],
        "calibrated_probability_available": False,
    }

    if n < min_floor:
        return {
            **base,
            "status": "UNAVAILABLE",
            "display": WIN_PROB_UNAVAILABLE,
            "reason": f"Only {n} resolved win/loss shadow signal(s) persisted (minimum calibration eligibility floor is {min_floor}; promotion requires {promoted_min}+ plus Brier check).",
        }

    # Chronological 60% train / 40% calibration holdout (zero leakage)
    split = int(n * 0.60)
    train_s = wl[:split]
    test_s = wl[split:]
    y_train = [1 if is_win(s) else 0 for s in train_s]
    y_test = [1 if is_win(s) else 0 for s in test_s]
    base["train_size"] = len(train_s)
    base["holdout_size"] = len(test_s)

    if len(set(y_train)) < 2 or len(set(y_test)) < 2 or min(y_train.count(0), y_train.count(1)) < 3:
        return {
            **base,
            "status": "UNAVAILABLE",
            "display": WIN_PROB_UNAVAILABLE,
            "reason": "Insufficient class diversity across chronological train/holdout splits to fit Platt scaling reliably.",
        }

    try:
        import numpy as np
        from sklearn.linear_model import LogisticRegression
        from sklearn.metrics import brier_score_loss, log_loss

        X_train = np.array([[float(s.rank_score) / 100.0] for s in train_s], dtype=np.float64)
        X_test = np.array([[float(s.rank_score) / 100.0] for s in test_s], dtype=np.float64)
        clf = LogisticRegression(alpha=1.0, solver="lbfgs")
        clf.fit(X_train, np.array(y_train, dtype=np.int32))
        probs = np.clip(clf.predict_proba(X_test)[:, 1], 1e-5, 1.0 - 1e-5)

        brier = round(float(brier_score_loss(y_test, probs)), 4)
        base_rate = float(np.mean(y_train))
        brier_ref = round(float(brier_score_loss(y_test, np.full(len(y_test), base_rate))), 4)
        bss = round((1.0 - (brier / brier_ref)) if brier_ref > 1e-12 else 0.0, 4)
        ll = round(float(log_loss(y_test, probs, labels=[0, 1])), 4)

        bins: list[dict[str, Any]] = []
        edges = [0.0, 0.2, 0.4, 0.6, 0.8, 1.01]
        for b0, b1 in zip(edges[:-1], edges[1:], strict=True):
            idxs = [i for i, p in enumerate(probs) if b0 <= float(p) < b1]
            if not idxs:
                continue
            avg_p = round(float(np.mean([probs[i] for i in idxs])), 4)
            act_f = round(float(np.mean([y_test[i] for i in idxs])), 4)
            bins.append({
                "bin": f"{int(b0*100)}-{int(min(1.0, b1)*100)}%",
                "count": len(idxs),
                "avg_predicted_prob": avg_p,
                "actual_win_freq": act_f,
            })

        coef = float(clf.coef_[0][0])
        intercept = float(clf.intercept_[0])
        if n >= promoted_min and brier < 0.25 and bss > 0.0:
            status = "CALIBRATED"
            avail = True
            display = "CALIBRATED"
            reason = (
                f"Chronological holdout Brier={brier} (< ref {brier_ref}, BSS={bss:+.4f}), "
                f"log_loss={ll}, n={n}."
            )
        else:
            status = "CALIBRATED_PROBABILITY_UNAVAILABLE" if n >= promoted_min else "PRELIMINARY_CALIBRATION"
            avail = False
            display = WIN_PROB_UNAVAILABLE
            reason = (
                f"Calibration skill gate failed (n={n}/{promoted_min}, Brier={brier}, ref={brier_ref}, "
                f"BSS={bss:+.4f}; requires BSS > 0 vs train base rate). Do not rely on raw score as win probability."
            )

        return {
            **base,
            "status": status,
            "display": display,
            "reason": reason,
            "brier_score": brier,
            "brier_ref": brier_ref,
            "brier_skill_score": bss,
            "log_loss": ll,
            "reliability_diagram": bins,
            "calibrated_probability_available": avail,
            "platt_params": {"coef": round(coef, 6), "intercept": round(intercept, 6)},
        }
    except Exception as exc:
        return {
            **base,
            "status": "UNAVAILABLE",
            "display": WIN_PROB_UNAVAILABLE,
            "reason": f"Calibration engine error: {str(exc)[:140]}",
        }


def predict_calibrated_prob(calibration: dict[str, Any], rank_score: float) -> float | None:
    """Return calibrated probability (0..1) ONLY when model status is CALIBRATED."""
    if calibration.get("status") != "CALIBRATED" or not calibration.get("calibrated_probability_available"):
        return None
    params = calibration.get("platt_params") or {}
    coef = params.get("coef")
    intercept = params.get("intercept")
    if coef is None or intercept is None:
        return None
    z = float(coef) * (float(rank_score) / 100.0) + float(intercept)
    z = max(-30.0, min(30.0, z))
    return round(1.0 / (1.0 + math.exp(-z)), 4)


def classify_strategy_status(
    live_metrics: dict[str, Any],
    val_rows: list[dict[str, Any]],
    *,
    requires_derivatives_or_of: bool = False,
) -> str:
    """Honest Phase 5 classification — never promotes on win rate alone."""
    if requires_derivatives_or_of and (not val_rows or all(v.get("status") == "NOT_TESTED_NEEDS_DERIVATIVES" for v in val_rows)):
        return "NOT_TESTED_NEEDS_DERIVATIVES"
    if not val_rows:
        return "SHADOW_ONLY" if live_metrics.get("total_signals", 0) > 0 else "INSUFFICIENT_SAMPLE"

    statuses = {str(v.get("status") or "") for v in val_rows}
    if "VALIDATED_OOS" in statuses:
        return "VALIDATED_OOS"
    if "FRAGILE_STRESS" in statuses:
        return "FRAGILE_STRESS"

    # Check if any run has positive OOS expectancy despite small sample
    pos_small = any(
        (v.get("oos_expectancy_r") is not None and float(v["oos_expectancy_r"]) > 0 and int(v.get("oos_trades") or 0) > 0)
        for v in val_rows
    )
    neg_adequate = any(
        (v.get("status") == "NEGATIVE_EXPECTANCY")
        for v in val_rows
    )
    if neg_adequate:
        return "NEGATIVE_EXPECTANCY"
    if pos_small:
        return "POSITIVE_BUT_INSUFFICIENT_SAMPLE"
    if "NOT_TESTED_NEEDS_DERIVATIVES" in statuses and len(statuses) == 1:
        return "NOT_TESTED_NEEDS_DERIVATIVES"
    return "INSUFFICIENT_SAMPLE"


def build_strategy_leaderboard(
    strategy_ids: list[str],
    strategy_meta: dict[str, dict[str, Any]],
    sigs: list[FuturesSignalRecord],
    validations: list[dict[str, Any]],
    calibration: dict[str, Any],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for sid in strategy_ids:
        s_sigs = [s for s in sigs if s.strategy_id == sid]
        lm = compute_bucket_metrics(s_sigs)
        v_rows = [v for v in validations if v.get("strategy_id") == sid]
        meta = strategy_meta.get(sid) or {}
        req_d = bool(meta.get("requires_derivatives") or meta.get("requires_orderflow"))
        cls_status = classify_strategy_status(lm, v_rows, requires_derivatives_or_of=req_d)

        # Aggregate historical backtest metrics across tested symbols (transparent averages)
        tested = [v for v in v_rows if int(v.get("oos_trades") or 0) > 0]
        oos_tot = sum(int(v.get("oos_trades") or 0) for v in tested)
        avg_oos_exp = round(sum(float(v["oos_expectancy_r"]) for v in tested if v.get("oos_expectancy_r") is not None) / len(tested), 4) if tested else None
        wf_tested = [v for v in v_rows if ((v.get("walk_forward_combined") or {}).get("trades") or 0) > 0]
        avg_wf_exp = round(sum(float(v["walk_forward_combined"]["expectancy_r"]) for v in wf_tested if v["walk_forward_combined"].get("expectancy_r") is not None) / len(wf_tested), 4) if wf_tested else None
        s15_tested = [v for v in v_rows if ((v.get("stress") or {}).get("stress_15_6_2") or {}).get("expectancy_r") is not None]
        avg_s15 = round(sum(float(v["stress"]["stress_15_6_2"]["expectancy_r"]) for v in s15_tested) / len(s15_tested), 4) if s15_tested else None
        s20_tested = [v for v in v_rows if ((v.get("stress") or {}).get("stress_20_10_3") or {}).get("expectancy_r") is not None]
        avg_s20 = round(sum(float(v["stress"]["stress_20_10_3"]["expectancy_r"]) for v in s20_tested) / len(s20_tested), 4) if s20_tested else None
        dd_vals = [float(v["oos_max_dd_pct"]) for v in tested if v.get("oos_max_dd_pct") is not None]
        max_bt_dd_r = round(max(dd_vals), 3) if dd_vals else None
        validated_count = sum(1 for v in v_rows if v.get("status") == "VALIDATED_OOS")

        rows.append({
            "strategy_id": sid,
            "version": meta.get("version", "1.0.0"),
            "classification": cls_status,
            "validated_runs": validated_count,
            "validation_runs_total": len(v_rows),
            "requires_derivatives_or_of": req_d,
            # Live SHADOW metrics
            "total_signals_generated": lm["total_signals"],
            "actionable_signals": lm["actionable_signals"],
            "resolved_signals": lm["resolved_signals"],
            "wins": lm["wins"],
            "losses": lm["losses"],
            "breakeven": lm["breakeven"],
            "win_rate_pct": lm["win_rate_pct"],
            "wilson_ci_95": lm["wilson_ci_95"],
            "profitable_per_10": lm["profitable_per_10"],
            "profit_factor": lm["profit_factor"],
            "profit_factor_status": lm["profit_factor_status"],
            "expectancy_net_r": lm["expectancy_net_r"],
            "avg_r_multiple": lm["avg_r_multiple"],
            "max_drawdown_r": lm["max_drawdown_r"],
            "estimated_costs_bps_sum": lm["estimated_costs_bps_sum"],
            # Historical validation metrics (clearly separated from SHADOW!)
            "backtest_oos_trades_total": oos_tot,
            "backtest_avg_oos_expectancy_r": avg_oos_exp,
            "backtest_avg_wf_expectancy_r": avg_wf_exp,
            "backtest_avg_stress_15x_r": avg_s15,
            "backtest_avg_stress_20x_r": avg_s20,
            "backtest_max_dd_r": max_bt_dd_r,
            "calibration_status": calibration.get("status", "UNAVAILABLE"),
        })

    # Rank VALIDATED_OOS first, NEVER promote unvalidated strategies above validated ones
    rank_order = {
        "VALIDATED_OOS": 0,
        "FRAGILE_STRESS": 1,
        "POSITIVE_BUT_INSUFFICIENT_SAMPLE": 2,
        "SHADOW_ONLY": 3,
        "INSUFFICIENT_SAMPLE": 4,
        "NOT_TESTED_NEEDS_DERIVATIVES": 5,
        "NEGATIVE_EXPECTANCY": 6,
        "SUSPENDED": 7,
    }
    rows.sort(key=lambda r: (rank_order.get(r["classification"], 9), -(r["backtest_avg_oos_expectancy_r"] if r["backtest_avg_oos_expectancy_r"] is not None else -99.0), -r["resolved_signals"]))
    return rows


def group_signals_by(sigs: list[FuturesSignalRecord], key_fn: Any) -> dict[str, dict[str, Any]]:
    buckets: dict[str, list[FuturesSignalRecord]] = {}
    for s in sigs:
        k = str(key_fn(s))
        buckets.setdefault(k, []).append(s)
    return {k: compute_bucket_metrics(arr) for k, arr in sorted(buckets.items())}


def rank_band_for_signal(sig: FuturesSignalRecord) -> str:
    return _rank_band(sig.rank_score)


def execution_mode_for_signal(sig: FuturesSignalRecord) -> str:
    return _effective_mode(sig)
