"""Phase 06 — Unified Causal Market Regime Detection & Adaptive Condition Intelligence.

Reuses verified components from Phases 01–05:
- `causal_pattern_engine._atr_array`
- `mtf_intelligence._ema`
- `smc_intelligence.analyze_smc` (optional structural context)
- `orderflow_intelligence.summarize_orderflow_state` (optional live orderflow context)

Strict causal guarantees:
- All rolling percentiles, EWMA variance, GARCH(1,1) fits, OOD baselines, ADWIN drift
  updates, and HMM forward-filtered posteriors P(s_t | x_{1..t}) use ONLY data at or
  before decision index `t`.
- HMM forward-backward smoothing (`predict_proba` on full sequence) and Viterbi decoding
  are NEVER used for live/decision-time inference.
- Hysteresis transition logic suppresses single-bar whipsaw label flipping.
- Explicit `UNCERTAIN` root-cause reasons separate data defects from genuine market ambiguity.
- Safety locks: `is_win_probability = False`, `execution_allowed = False`.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from app.crypto_futures.causal_pattern_engine import _atr_array
from app.crypto_futures.mtf_intelligence import _ema

REGIME_ENGINE_VERSION = "cf-causal-regime-v6.0.0"

PRIMARY_REGIME_LABELS: tuple[str, ...] = (
    "DATA_UNAVAILABLE",
    "STALE_MARKET_DATA",
    "INSUFFICIENT_HISTORY",
    "OUT_OF_DISTRIBUTION_STRESS",
    "EXTREME_VOLATILITY_EXPANSION",
    "STRONG_TREND_UP",
    "STRONG_TREND_DOWN",
    "TREND_UP",
    "TREND_DOWN",
    "VOLATILITY_COMPRESSION",
    "CHOPPY_WHIPSAW",
    "RANGING_ACCUMULATION_OR_BALANCE",
    "DERIVATIVES_CROWDED_LONG",
    "DERIVATIVES_CROWDED_SHORT",
    "TRANSITION_REVERSAL_WATCH",
    "CONFLICTED_REGIME",
    "UNCERTAIN",
)

UNCERTAIN_REASONS: tuple[str, ...] = (
    "MISSING_DATA",
    "STALE_DATA",
    "INSUFFICIENT_HISTORY",
    "LOW_POSTERIOR_CONFIDENCE",
    "CONFLICTING_FEATURES",
    "OUT_OF_DISTRIBUTION",
    "GENUINE_MARKET_UNCERTAINTY",
)


def _compute_efficiency_ratio(closes: np.ndarray, period: int = 20) -> float:
    """Kaufman Efficiency Ratio in [0, 1] at the last bar."""
    if len(closes) < period + 1:
        return 0.0
    net = abs(float(closes[-1]) - float(closes[-1 - period]))
    path = float(np.sum(np.abs(np.diff(closes[-1 - period :]))))
    return float(net / path) if path > 1e-12 else 0.0


def _compute_choppiness_index(
    highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, period: int = 14
) -> float:
    """Choppiness Index in [0, 100]: >61.8 choppy/ranging, <38.2 trending."""
    if len(closes) < period + 1:
        return 50.0
    atr1 = _atr_array(highs, lows, closes, 1)
    tr_sum = float(np.nansum(atr1[-period:]))
    hi_max = float(np.max(highs[-period:]))
    lo_min = float(np.min(lows[-period:]))
    rng = hi_max - lo_min
    if rng <= 1e-12 or tr_sum <= 1e-12:
        return 50.0
    val = 100.0 * math.log10(tr_sum / rng) / math.log10(float(period))
    return float(max(0.0, min(100.0, val)))


def _compute_adx_di(
    highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, period: int = 14
) -> tuple[float, float, float]:
    """Causal Wilder ADX, +DI, -DI at the last bar."""
    n = len(closes)
    if n < period * 2 + 2:
        return 0.0, 0.0, 0.0
    up_move = np.diff(highs)
    dn_move = -np.diff(lows)
    plus_dm = np.where((up_move > dn_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((dn_move > up_move) & (dn_move > 0), dn_move, 0.0)
    tr = np.maximum(
        highs[1:] - lows[1:],
        np.maximum(np.abs(highs[1:] - closes[:-1]), np.abs(lows[1:] - closes[:-1])),
    )

    def _wilder(arr: np.ndarray, p: int) -> np.ndarray:
        out = np.zeros_like(arr, dtype=np.float64)
        out[p - 1] = float(np.sum(arr[:p]))
        for i in range(p, len(arr)):
            out[i] = out[i - 1] - (out[i - 1] / p) + arr[i]
        return out

    tr_s = _wilder(tr, period)
    p_dm_s = _wilder(plus_dm, period)
    m_dm_s = _wilder(minus_dm, period)
    with np.errstate(divide="ignore", invalid="ignore"):
        p_di = np.where(tr_s > 1e-12, 100.0 * p_dm_s / tr_s, 0.0)
        m_di = np.where(tr_s > 1e-12, 100.0 * m_dm_s / tr_s, 0.0)
        dx = np.where((p_di + m_di) > 1e-12, 100.0 * np.abs(p_di - m_di) / (p_di + m_di), 0.0)
    adx = np.zeros_like(dx)
    start = period * 2 - 2
    if start < len(dx):
        adx[start] = float(np.mean(dx[period - 1 : start + 1]))
        for i in range(start + 1, len(dx)):
            adx[i] = ((adx[i - 1] * (period - 1)) + dx[i]) / period
    return float(adx[-1]), float(p_di[-1]), float(m_di[-1])


def _compute_ewma_vol(log_returns: np.ndarray, lam: float = 0.94) -> float:
    """Strictly causal EWMA volatility (per-bar std)."""
    if len(log_returns) < 5:
        return 0.0
    var = float(np.var(log_returns[: min(20, len(log_returns))]))
    for r in log_returns:
        var = lam * var + (1.0 - lam) * float(r * r)
    return float(math.sqrt(max(var, 0.0)))


def _compute_garch_forecast(log_returns: np.ndarray, *, enabled: bool = False) -> dict[str, Any]:
    """Optional causal GARCH(1,1) 1-step-ahead volatility forecast with safe fallback."""
    if not enabled:
        return {"status": "SKIPPED_DISABLED", "forecast_vol_pct": None}
    if len(log_returns) < 120:
        return {"status": "INSUFFICIENT_HISTORY", "forecast_vol_pct": None}
    try:
        from arch import arch_model  # type: ignore

        scaled = np.asarray(log_returns[-400:], dtype=np.float64) * 100.0
        if float(np.std(scaled)) < 1e-6:
            return {"status": "FLAT_SERIES", "forecast_vol_pct": 0.0}
        am = arch_model(scaled, vol="Garch", p=1, q=1, mean="Zero", dist="normal", rescale=False)
        res = am.fit(disp="off", show_warning=False)
        fvar = float(res.forecast(horizon=1, reindex=False).variance.values[-1, 0])
        return {
            "status": "OK",
            "model": "GARCH(1,1)",
            "forecast_vol_pct": round(math.sqrt(max(fvar, 0.0)), 4),
            "alpha": round(float(res.params.get("alpha[1]", 0.0)), 4),
            "beta": round(float(res.params.get("beta[1]", 0.0)), 4),
        }
    except Exception as exc:
        return {"status": "MODEL_UNAVAILABLE", "forecast_vol_pct": None, "error": type(exc).__name__}


def _causal_adwin_drift(log_returns: np.ndarray) -> dict[str, Any]:
    """Run River ADWIN strictly forward on realized log returns."""
    if len(log_returns) < 30:
        return {"status": "INSUFFICIENT_HISTORY", "drift_detected": False, "drift_count": 0}
    try:
        from river.drift import ADWIN  # type: ignore

        adwin = ADWIN(delta=0.002)
        drifts: list[int] = []
        for idx, r in enumerate(log_returns):
            adwin.update(float(abs(r)))
            if adwin.drift_detected:
                drifts.append(idx)
        return {
            "status": "OK",
            "drift_detected": bool(drifts and drifts[-1] >= len(log_returns) - 10),
            "drift_count": len(drifts),
            "last_drift_index": drifts[-1] if drifts else None,
        }
    except Exception as exc:
        return {"status": "MODEL_UNAVAILABLE", "drift_detected": False, "error": type(exc).__name__}


def _log_gaussian_diag_pdf(x: np.ndarray, mean: np.ndarray, var: np.ndarray) -> float:
    safe_v = np.maximum(var, 1e-8)
    diff = x - mean
    return float(-0.5 * np.sum(np.log(2.0 * math.pi * safe_v) + (diff * diff) / safe_v))


def causal_hmm_filtered_posterior(
    features: np.ndarray,
    *,
    n_states: int = 3,
    fit_end: int | None = None,
    seed: int = 42,
) -> dict[str, Any]:
    """Compute strictly forward-filtered HMM posterior P(s_t | x_{1..t}).

    Fits GaussianHMM ONLY on `features[:fit_end]` (causal training prefix; defaults to
    first 60% capped at `len(features)`), then executes a pure forward recursion over
    `0..len(features)-1`. Never runs backward smoothing or Viterbi.
    """
    n = int(features.shape[0])
    if n < 80:
        return {"status": "INSUFFICIENT_HISTORY", "filtered_posterior": None, "max_posterior": None}
    fe = int(fit_end) if fit_end is not None else min(n, max(60, int(n * 0.6)))
    fe = max(60, min(fe, n))
    if np.any(~np.isfinite(features)):
        return {"status": "NON_FINITE_FEATURES", "filtered_posterior": None, "max_posterior": None}
    try:
        from hmmlearn.hmm import GaussianHMM  # type: ignore

        train_x = features[:fe]
        mu = np.mean(train_x, axis=0)
        sd = np.maximum(np.std(train_x, axis=0), 1e-6)
        z_all = (features - mu) / sd
        z_train = z_all[:fe]

        model = GaussianHMM(
            n_components=n_states,
            covariance_type="diag",
            n_iter=60,
            random_state=seed,
            tol=1e-3,
        )
        model.fit(z_train)
        log_start = np.log(np.maximum(model.startprob_, 1e-12))
        log_trans = np.log(np.maximum(model.transmat_, 1e-12))
        means = np.asarray(model.means_, dtype=np.float64)
        # hmmlearn diag covars: shape (n_states, n_features, n_features) or (n_states, n_features)
        raw_cov = np.asarray(model.covars_, dtype=np.float64)
        if raw_cov.ndim == 3:
            diag_var = np.diagonal(raw_cov, axis1=1, axis2=2)
        else:
            diag_var = raw_cov

        # Pure forward pass: alpha_t = P(s_t | x_{1..t})
        emit0 = np.array([_log_gaussian_diag_pdf(z_all[0], means[k], diag_var[k]) for k in range(n_states)])
        log_alpha = log_start + emit0
        log_alpha -= float(np.max(log_alpha))
        alpha = np.exp(log_alpha)
        alpha /= float(np.sum(alpha))

        for t in range(1, n):
            emit_t = np.array([_log_gaussian_diag_pdf(z_all[t], means[k], diag_var[k]) for k in range(n_states)])
            prev_log = np.log(np.maximum(alpha, 1e-300))
            next_log = np.empty(n_states, dtype=np.float64)
            for k in range(n_states):
                m_vec = prev_log + log_trans[:, k]
                m_max = float(np.max(m_vec))
                next_log[k] = emit_t[k] + m_max + math.log(float(np.sum(np.exp(m_vec - m_max))))
            next_log -= float(np.max(next_log))
            alpha = np.exp(next_log)
            alpha /= float(np.sum(alpha))

        # Order states deterministically by mean volatility feature (column 1 if available)
        vol_col = 1 if means.shape[1] > 1 else 0
        order = np.argsort(means[:, vol_col])
        ordered_post = [round(float(alpha[idx]), 4) for idx in order]
        state_names = ("LOW_VOL_STATE", "MID_VOL_STATE", "HIGH_VOL_STATE") if n_states == 3 else tuple(f"STATE_{i}" for i in range(n_states))
        dom_pos = int(np.argmax(ordered_post))
        return {
            "status": "OK",
            "mode": "CAUSAL_FORWARD_FILTERED_ONLY",
            "fit_end_index": fe,
            "filtered_posterior": {state_names[i]: ordered_post[i] for i in range(len(ordered_post))},
            "dominant_state": state_names[dom_pos],
            "max_posterior": float(ordered_post[dom_pos]),
        }
    except Exception as exc:
        return {"status": "MODEL_UNAVAILABLE", "filtered_posterior": None, "max_posterior": None, "error": type(exc).__name__}


def apply_transition_hysteresis(
    raw_labels: list[str],
    *,
    min_confirm_bars: int = 3,
) -> dict[str, Any]:
    """Suppress single-bar regime flicker using causal confirmation hysteresis."""
    if not raw_labels:
        return {"confirmed_labels": [], "raw_flips": 0, "confirmed_flips": 0}
    confirm_n = max(1, int(min_confirm_bars))
    active = raw_labels[0]
    candidate: str | None = None
    streak = 0
    confirmed: list[str] = [active]
    raw_flips = 0
    conf_flips = 0

    for i in range(1, len(raw_labels)):
        lbl = raw_labels[i]
        if lbl != raw_labels[i - 1]:
            raw_flips += 1
        if lbl == active:
            candidate = None
            streak = 0
        else:
            if lbl == candidate:
                streak += 1
            else:
                candidate = lbl
                streak = 1
            if streak >= confirm_n:
                active = lbl
                candidate = None
                streak = 0
                conf_flips += 1
        confirmed.append(active)

    return {
        "confirmed_labels": confirmed,
        "active_label": active,
        "pending_candidate": candidate,
        "pending_streak": streak,
        "min_confirm_bars": confirm_n,
        "raw_flips": raw_flips,
        "confirmed_flips": conf_flips,
    }


def classify_market_regime(
    *,
    symbol: str,
    timeframe: str,
    candles: list[dict[str, Any]],
    funding_rate: float | None = None,
    basis_bps: float | None = None,
    spread_bps: float | None = None,
    taker_buy_ratio: float | None = None,
    is_stale: bool = False,
    enable_garch: bool = False,
    enable_hmm: bool = True,
    hmm_fit_end: int | None = None,
    min_bars: int = 60,
    provider: str = "binance_futures_public",
) -> dict[str, Any]:
    """Produce a full multidimensional causal regime assessment at the latest closed bar."""
    tf = timeframe.upper()
    sym = symbol.upper()
    uncertain_reasons: list[str] = []

    if not candles:
        return _empty_regime(sym, tf, provider, "DATA_UNAVAILABLE", ["MISSING_DATA"])
    if is_stale:
        return _empty_regime(sym, tf, provider, "STALE_MARKET_DATA", ["STALE_DATA"])
    if len(candles) < min_bars:
        return _empty_regime(sym, tf, provider, "INSUFFICIENT_HISTORY", ["INSUFFICIENT_HISTORY"])

    highs = np.array([float(c["high"]) for c in candles], dtype=np.float64)
    lows = np.array([float(c["low"]) for c in candles], dtype=np.float64)
    closes = np.array([float(c["close"]) for c in candles], dtype=np.float64)
    vols = np.array([float(c.get("volume", 0.0)) for c in candles], dtype=np.float64)

    if np.any(closes <= 0) or np.any(~np.isfinite(closes)):
        return _empty_regime(sym, tf, provider, "DATA_UNAVAILABLE", ["MISSING_DATA"])

    ema21 = _ema(closes, 21)
    ema50 = _ema(closes, 50)
    atr14 = _atr_array(highs, lows, closes, 14)
    c_last = float(closes[-1])
    e21 = float(ema21[-1])
    e50 = float(ema50[-1])
    e21_prev = float(ema21[-6]) if len(ema21) >= 6 else e21
    atr_last = float(atr14[-1]) if np.isfinite(atr14[-1]) else 0.0

    atr_pct_series = np.where((closes > 0) & np.isfinite(atr14), atr14 / closes * 100.0, 0.0)
    atr_pct = float(atr_pct_series[-1])
    log_rets = np.diff(np.log(np.maximum(closes, 1e-12)))

    # Causal rolling percentile of ATR% against past window (strictly <= t)
    lookback = min(len(atr_pct_series), 200)
    hist_atr = atr_pct_series[-lookback:]
    vol_pctile = float(np.mean(hist_atr <= atr_pct) * 100.0) if lookback > 10 else 50.0
    ewma_vol_pct = _compute_ewma_vol(log_rets, lam=0.94) * 100.0

    er20 = _compute_efficiency_ratio(closes, 20)
    chop14 = _compute_choppiness_index(highs, lows, closes, 14)
    adx14, plus_di, minus_di = _compute_adx_di(highs, lows, closes, 14)
    sep_pct = (e21 - e50) / max(c_last, 1e-12) * 100.0
    slope_pct = (e21 - e21_prev) / max(abs(e21_prev), 1e-12) * 100.0

    # Flip frequency of close vs EMA21 over last 20 bars
    recent_side = closes[-20:] >= ema21[-20:]
    flip_rate = float(np.mean(recent_side[1:] != recent_side[:-1])) if len(recent_side) >= 2 else 0.0

    # Dimension A: Direction
    bull_votes = int(c_last > e21) + int(e21 > e50) + int(slope_pct > 0.05) + int(plus_di > minus_di)
    bear_votes = int(c_last < e21) + int(e21 < e50) + int(slope_pct < -0.05) + int(minus_di > plus_di)
    if bull_votes == 4 and adx14 >= 25.0:
        dim_dir = "STRONG_BULLISH_TREND"
    elif bull_votes >= 3 and sep_pct > 0.15:
        dim_dir = "BULLISH_TREND"
    elif bear_votes == 4 and adx14 >= 25.0:
        dim_dir = "STRONG_BEARISH_TREND"
    elif bear_votes >= 3 and sep_pct < -0.15:
        dim_dir = "BEARISH_TREND"
    elif bull_votes == 2 and bear_votes == 2:
        dim_dir = "CONFLICTED"
    elif er20 < 0.22 and chop14 >= 55.0:
        dim_dir = "SIDEWAYS_RANGE"
    else:
        dim_dir = "WEAK_BULLISH_DRIFT" if bull_votes > bear_votes else "WEAK_BEARISH_DRIFT"

    # Dimension B: Structure
    if flip_rate >= 0.30 and chop14 >= 60.0:
        dim_struct = "CHOPPY_WHIPSAW"
    elif er20 >= 0.45 and adx14 >= 25.0:
        dim_struct = "IMPULSIVE_BULLISH" if bull_votes >= bear_votes else "IMPULSIVE_BEARISH"
    elif chop14 >= 58.0 or er20 < 0.20:
        dim_struct = "RANGE_BOUND"
    elif abs(bull_votes - bear_votes) <= 1 and abs(slope_pct) > 0.08:
        dim_struct = "TRANSITION_REVERSAL"
    else:
        dim_struct = "RANGE_BOUND"

    # Dimension C: Volatility
    if vol_pctile >= 96.0 or atr_pct >= 4.0:
        dim_vol = "EXTREME_STRESS"
    elif vol_pctile >= 82.0:
        dim_vol = "HIGH_VOL_EXPANSION"
    elif vol_pctile >= 65.0:
        dim_vol = "ELEVATED_VOL"
    elif vol_pctile <= 18.0:
        dim_vol = "COMPRESSION"
    elif vol_pctile <= 35.0:
        dim_vol = "LOW_VOL"
    else:
        dim_vol = "NORMAL_VOL"

    # Dimension D: Liquidity
    if spread_bps is None:
        dim_liq = "UNAVAILABLE"
    elif spread_bps > 8.0:
        dim_liq = "THIN_OR_WIDE"
    else:
        dim_liq = "DEEP_NORMAL"

    # Dimension E: Participation
    vol_mean = float(np.mean(vols[-30:-1])) if len(vols) > 31 else float(np.mean(vols))
    rel_vol = float(vols[-1] / max(vol_mean, 1e-12)) if vol_mean > 0 else 1.0
    if taker_buy_ratio is not None:
        if taker_buy_ratio >= 0.56:
            dim_part = "BUYER_DOMINATED"
        elif taker_buy_ratio <= 0.44:
            dim_part = "SELLER_DOMINATED"
        else:
            dim_part = "HIGH_PARTICIPATION" if rel_vol >= 1.5 else ("LOW_PARTICIPATION" if rel_vol <= 0.6 else "NORMAL_PARTICIPATION")
    elif vol_mean > 0:
        dim_part = "HIGH_PARTICIPATION" if rel_vol >= 1.5 else ("LOW_PARTICIPATION" if rel_vol <= 0.6 else "NORMAL_PARTICIPATION")
    else:
        dim_part = "UNAVAILABLE"

    # Dimension F: Derivatives
    if funding_rate is None and basis_bps is None:
        dim_deriv = "UNAVAILABLE"
    elif funding_rate is not None and funding_rate * 10_000.0 >= 5.0:
        dim_deriv = "CROWDED_LONG_FUNDING"
    elif funding_rate is not None and funding_rate * 10_000.0 <= -5.0:
        dim_deriv = "CROWDED_SHORT_FUNDING"
    elif basis_bps is not None and abs(basis_bps) >= 25.0:
        dim_deriv = "ELEVATED_BASIS"
    else:
        dim_deriv = "NEUTRAL_FUNDING"

    # Causal OOD detection against past window (excluding current bar!)
    ret_z = atr_z = vol_z = 0.0
    is_ood = False
    if len(log_rets) >= 60:
        base_r = log_rets[-121:-1] if len(log_rets) >= 121 else log_rets[:-1]
        base_a = atr_pct_series[-121:-1] if len(atr_pct_series) >= 121 else atr_pct_series[:-1]
        ret_z = (float(log_rets[-1]) - float(np.mean(base_r))) / max(float(np.std(base_r)), 1e-8)
        atr_z = (atr_pct - float(np.mean(base_a))) / max(float(np.std(base_a)), 1e-8)
        if len(vols) >= 60:
            base_v = vols[-121:-1] if len(vols) >= 121 else vols[:-1]
            vol_z = (float(vols[-1]) - float(np.mean(base_v))) / max(float(np.std(base_v)), 1e-8)
        is_ood = max(abs(ret_z), abs(atr_z), abs(vol_z)) >= 4.0

    # Optional causal HMM forward-filtered posterior & ADWIN drift
    hmm_res: dict[str, Any] = {"status": "SKIPPED_DISABLED", "filtered_posterior": None, "max_posterior": None}
    if enable_hmm and len(log_rets) >= 85:
        feats = np.column_stack([
            log_rets[-min(len(log_rets), 300) :],
            atr_pct_series[-min(len(log_rets), 300) :] / 100.0,
        ])
        hmm_res = causal_hmm_filtered_posterior(feats, n_states=3, fit_end=hmm_fit_end)

    garch_res = _compute_garch_forecast(log_rets, enabled=enable_garch)
    drift_res = _causal_adwin_drift(log_rets[-250:])

    # Deterministic primary label precedence
    if is_ood:
        primary = "OUT_OF_DISTRIBUTION_STRESS"
        uncertain_reasons.append("OUT_OF_DISTRIBUTION")
    elif dim_vol == "EXTREME_STRESS":
        primary = "EXTREME_VOLATILITY_EXPANSION"
    elif dim_dir == "STRONG_BULLISH_TREND":
        primary = "STRONG_TREND_UP"
    elif dim_dir == "STRONG_BEARISH_TREND":
        primary = "STRONG_TREND_DOWN"
    elif dim_dir == "BULLISH_TREND" and dim_struct != "CHOPPY_WHIPSAW":
        primary = "TREND_UP"
    elif dim_dir == "BEARISH_TREND" and dim_struct != "CHOPPY_WHIPSAW":
        primary = "TREND_DOWN"
    elif dim_vol == "COMPRESSION":
        primary = "VOLATILITY_COMPRESSION"
    elif dim_struct == "CHOPPY_WHIPSAW":
        primary = "CHOPPY_WHIPSAW"
    elif dim_deriv == "CROWDED_LONG_FUNDING":
        primary = "DERIVATIVES_CROWDED_LONG"
    elif dim_deriv == "CROWDED_SHORT_FUNDING":
        primary = "DERIVATIVES_CROWDED_SHORT"
    elif dim_struct == "TRANSITION_REVERSAL":
        primary = "TRANSITION_REVERSAL_WATCH"
    elif dim_dir == "SIDEWAYS_RANGE":
        primary = "RANGING_ACCUMULATION_OR_BALANCE"
    elif dim_dir == "CONFLICTED":
        primary = "CONFLICTED_REGIME"
        uncertain_reasons.append("CONFLICTING_FEATURES")
    else:
        primary = "UNCERTAIN"
        uncertain_reasons.append("GENUINE_MARKET_UNCERTAINTY")

    max_post = hmm_res.get("max_posterior")
    if max_post is not None and float(max_post) < 0.55 and "LOW_POSTERIOR_CONFIDENCE" not in uncertain_reasons:
        uncertain_reasons.append("LOW_POSTERIOR_CONFIDENCE")

    # Strategy suitability guidance (analytical only; never forces execution)
    suitability = {
        "trend_following": primary in ("STRONG_TREND_UP", "STRONG_TREND_DOWN", "TREND_UP", "TREND_DOWN"),
        "breakout": primary in ("VOLATILITY_COMPRESSION", "STRONG_TREND_UP", "STRONG_TREND_DOWN"),
        "mean_reversion": primary in ("RANGING_ACCUMULATION_OR_BALANCE", "VOLATILITY_COMPRESSION"),
        "reduce_or_stand_aside": primary in (
            "CHOPPY_WHIPSAW",
            "EXTREME_VOLATILITY_EXPANSION",
            "OUT_OF_DISTRIBUTION_STRESS",
            "CONFLICTED_REGIME",
            "UNCERTAIN",
            "DATA_UNAVAILABLE",
            "STALE_MARKET_DATA",
            "INSUFFICIENT_HISTORY",
        ),
    }

    return {
        "version": REGIME_ENGINE_VERSION,
        "symbol": sym,
        "timeframe": tf,
        "provider": provider,
        "candle_count": len(candles),
        "close_ts_utc": candles[-1].get("timestamp_utc"),
        "primary_regime": primary,
        "uncertain_reasons": uncertain_reasons,
        "dimensions": {
            "direction": dim_dir,
            "structure": dim_struct,
            "volatility": dim_vol,
            "liquidity": dim_liq,
            "participation": dim_part,
            "derivatives": dim_deriv,
            "data_quality": "VALID",
        },
        "metrics": {
            "close_price": round(c_last, 8),
            "ema21": round(e21, 8),
            "ema50": round(e50, 8),
            "ema_sep_pct": round(sep_pct, 4),
            "ema_slope_pct": round(slope_pct, 4),
            "atr_pct": round(atr_pct, 4),
            "vol_percentile_causal": round(vol_pctile, 2),
            "ewma_vol_pct": round(ewma_vol_pct, 4),
            "efficiency_ratio_20": round(er20, 4),
            "choppiness_index_14": round(chop14, 2),
            "adx_14": round(adx14, 2),
            "plus_di_14": round(plus_di, 2),
            "minus_di_14": round(minus_di, 2),
            "ema_flip_rate_20": round(flip_rate, 3),
            "relative_volume": round(rel_vol, 3),
            "bull_votes": bull_votes,
            "bear_votes": bear_votes,
        },
        "ood_check": {
            "is_ood": is_ood,
            "ret_z": round(ret_z, 3),
            "atr_z": round(atr_z, 3),
            "vol_z": round(vol_z, 3),
        },
        "hmm": hmm_res,
        "garch": garch_res,
        "drift": drift_res,
        "strategy_suitability": suitability,
        "is_win_probability": False,
        "execution_allowed": False,
    }


def _empty_regime(sym: str, tf: str, provider: str, label: str, reasons: list[str]) -> dict[str, Any]:
    return {
        "version": REGIME_ENGINE_VERSION,
        "symbol": sym,
        "timeframe": tf,
        "provider": provider,
        "candle_count": 0,
        "close_ts_utc": None,
        "primary_regime": label,
        "uncertain_reasons": reasons,
        "dimensions": {
            "direction": "UNAVAILABLE",
            "structure": "UNAVAILABLE",
            "volatility": "UNAVAILABLE",
            "liquidity": "UNAVAILABLE",
            "participation": "UNAVAILABLE",
            "derivatives": "UNAVAILABLE",
            "data_quality": reasons[0] if reasons else "MISSING_DATA",
        },
        "metrics": {},
        "ood_check": {"is_ood": False},
        "hmm": {"status": "SKIPPED_NO_DATA", "filtered_posterior": None, "max_posterior": None},
        "garch": {"status": "SKIPPED_NO_DATA", "forecast_vol_pct": None},
        "drift": {"status": "SKIPPED_NO_DATA", "drift_detected": False},
        "strategy_suitability": {"reduce_or_stand_aside": True},
        "is_win_probability": False,
        "execution_allowed": False,
    }
