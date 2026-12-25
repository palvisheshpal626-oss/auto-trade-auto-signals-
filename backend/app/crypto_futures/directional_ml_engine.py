"""Phase 08 — Specialized LONG & SHORT Causal Machine Learning Prediction Engine.

Reuses verified components from Phases 01–07:
- `causal_pattern_engine._atr_array`
- `mtf_intelligence._ema`
- `regime_intelligence._compute_efficiency_ratio`, `_compute_choppiness_index`, `_compute_adx_di`

Strict causal & safety guarantees:
- Dimensionless, strictly causal 16-feature vector (`cf-features-v8.0.0`) with zero raw-price bias.
- Conservative triple-barrier labeling: intrabar SL+TP touch resolves to SL (`ambiguous_intrabar=True`).
- Separate LONG and SHORT training, evaluation, and calibration (never mirrored!).
- Calibration returns `CALIBRATION_UNAVAILABLE` if `n_cal < 30` or `brier_skill_score <= 0`.
- Delayed-feedback online learning queue enforces `training_ts_ms >= outcome_available_ts_ms`
  and prevents duplicate reward attribution.
- Safety locks preserved: `shadow_mode = True`, `live_trading_enabled = False`,
  `execution_allowed = False`, `auto_promotion_applied = False`.
"""
from __future__ import annotations

import hashlib
import math
from typing import Any

import numpy as np
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    log_loss,
    roc_auc_score,
)

from app.crypto_futures.causal_pattern_engine import _atr_array
from app.crypto_futures.mtf_intelligence import _ema
from app.crypto_futures.regime_intelligence import (
    _compute_adx_di,
    _compute_choppiness_index,
    _compute_efficiency_ratio,
)

ML_ENGINE_VERSION = "cf-directional-ml-v8.0.0"
FEATURE_SCHEMA_VERSION = "cf-features-v8.0.0"
MIN_REWARD_RISK = 1.80

FEATURE_NAMES_V8: tuple[str, ...] = (
    "log_ret_1",
    "log_ret_5",
    "log_ret_12",
    "body_ratio",
    "upper_wick_ratio",
    "lower_wick_ratio",
    "ema21_sep_pct",
    "ema50_sep_pct",
    "ema21_slope_pct",
    "rsi14",
    "adx14",
    "atr_pct",
    "vol_pctile_causal",
    "er20",
    "chop14",
    "rel_vol_20",
)


def build_feature_registry() -> list[dict[str, Any]]:
    """Versioned registry for all 16 causal Phase 08 features."""
    return [
        {
            "feature_id": f"f8_{idx:02d}_{name}",
            "feature_name": name,
            "feature_family": "PRICE_ACTION" if idx < 6 else ("TREND_MOMENTUM" if idx < 11 else "VOL_REGIME_FLOW"),
            "feature_version": FEATURE_SCHEMA_VERSION,
            "source_provider": "binance_futures_public",
            "causality_status": "CAUSAL_CLOSED_BAR_ONLY",
            "missing_value_policy": "REJECT_ROW_IF_NON_FINITE",
            "normalization_method": "DIMENSIONLESS_RATIO_OR_PCT",
        }
        for idx, name in enumerate(FEATURE_NAMES_V8)
    ]


def _rsi_last(closes: np.ndarray, period: int = 14) -> float:
    if len(closes) < period + 2:
        return 50.0
    d = np.diff(closes[-(period * 3 + 2) :])
    g = np.where(d > 0, d, 0.0)
    l = np.where(d < 0, -d, 0.0)
    ag = float(np.mean(g[:period]))
    al = float(np.mean(l[:period]))
    for i in range(period, len(g)):
        ag = (ag * (period - 1) + g[i]) / period
        al = (al * (period - 1) + l[i]) / period
    if al <= 1e-12:
        return 100.0
    return float(100.0 - (100.0 / (1.0 + ag / al)))


