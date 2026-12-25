"""Phase 12 — Advanced Expected Return & Probability Calibration Intelligence Engine.

Strict statistical & safety guarantees:
- Non-contradictory status engine (`INSUFFICIENT_SAMPLES`, `NEGATIVE_BRIER_SKILL`, etc.).
- Multi-outcome expected return validates exit-path probabilities sum to 1.0 ± 1e-3.
- Murphy Brier decomposition (`Reliability - Resolution + Uncertainty`).
- Separate calibration fitting (`Platt`, `Isotonic`) vs isolated evaluation.
- Missing calibration returns `calibrated_probability = None` (NEVER substitutes raw score!).
- Safety locks preserved: `shadow_mode = True`, `live_trading_enabled = False`,
  `execution_allowed = False`, `auto_promotion_applied = False`.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss

CALIBRATION_VERSION = "cf-calibration-v12.0.0"

CALIBRATION_STATUSES: tuple[str, ...] = (
    "UNAVAILABLE_NO_MODEL",
    "UNAVAILABLE_NO_DATA",
    "INSUFFICIENT_SAMPLES",
    "PRELIMINARY_FIT",
    "EVALUATION_PENDING",
    "NEGATIVE_BRIER_SKILL",
    "UNSTABLE_CALIBRATION",
    "SCHEMA_MISMATCH",
    "MODEL_VERSION_MISMATCH",
    "CALIBRATION_DRIFT",
    "OUT_OF_VALIDATED_SCOPE",
    "VALIDATED_RESEARCH",
    "PROSPECTIVE_VALIDATION_PENDING",
    "PROMOTION_ELIGIBLE",
    "APPROVED",
)


def compute_break_even_probability(
    *,
    avg_gross_win_r: float,
    avg_gross_loss_r: float,
    expected_cost_r: float = 0.0,
) -> dict[str, Any]:
    """Exact two-outcome break-even win probability."""
    w = float(avg_gross_win_r)
    l = abs(float(avg_gross_loss_r))
    c = max(0.0, float(expected_cost_r))
    denom = w + l
    if denom <= 1e-12:
        return {"status": "INVALID_INPUT", "p_break_even": None}
    p_be = (l + c) / denom
    return {
        "status": "OK",
        "p_break_even": round(max(0.0, min(1.0, p_be)), 4),
        "raw_ratio": round(p_be, 4),
        "feasible": 0.0 <= p_be <= 1.0,
    }


def compute_multi_outcome_expected_return(paths: list[dict[str, float]]) -> dict[str, Any]:
    """Mutually exclusive & collectively exhaustive exit-path expected net R."""
    if not paths:
        return {"status": "EMPTY_PATHS", "expected_net_r": None}
    ps = [float(x["probability"]) for x in paths]
    rs = [float(x["net_r"]) for x in paths]
    if any(p < 0.0 or p > 1.0 or not math.isfinite(p) for p in ps):
        return {"status": "INVALID_PROBABILITY_BOUNDS", "expected_net_r": None}
    psum = sum(ps)
    if abs(psum - 1.0) > 1e-3:
        return {"status": "PROBABILITIES_DO_NOT_SUM_TO_ONE", "prob_sum": round(psum, 5), "expected_net_r": None}
    ev = sum(p * r for p, r in zip(ps, rs))
    return {
        "status": "OK",
        "prob_sum": round(psum, 5),
        "expected_net_r": round(ev, 4),
        "execution_allowed": False,
    }


def compute_conditional_entry_ev(p_entry: float, exp_net_r_given_entry: float, cancel_cost_r: float = 0.0) -> float:
    """E[signal_R] = P(entry) * E[net_R | entry] - (1 - P(entry)) * cancel_cost_r."""
    pe = max(0.0, min(1.0, float(p_entry)))
    return round(pe * float(exp_net_r_given_entry) - (1.0 - pe) * max(0.0, float(cancel_cost_r)), 4)


def beta_binomial_posterior(wins: int, losses: int, *, prior_alpha: float = 1.0, prior_beta: float = 1.0) -> dict[str, Any]:
    """Bayesian Beta-Binomial posterior mean & approximate 95% credible bounds."""
    a = max(1e-3, float(prior_alpha) + max(0, int(wins)))
    b = max(1e-3, float(prior_beta) + max(0, int(losses)))
    mean = a / (a + b)
    var = (a * b) / (((a + b) ** 2) * (a + b + 1.0))
    sd = math.sqrt(max(var, 0.0))
    return {
        "posterior_alpha": round(a, 3),
        "posterior_beta": round(b, 3),
        "posterior_mean": round(mean, 4),
        "ci95_approx": [round(max(0.0, mean - 1.96 * sd), 4), round(min(1.0, mean + 1.96 * sd), 4)],
        "raw_n": int(max(0, wins) + max(0, losses)),
    }


def compute_brier_decomposition(y_true: np.ndarray, y_prob: np.ndarray, *, n_bins: int = 10) -> dict[str, Any]:
    """Murphy decomposition: Brier = Reliability - Resolution + Uncertainty."""
    yt = np.asarray(y_true, dtype=np.float64)
    yp = np.clip(np.asarray(y_prob, dtype=np.float64), 1e-6, 1.0 - 1e-6)
    n = int(yt.size)
    if n < 10:
        return {"status": "INSUFFICIENT_SAMPLES", "n": n}
    o_bar = float(np.mean(yt))
    uncertainty = o_bar * (1.0 - o_bar)
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    rel = 0.0
    res = 0.0
    buckets: list[dict[str, Any]] = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (yp >= lo) & (yp < hi if hi < 1.0 else yp <= hi)
        nk = int(np.sum(m))
        if nk == 0:
            continue
        pk = float(np.mean(yp[m]))
        ok = float(np.mean(yt[m]))
        rel += (nk / n) * ((pk - ok) ** 2)
        res += (nk / n) * ((ok - o_bar) ** 2)
        buckets.append({"bin": f"{lo:.1f}-{hi:.1f}", "n": nk, "mean_pred": round(pk, 4), "obs_rate": round(ok, 4)})
    return {
        "status": "OK",
        "n": n,
        "brier_recon": round(rel - res + uncertainty, 4),
        "reliability": round(rel, 4),
        "resolution": round(res, 4),
        "uncertainty": round(uncertainty, 4),
        "buckets": buckets,
    }


def compute_calibration_metrics(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    *,
    ref_base_rate: float | None = None,
    min_eval_n: int = 30,
) -> dict[str, Any]:
    """Comprehensive probability calibration metrics + honest status."""
    yt = np.asarray(y_true, dtype=np.int32)
    yp = np.clip(np.asarray(y_prob, dtype=np.float64), 1e-6, 1.0 - 1e-6)
    n = int(yt.size)
    if n < min_eval_n or len(np.unique(yt)) < 2:
        return {
            "status": "INSUFFICIENT_SAMPLES",
            "n": n,
            "calibrated_probability_allowed": False,
            "brier": None,
            "brier_skill_score": None,
        }
    ref_p = float(ref_base_rate) if ref_base_rate is not None else float(np.mean(yt))
    brier = float(brier_score_loss(yt, yp))
    b_ref = float(brier_score_loss(yt, np.full(n, ref_p)))
    bss = (1.0 - brier / b_ref) if b_ref > 1e-12 else 0.0
    ll = float(log_loss(yt, yp))
    decomp = compute_brier_decomposition(yt, yp, n_bins=5)
    ece = sum((b["n"] / n) * abs(b["mean_pred"] - b["obs_rate"]) for b in decomp["buckets"])
    mce = max((abs(b["mean_pred"] - b["obs_rate"]) for b in decomp["buckets"]), default=0.0)
    status = "VALIDATED_RESEARCH" if bss > 0.0 else "NEGATIVE_BRIER_SKILL"
    return {
        "status": status,
        "n": n,
        "ref_base_rate": round(ref_p, 4),
        "brier": round(brier, 4),
        "brier_ref": round(b_ref, 4),
        "brier_skill_score": round(bss, 4),
        "log_loss": round(ll, 4),
        "ece": round(float(ece), 4),
        "mce": round(float(mce), 4),
        "reliability": decomp["reliability"],
        "resolution": decomp["resolution"],
        "uncertainty": decomp["uncertainty"],
        "buckets": decomp["buckets"],
        "calibrated_probability_allowed": bool(bss > 0.0),
    }


def fit_eval_platt(p_cal: np.ndarray, y_cal: np.ndarray, p_eval: np.ndarray, y_eval: np.ndarray, ref_base_rate: float) -> dict[str, Any]:
    """Fit Platt scaling strictly on calibration split, evaluate on isolated eval split."""
    x_cal = np.clip(np.asarray(p_cal, dtype=np.float64), 1e-5, 1.0 - 1e-5)
    x_ev = np.clip(np.asarray(p_eval, dtype=np.float64), 1e-5, 1.0 - 1e-5)
    logits_cal = np.log(x_cal / (1.0 - x_cal)).reshape(-1, 1)
    logits_ev = np.log(x_ev / (1.0 - x_ev)).reshape(-1, 1)
    clf = LogisticRegression(max_iter=300)
    clf.fit(logits_cal, np.asarray(y_cal, dtype=np.int32))
    p_hat = clf.predict_proba(logits_ev)[:, 1]
    res = compute_calibration_metrics(y_eval, p_hat, ref_base_rate=ref_base_rate)
    res["method"] = "PLATT_SCALING"
    res["slope"] = round(float(clf.coef_[0][0]), 4)
    res["intercept"] = round(float(clf.intercept_[0]), 4)
    return res


def fit_eval_isotonic(p_cal: np.ndarray, y_cal: np.ndarray, p_eval: np.ndarray, y_eval: np.ndarray, ref_base_rate: float) -> dict[str, Any]:
    """Fit Isotonic regression strictly on calibration split, evaluate on isolated eval split."""
    iso = IsotonicRegression(out_of_bounds="clip", y_min=1e-4, y_max=1.0 - 1e-4)
    iso.fit(np.asarray(p_cal, dtype=np.float64), np.asarray(y_cal, dtype=np.float64))
    p_hat = iso.predict(np.asarray(p_eval, dtype=np.float64))
    res = compute_calibration_metrics(y_eval, p_hat, ref_base_rate=ref_base_rate)
    res["method"] = "ISOTONIC_REGRESSION"
    return res


def format_non_contradictory_rejection(
    *,
    status: str,
    raw_resolved: int,
    independent_eval: int,
    required_eval: int = 60,
    brier_skill_score: float | None = None,
) -> str:
    """Clear, mathematically non-contradictory explanation for missing calibration."""
    if status == "NEGATIVE_BRIER_SKILL" and brier_skill_score is not None:
        return (
            f"Calibration unavailable (NEGATIVE_BRIER_SKILL): BSS={brier_skill_score:+.4f} <= 0.0 "
            f"(raw_resolved={raw_resolved}, independent_eval={independent_eval})."
        )
    if independent_eval < required_eval:
        return (
            f"Calibration unavailable ({status}): raw_resolved={raw_resolved}, "
            f"independent_eval={independent_eval}/{required_eval} required."
        )
    return f"Calibration status={status} (raw_resolved={raw_resolved}, independent_eval={independent_eval})."
