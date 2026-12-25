"""Phase 32: Advanced Directional ML & Return Prediction Engine (non-executing).

Implements causal multi-horizon feature engineering, return/3-class/economic labeling,
label-availability governance, purged chronological splits, calibration governance,
uncertainty estimation, prediction output contract, and grounded MOTI summaries.

Hard safety lock:
- shadow_mode = True
- live_trading_enabled = False
- real_trading_authorized = False
- auto_promotion_applied = False
- execution_allowed = False
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pandas as pd

DIRECTIONAL_ML_VERSION = "cf-directional-ml-v32.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
    "execution_allowed": False,
}

SUPPORTED_HORIZONS_BARS: dict[str, int] = {
    "1h": 1,
    "4h": 4,
    "12h": 12,
    "24h": 24,
    "48h": 48,
}

FEATURE_COLUMNS_V32: list[str] = [
    "ret_1",
    "ret_3",
    "ret_6",
    "ret_12",
    "ret_24",
    "body_ratio",
    "upper_wick_ratio",
    "lower_wick_ratio",
    "hl_range_pct",
    "ema_gap_12_26",
    "ema_gap_26_72",
    "rsi_14",
    "vol_realized_24",
    "vol_realized_72",
    "vol_ratio_24_72",
    "atr_pct_14",
    "rel_volume_24",
    "taker_buy_ratio",
    "zscore_close_24",
    "zscore_close_72",
    "btc_ret_1",
    "btc_ret_24",
    "rel_strength_vs_btc_24",
]


def _rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    return 100.0 - (100.0 / (1.0 + rs))


def build_causal_features(
    df: pd.DataFrame,
    btc_close: pd.Series | None = None,
) -> pd.DataFrame:
    """Build strictly causal OHLCV + taker-flow + cross-market features.

    All operations use only current and past bars (no negative shifts, no centered windows).
    """
    out = pd.DataFrame(index=df.index)
    close = df["close"].astype(float)
    open_ = df["open"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    vol = df["volume"].astype(float)

    hl = (high - low).replace(0.0, np.nan)
    out["ret_1"] = close.pct_change(1)
    out["ret_3"] = close.pct_change(3)
    out["ret_6"] = close.pct_change(6)
    out["ret_12"] = close.pct_change(12)
    out["ret_24"] = close.pct_change(24)

    out["body_ratio"] = (close - open_) / hl
    out["upper_wick_ratio"] = (high - np.maximum(open_, close)) / hl
    out["lower_wick_ratio"] = (np.minimum(open_, close) - low) / hl
    out["hl_range_pct"] = (high - low) / close.replace(0.0, np.nan)

    ema12 = close.ewm(span=12, adjust=False, min_periods=12).mean()
    ema26 = close.ewm(span=26, adjust=False, min_periods=26).mean()
    ema72 = close.ewm(span=72, adjust=False, min_periods=72).mean()
    out["ema_gap_12_26"] = (ema12 - ema26) / close.replace(0.0, np.nan)
    out["ema_gap_26_72"] = (ema26 - ema72) / close.replace(0.0, np.nan)

    out["rsi_14"] = (_rsi(close, 14) - 50.0) / 50.0

    log_ret = np.log(close / close.shift(1).replace(0.0, np.nan))
    vol24 = log_ret.rolling(24, min_periods=24).std()
    vol72 = log_ret.rolling(72, min_periods=72).std()
    out["vol_realized_24"] = vol24
    out["vol_realized_72"] = vol72
    out["vol_ratio_24_72"] = vol24 / vol72.replace(0.0, np.nan)

    prev_close = close.shift(1)
    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    out["atr_pct_14"] = tr.rolling(14, min_periods=14).mean() / close.replace(0.0, np.nan)

    vol_ma24 = vol.rolling(24, min_periods=24).mean()
    out["rel_volume_24"] = vol / vol_ma24.replace(0.0, np.nan)

    if "taker_buy_base_volume" in df.columns:
        tbv = df["taker_buy_base_volume"].astype(float)
        out["taker_buy_ratio"] = (tbv / vol.replace(0.0, np.nan)).clip(0.0, 1.0)
    else:
        out["taker_buy_ratio"] = np.nan

    ma24 = close.rolling(24, min_periods=24).mean()
    sd24 = close.rolling(24, min_periods=24).std().replace(0.0, np.nan)
    ma72 = close.rolling(72, min_periods=72).mean()
    sd72 = close.rolling(72, min_periods=72).std().replace(0.0, np.nan)
    out["zscore_close_24"] = (close - ma24) / sd24
    out["zscore_close_72"] = (close - ma72) / sd72

    if btc_close is not None:
        bc = btc_close.reindex(df.index).astype(float)
        out["btc_ret_1"] = bc.pct_change(1)
        out["btc_ret_24"] = bc.pct_change(24)
        out["rel_strength_vs_btc_24"] = out["ret_24"] - out["btc_ret_24"]
    else:
        out["btc_ret_1"] = out["ret_1"]
        out["btc_ret_24"] = out["ret_24"]
        out["rel_strength_vs_btc_24"] = 0.0

    return out[FEATURE_COLUMNS_V32]


def compute_future_return_labels(
    close: pd.Series,
    horizon_bars: int,
    round_trip_cost_bps: float = 12.0,
    neutral_buffer_bps: float = 15.0,
    open_time_ms: pd.Series | None = None,
    bar_ms: int = 3_600_000,
) -> pd.DataFrame:
    """Compute simple, log, net economic returns, and 3-class direction labels.

    Labels are strictly forward outcomes (never fed into features) and carry
    explicit `outcome_available_ms` timestamps for availability governance.
    """
    if horizon_bars < 1:
        raise ValueError("horizon_bars must be >= 1")
    c = close.astype(float)
    fut = c.shift(-horizon_bars)
    simple_ret = (fut - c) / c.replace(0.0, np.nan)
    log_ret = np.log(fut / c.replace(0.0, np.nan))
    cost = round_trip_cost_bps / 10_000.0
    net_long_ret = simple_ret - cost
    net_short_ret = (-simple_ret) - cost

    thresh = (round_trip_cost_bps + neutral_buffer_bps) / 10_000.0
    dir_3class = np.where(
        simple_ret.isna(),
        np.nan,
        np.where(simple_ret > thresh, 1, np.where(simple_ret < -thresh, -1, 0)),
    )

    econ_long = np.where(
        net_long_ret.isna(),
        "UNRESOLVED",
        np.where(net_long_ret > 0.0, "WIN", np.where(net_long_ret < 0.0, "LOSS", "BREAK_EVEN")),
    )
    econ_short = np.where(
        net_short_ret.isna(),
        "UNRESOLVED",
        np.where(net_short_ret > 0.0, "WIN", np.where(net_short_ret < 0.0, "LOSS", "BREAK_EVEN")),
    )

    out = pd.DataFrame(
        {
            "simple_return": simple_ret,
            "log_return": log_ret,
            "net_long_return": net_long_ret,
            "net_short_return": net_short_ret,
            "y_long_win": (net_long_ret > 0.0).astype(float).where(net_long_ret.notna(), np.nan),
            "y_short_win": (net_short_ret > 0.0).astype(float).where(net_short_ret.notna(), np.nan),
            "direction_3class": dir_3class,
            "economic_outcome_long": econ_long,
            "economic_outcome_short": econ_short,
        },
        index=close.index,
    )
    if open_time_ms is not None:
        ts = open_time_ms.astype("int64")
        out["label_start_ms"] = ts
        out["label_end_ms"] = ts + horizon_bars * bar_ms
        out["outcome_available_ms"] = ts + (horizon_bars + 1) * bar_ms
    return out


def enforce_label_availability(
    df: pd.DataFrame,
    training_cutoff_ms: int,
    avail_col: str = "outcome_available_ms",
) -> pd.DataFrame:
    """Permit training only on rows where outcome_available_timestamp <= training_cutoff_timestamp."""
    if avail_col not in df.columns:
        raise ValueError(f"Missing required column: {avail_col}")
    return df.loc[df[avail_col] <= int(training_cutoff_ms)].copy()


def purged_chronological_splits(
    n_samples: int,
    n_folds: int = 4,
    embargo_bars: int = 24,
    min_train_frac: float = 0.40,
) -> list[dict[str, tuple[int, int]]]:
    """Generate expanding-window purged chronological folds with explicit embargo."""
    if n_samples < 200 or n_folds < 2:
        raise ValueError("Insufficient samples or folds for purged walk-forward split")
    first_val = int(n_samples * min_train_frac)
    rem = n_samples - first_val
    fold_size = rem // n_folds
    if fold_size <= embargo_bars * 2:
        raise ValueError("Fold size too small relative to embargo_bars")

    folds: list[dict[str, tuple[int, int]]] = []
    for f in range(n_folds):
        val_start = first_val + f * fold_size
        val_end = val_start + fold_size if f < n_folds - 1 else n_samples
        train_end = max(0, val_start - embargo_bars)
        cal_size = max(1, (val_end - val_start) // 3)
        cal_start = val_start
        cal_end = val_start + cal_size
        test_start = min(val_end, cal_end + min(embargo_bars, max(1, (val_end - cal_end) // 4)))
        test_end = val_end
        if train_end > 50 and test_end > test_start:
            folds.append(
                {
                    "train": (0, train_end),
                    "calibration": (cal_start, cal_end),
                    "test": (test_start, test_end),
                }
            )
    return folds


def check_quantile_crossing(q10: float, q50: float, q90: float) -> bool:
    """Return True if quantile predictions violate monotonicity (q10 <= q50 <= q90)."""
    return bool((q10 > q50) or (q50 > q90))


def brier_skill_score(y_true: np.ndarray, y_prob: np.ndarray, base_rate: float) -> float:
    """Compute Brier Skill Score vs frozen historical base-rate reference."""
    yt = np.asarray(y_true, dtype=float)
    yp = np.asarray(y_prob, dtype=float)
    brier_model = float(np.mean((yp - yt) ** 2))
    brier_ref = float(np.mean((float(base_rate) - yt) ** 2))
    if brier_ref <= 1e-12:
        return 0.0
    return 1.0 - (brier_model / brier_ref)


def govern_calibrated_probability(
    raw_score: float | None,
    calibrated_prob: float | None,
    bss: float | None,
    sample_count: int,
    min_samples: int = 100,
) -> dict[str, Any]:
    """Enforce probability governance: never substitute raw scores for invalid calibration."""
    if (
        calibrated_prob is None
        or bss is None
        or sample_count < min_samples
        or not math.isfinite(float(calibrated_prob))
        or not math.isfinite(float(bss))
    ):
        return {
            "raw_model_score": None if raw_score is None else round(float(raw_score), 6),
            "calibrated_probability": None,
            "calibration_status": "UNAVAILABLE_INSUFFICIENT_DATA",
        }
    if float(bss) <= 0.0:
        return {
            "raw_model_score": None if raw_score is None else round(float(raw_score), 6),
            "calibrated_probability": None,
            "calibration_status": "INVALID_NEGATIVE_BSS",
        }
    return {
        "raw_model_score": None if raw_score is None else round(float(raw_score), 6),
        "calibrated_probability": round(float(np.clip(calibrated_prob, 0.0, 1.0)), 6),
        "calibration_status": "VALIDATED",
    }


def compute_prediction_uncertainty(member_scores: list[float]) -> dict[str, Any]:
    """Estimate epistemic dispersion across ensemble member scores."""
    vals = [float(x) for x in member_scores if x is not None and math.isfinite(float(x))]
    if len(vals) < 2:
        return {"status": "UNAVAILABLE", "ensemble_std": None, "agreement": None}
    arr = np.asarray(vals, dtype=float)
    std = float(np.std(arr))
    signs = [1 if v > 0.5 else (-1 if v < 0.5 else 0) for v in arr]
    pos_frac = sum(1 for s in signs if s == 1) / len(signs)
    neg_frac = sum(1 for s in signs if s == -1) / len(signs)
    return {
        "status": "ESTIMATED",
        "ensemble_std": round(std, 6),
        "agreement": round(max(pos_frac, neg_frac), 4),
    }


def build_prediction_contract(
    instrument: str,
    prediction_horizon: str,
    feature_timestamp: str,
    raw_long_score: float | None,
    raw_short_score: float | None,
    expected_gross_return: float | None,
    expected_net_return: float | None,
    return_quantiles: dict[str, float] | None,
    long_cal_gov: dict[str, Any],
    short_cal_gov: dict[str, Any],
    uncertainty: dict[str, Any],
    feature_quality_status: str = "OK",
    model_id: str = "phase32_research_bundle",
    venue: str = "BINANCE_FUTURES",
    market_regime: str = "UNKNOWN",
) -> dict[str, Any]:
    """Return strict Phase 32 prediction output contract with execution_allowed=False."""
    now_utc = datetime.now(UTC).isoformat()
    pid_src = f"{instrument}|{prediction_horizon}|{feature_timestamp}|{model_id}|{DIRECTIONAL_ML_VERSION}"
    prediction_id = "pred-" + hashlib.sha256(pid_src.encode("utf-8")).hexdigest()[:12]

    if raw_long_score is not None and raw_short_score is not None:
        if expected_net_return is not None and expected_net_return > 0 and raw_long_score > raw_short_score + 0.05:
            bias = "LONG_RESEARCH_BIAS"
        elif expected_net_return is not None and expected_net_return < 0 and raw_short_score > raw_long_score + 0.05:
            bias = "SHORT_RESEARCH_BIAS"
        else:
            bias = "WAIT_NO_EDGE"
    else:
        bias = "WAIT_UNAVAILABLE"

    rejections: list[str] = ["SHADOW_MODE_EXECUTION_LOCKED"]
    if long_cal_gov["calibrated_probability"] is None and short_cal_gov["calibrated_probability"] is None:
        rejections.append("CALIBRATED_PROBABILITY_UNAVAILABLE")
    if expected_net_return is None or expected_net_return <= 0.0:
        rejections.append("NON_POSITIVE_EXPECTED_NET_RETURN")

    return {
        "prediction_id": prediction_id,
        "instrument": instrument,
        "venue": venue,
        "prediction_timestamp": now_utc,
        "feature_timestamp": feature_timestamp,
        "model_id": model_id,
        "model_version": DIRECTIONAL_ML_VERSION,
        "strategy_version": "phase29-tournament-frozen",
        "market_regime": market_regime,
        "prediction_horizon": prediction_horizon,
        "directional_bias": bias,
        "raw_long_score": long_cal_gov["raw_model_score"],
        "raw_short_score": short_cal_gov["raw_model_score"],
        "calibrated_long_probability": long_cal_gov["calibrated_probability"],
        "calibrated_short_probability": short_cal_gov["calibrated_probability"],
        "expected_gross_return": None if expected_gross_return is None else round(float(expected_gross_return), 6),
        "expected_net_return": None if expected_net_return is None else round(float(expected_net_return), 6),
        "return_quantiles": return_quantiles,
        "expected_adverse_excursion": return_quantiles.get("q10") if return_quantiles else None,
        "expected_favorable_excursion": return_quantiles.get("q90") if return_quantiles else None,
        "target_reachability": None,
        "prediction_uncertainty": uncertainty,
        "calibration_status": {
            "long": long_cal_gov["calibration_status"],
            "short": short_cal_gov["calibration_status"],
        },
        "feature_quality_status": feature_quality_status,
        "qualification_status": "NOT_QUALIFIED_RESEARCH_ONLY",
        "rejection_reasons": rejections,
        "execution_allowed": False,
        "safety_lock": dict(SAFETY_LOCK),
    }


def format_moti_ml_summary(symbol: str, horizon: str, prediction: dict[str, Any]) -> str:
    """Grounded English MOTI summary starting with 'Hi Vishesh!'."""
    bias = prediction.get("directional_bias", "WAIT_UNAVAILABLE")
    cal_l = prediction.get("calibrated_long_probability")
    cal_s = prediction.get("calibrated_short_probability")
    enr = prediction.get("expected_net_return")
    cal_txt = (
        f"calibrated LONG {cal_l:.3f} / SHORT {cal_s:.3f}"
        if cal_l is not None and cal_s is not None
        else "calibrated probabilities unavailable (no validated positive-BSS model)"
    )
    ret_txt = f"{enr * 100:.3f}%" if enr is not None else "unavailable"
    return (
        f"Hi Vishesh! Phase 32 research prediction for {symbol} ({horizon}) is {bias}; "
        f"expected net return is {ret_txt}, with {cal_txt}. "
        f"Live trading remains disabled and no order was placed."
    )


def compute_dataset_hash(df: pd.DataFrame) -> str:
    """Deterministic SHA-256 hash of dataset shape, columns, and sample values."""
    payload = {
        "shape": list(df.shape),
        "columns": list(df.columns),
        "head_vals": df.head(3).astype(str).values.tolist(),
        "tail_vals": df.tail(3).astype(str).values.tolist(),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()