def extract_causal_feature_vector(
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    vols: np.ndarray,
) -> np.ndarray | None:
    """Extract the 16-element causal dimensionless feature vector at the LAST bar."""
    n = len(closes)
    if n < 60:
        return None
    c = float(closes[-1])
    o = float(opens[-1])
    h = float(highs[-1])
    l = float(lows[-1])
    if c <= 0 or float(closes[-2]) <= 0 or float(closes[-6]) <= 0 or float(closes[-13]) <= 0:
        return None

    rng = max(h - l, 1e-12)
    body = (c - o) / rng
    u_wick = (h - max(o, c)) / rng
    l_wick = (min(o, c) - l) / rng

    lr1 = math.log(c / float(closes[-2]))
    lr5 = math.log(c / float(closes[-6]))
    lr12 = math.log(c / float(closes[-13]))

    ema21 = _ema(closes[-80:], 21)
    ema50 = _ema(closes[-120:], 50)
    e21 = float(ema21[-1])
    e50 = float(ema50[-1])
    e21_prev = float(ema21[-6]) if len(ema21) >= 6 else e21
    e21_sep = (c - e21) / max(c, 1e-12) * 100.0
    e50_sep = (e21 - e50) / max(c, 1e-12) * 100.0
    e21_slope = (e21 - e21_prev) / max(abs(e21_prev), 1e-12) * 100.0

    rsi14 = _rsi_last(closes, 14)
    adx14, _, _ = _compute_adx_di(highs[-60:], lows[-60:], closes[-60:], 14)
    atr_arr = _atr_array(highs[-120:], lows[-120:], closes[-120:], 14)
    atr_last = float(atr_arr[-1]) if np.isfinite(atr_arr[-1]) else 0.0
    atr_pct = atr_last / max(c, 1e-12) * 100.0
    atr_pct_hist = np.where((closes[-120:] > 0) & np.isfinite(atr_arr), atr_arr / closes[-120:] * 100.0, 0.0)
    vol_pctile = float(np.mean(atr_pct_hist <= atr_pct) * 100.0)

    er20 = _compute_efficiency_ratio(closes[-40:], 20)
    chop14 = _compute_choppiness_index(highs[-30:], lows[-30:], closes[-30:], 14)
    v_mean = float(np.mean(vols[-21:-1]))
    rel_vol = float(vols[-1] / max(v_mean, 1e-12)) if v_mean > 0 else 1.0

    vec = np.array([
        lr1, lr5, lr12, body, u_wick, l_wick,
        e21_sep, e50_sep, e21_slope, rsi14, adx14,
        atr_pct, vol_pctile, er20, chop14, rel_vol,
    ], dtype=np.float64)
    if not np.all(np.isfinite(vec)):
        return None
    return vec


def label_triple_barrier_economic(
    *,
    direction: str,
    entry_price: float,
    sl_price: float,
    tp_price: float,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    start_idx: int,
    max_hold_bars: int = 36,
    cost_bps_round_trip: float = 15.0,
    be_tolerance_r: float = 0.05,
) -> dict[str, Any]:
    """Conservative causal triple-barrier labeler with MAE/MFE & intrabar ambiguity handling."""
    risk = (entry_price - sl_price) if direction == "LONG" else (sl_price - entry_price)
    if entry_price <= 0 or risk <= 0 or direction not in ("LONG", "SHORT"):
        return {"status": "INVALID_GEOMETRY"}

    n = len(closes)
    end_idx = min(n, start_idx + max_hold_bars)
    if start_idx >= end_idx:
        return {"status": "UNRESOLVED"}

    gross_r: float | None = None
    barrier = "TIME_EXIT"
    ambiguous = False
    exit_idx = end_idx - 1
    mae_r = 0.0
    mfe_r = 0.0

    for j in range(start_idx, end_idx):
        hi_j = float(highs[j])
        lo_j = float(lows[j])
        if direction == "LONG":
            fav = (hi_j - entry_price) / risk
            adv = (entry_price - lo_j) / risk
            hit_sl = lo_j <= sl_price
            hit_tp = hi_j >= tp_price
        else:
            fav = (entry_price - lo_j) / risk
            adv = (hi_j - entry_price) / risk
            hit_sl = hi_j >= sl_price
            hit_tp = lo_j <= tp_price

        if fav > mfe_r:
            mfe_r = fav
        if adv > mae_r:
            mae_r = adv

        if hit_sl and hit_tp:
            # Conservative rule: NEVER assume TP hit before SL inside ambiguous candle!
            ambiguous = True
            gross_r = -1.0
            barrier = "STOP_LOSS_AMBIGUOUS_INTRABAR"
            exit_idx = j
            break
        if hit_sl:
            gross_r = -1.0
            barrier = "STOP_LOSS"
            exit_idx = j
            break
        if hit_tp:
            gross_r = ((tp_price - entry_price) / risk) if direction == "LONG" else ((entry_price - tp_price) / risk)
            barrier = "TAKE_PROFIT"
            exit_idx = j
            break

    if gross_r is None:
        lc = float(closes[exit_idx])
        gross_r = ((lc - entry_price) / risk) if direction == "LONG" else ((entry_price - lc) / risk)

    cost_r = cost_bps_round_trip / ((risk / entry_price) * 10_000.0)
    net_r = float(gross_r - cost_r)
    if net_r > be_tolerance_r:
        outcome = "WIN"
        y_bin = 1
    elif net_r < -be_tolerance_r:
        outcome = "LOSS"
        y_bin = 0
    else:
        outcome = "BREAK_EVEN"
        y_bin = 0

    return {
        "status": "RESOLVED",
        "direction": direction,
        "barrier": barrier,
        "ambiguous_intrabar": ambiguous,
        "exit_idx": exit_idx,
        "gross_r": round(float(gross_r), 4),
        "cost_r": round(float(cost_r), 4),
        "net_r": round(net_r, 4),
        "economic_outcome": outcome,
        "y_economic_win": y_bin,
        "mae_r": round(float(mae_r), 4),
        "mfe_r": round(float(mfe_r), 4),
    }


def evaluate_probabilistic_metrics(y_true: np.ndarray, y_prob: np.ndarray, net_r: np.ndarray | None = None) -> dict[str, Any]:
    """Compute ROC-AUC, PR-AUC, Brier, BSS vs base rate, LogLoss, ECE, and optional Top-20% R."""
    yt = np.asarray(y_true, dtype=np.int32)
    yp = np.clip(np.asarray(y_prob, dtype=np.float64), 1e-6, 1.0 - 1e-6)
    n = int(yt.size)
    if n < 10 or len(np.unique(yt)) < 2:
        return {"status": "INSUFFICIENT_CLASSES", "n": n}

    base_p = float(np.mean(yt))
    brier = float(brier_score_loss(yt, yp))
    brier_ref = float(brier_score_loss(yt, np.full(n, base_p)))
    bss = (1.0 - brier / brier_ref) if brier_ref > 1e-12 else 0.0

    # Expected Calibration Error (5 quantile-uniform bins)
    edges = np.linspace(0.0, 1.0, 6)
    ece = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (yp >= lo) & (yp < hi if hi < 1.0 else yp <= hi)
        if np.any(m):
            ece += (float(np.sum(m)) / n) * abs(float(np.mean(yp[m])) - float(np.mean(yt[m])))

    out: dict[str, Any] = {
        "status": "OK",
        "n": n,
        "base_rate": round(base_p, 4),
        "roc_auc": round(float(roc_auc_score(yt, yp)), 4),
        "pr_auc": round(float(average_precision_score(yt, yp)), 4),
        "brier": round(brier, 4),
        "brier_base": round(brier_ref, 4),
        "brier_skill_score": round(float(bss), 4),
        "log_loss": round(float(log_loss(yt, yp)), 4),
        "ece": round(float(ece), 4),
        "calibration_status": "CALIBRATED_POSITIVE_SKILL" if (n >= 30 and bss > 0.0) else "CALIBRATION_UNAVAILABLE",
    }
    if net_r is not None and len(net_r) == n:
        r_arr = np.asarray(net_r, dtype=np.float64)
        k20 = max(1, int(n * 0.20))
        top_idx = np.argsort(-yp)[:k20]
        out["all_exp_r"] = round(float(np.mean(r_arr)), 4)
        out["top20_n"] = int(k20)
        out["top20_wr_pct"] = round(float(np.mean(yt[top_idx]) * 100.0), 2)
        out["top20_exp_r"] = round(float(np.mean(r_arr[top_idx])), 4)
    return out


class DelayedFeedbackQueue:
    """Strictly causal delayed-feedback queue for online learning (River)."""

    def __init__(self) -> None:
        self._pending: dict[str, dict[str, Any]] = {}
        self._learned_ids: set[str] = set()

    def enqueue_prediction(self, signal_id: str, features: dict[str, float], prediction_ts_ms: int) -> bool:
        if signal_id in self._learned_ids or signal_id in self._pending:
            return False
        self._pending[signal_id] = {
            "features": dict(features),
            "prediction_ts_ms": int(prediction_ts_ms),
        }
        return True

    def learn_if_available(
        self,
        *,
        signal_id: str,
        y_binary: int,
        outcome_available_ts_ms: int,
        current_training_ts_ms: int,
        river_model: Any,
    ) -> str:
        if signal_id in self._learned_ids:
            return "DUPLICATE_SKIPPED"
        if signal_id not in self._pending:
            return "UNKNOWN_SIGNAL_ID"
        if int(current_training_ts_ms) < int(outcome_available_ts_ms):
            return "DELAYED_NOT_YET_AVAILABLE"
        rec = self._pending.pop(signal_id)
        if int(outcome_available_ts_ms) < rec["prediction_ts_ms"]:
            return "CAUSALITY_VIOLATION_REJECTED"
        river_model.learn_one(rec["features"], int(y_binary))
        self._learned_ids.add(signal_id)
        return "LEARNED_ONCE"

    @property
    def pending_count(self) -> int:
        return len(self._pending)

    @property
    def learned_count(self) -> int:
        return len(self._learned_ids)


def resolve_directional_ml_conflict(
    long_pred: dict[str, Any] | None,
    short_pred: dict[str, Any] | None,
) -> dict[str, Any]:
    """Never subtract P(LONG) - P(SHORT); return WAIT on unresolved directional conflicts."""
    l_ok = bool(long_pred and long_pred.get("qualification_status") == "RESEARCH_CANDIDATE")
    s_ok = bool(short_pred and short_pred.get("qualification_status") == "RESEARCH_CANDIDATE")
    if l_ok and s_ok:
        return {
            "actionable_status": "CONFLICT_WAIT",
            "selected_direction": "WAIT",
            "reason": "Both LONG and SHORT passed research criteria; outcomes are non-complementary.",
            "long_preserved": long_pred,
            "short_preserved": short_pred,
            "execution_allowed": False,
        }
    if l_ok:
        return {"actionable_status": "SHADOW_LONG_CANDIDATE", "selected_direction": "LONG", "selected": long_pred, "execution_allowed": False}
    if s_ok:
        return {"actionable_status": "SHADOW_SHORT_CANDIDATE", "selected_direction": "SHORT", "selected": short_pred, "execution_allowed": False}
    return {"actionable_status": "NO_QUALIFIED_OPPORTUNITY", "selected_direction": "WAIT", "execution_allowed": False}


def build_prediction_payload(
    *,
    instrument: str,
    timeframe: str,
    direction: str,
    model_id: str,
    model_version: str,
    decision_ts_utc: str,
    raw_prob: float | None,
    calibrated_prob: float | None,
    calibration_status: str,
    expected_net_r: float | None,
    predicted_mae: float | None = None,
    predicted_mfe: float | None = None,
    uncertainty_status: str = "HIGH_UNCERTAINTY",
    rejection_reasons: list[str] | None = None,
) -> dict[str, Any]:
    """Typed Phase 08 prediction output schema with explicit safety locks."""
    pid = f"p8-{hashlib.sha256(f'{instrument}|{timeframe}|{direction}|{model_id}|{decision_ts_utc}'.encode()).hexdigest()[:12]}"
    return {
        "prediction_id": pid,
        "engine_version": ML_ENGINE_VERSION,
        "instrument": instrument.upper(),
        "provider": "binance_futures_public",
        "market_type": "PERPETUAL",
        "timeframe": timeframe.upper(),
        "direction": direction.upper(),
        "model_id": model_id,
        "model_version": model_version,
        "feature_schema_version": FEATURE_SCHEMA_VERSION,
        "decision_timestamp": decision_ts_utc,
        "raw_model_probability": round(float(raw_prob), 4) if raw_prob is not None else None,
        "calibrated_probability": round(float(calibrated_prob), 4) if calibrated_prob is not None else None,
        "calibration_status": calibration_status,
        "expected_net_r": round(float(expected_net_r), 4) if expected_net_r is not None else None,
        "predicted_mae": round(float(predicted_mae), 4) if predicted_mae is not None else None,
        "predicted_mfe": round(float(predicted_mfe), 4) if predicted_mfe is not None else None,
        "uncertainty_status": uncertainty_status,
        "qualification_status": "RESEARCH_ONLY",
        "execution_permission": "SHADOW_ONLY",
        "execution_allowed": False,
        "shadow_mode": True,
        "rejection_reasons": list(rejection_reasons or []),
    }
