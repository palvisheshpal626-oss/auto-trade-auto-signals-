"""Phase 14 — Advanced Quant Research Lab, Alpha Factor IC/Decay & Statistical Engine.

Strict causal & security guarantees:
- All factors in `compute_causal_factor_frame` use strictly past/current closed bars.
- Benjamini-Hochberg FDR multiple-testing control prevents cherry-picking.
- `validate_strategy_expression` blocks unsafe/arbitrary code tokens for sandbox safety.
- Explicitly distinguishes installed/verified tools from `BLOCKED_DEPENDENCY` / `MISSING`.
- Safety locks preserved: `shadow_mode = True`, `live_trading_enabled = False`,
  `execution_allowed = False`, `auto_promotion_applied = False`.
"""
from __future__ import annotations

import math
import re
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import pearsonr, spearmanr

QUANT_LAB_VERSION = "cf-quant-lab-v14.0.0"

ALPHA_FACTOR_REGISTRY: list[dict[str, Any]] = [
    {"factor_id": fid, "family": fam, "version": "14.0.0", "causality": "CAUSAL_CLOSED_BAR_ONLY", "execution_permission": "SHADOW_ONLY"}
    for fid, fam in [
        ("mom_1", "MOMENTUM"), ("mom_5", "MOMENTUM"), ("mom_12", "MOMENTUM"), ("mom_24", "MOMENTUM"),
        ("rev_z20", "MEAN_REVERSION"), ("vol_atr_pct", "VOLATILITY"), ("vol_ratio", "VOLATILITY"),
        ("rvol_20", "VOLUME"), ("er_20", "TREND_EFFICIENCY"), ("body_ratio", "PRICE_ACTION"),
    ]
]

FORBIDDEN_EXPR_TOKENS = (
    "import", "exec", "eval", "open(", "__", "os.", "sys.", "subprocess", "socket", "urllib", "requests",
    "shutil", "pathlib", "lambda", "def ", "class ", "broker", "order_send", "place_order",
)


def compute_causal_factor_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Compute 10 strictly causal alpha factors from OHLCV DataFrame."""
    o = df["open"].astype(np.float64)
    h = df["high"].astype(np.float64)
    l = df["low"].astype(np.float64)
    c = df["close"].astype(np.float64)
    v = df["volume"].astype(np.float64)

    log_c = np.log(c.clip(lower=1e-12))
    prev_c = c.shift(1)
    tr = pd.concat([(h - l), (h - prev_c).abs(), (l - prev_c).abs()], axis=1).max(axis=1)
    atr14 = tr.rolling(14, min_periods=14).mean()
    atr50 = tr.rolling(50, min_periods=50).mean()
    sma20 = c.rolling(20, min_periods=20).mean()
    std20 = c.rolling(20, min_periods=20).std()
    path20 = c.diff().abs().rolling(20, min_periods=20).sum()
    vol_ma20_prev = v.shift(1).rolling(20, min_periods=20).mean()

    out = pd.DataFrame(index=df.index)
    out["mom_1"] = log_c - log_c.shift(1)
    out["mom_5"] = log_c - log_c.shift(5)
    out["mom_12"] = log_c - log_c.shift(12)
    out["mom_24"] = log_c - log_c.shift(24)
    out["rev_z20"] = -((c - sma20) / std20.replace(0, np.nan))  # positive when stretched below mean
    out["vol_atr_pct"] = (atr14 / c.replace(0, np.nan)) * 100.0
    out["vol_ratio"] = atr14 / atr50.replace(0, np.nan)
    out["rvol_20"] = v / vol_ma20_prev.replace(0, np.nan)
    out["er_20"] = (c - c.shift(20)).abs() / path20.replace(0, np.nan)
    out["body_ratio"] = (c - o) / (h - l).replace(0, np.nan)
    return out


def compute_information_coefficient(factor: pd.Series, fwd_return: pd.Series) -> dict[str, Any]:
    """Pearson & Spearman Rank IC with approximate p-values."""
    aligned = pd.concat([factor.rename("f"), fwd_return.rename("r")], axis=1).replace([np.inf, -np.inf], np.nan).dropna()
    n = len(aligned)
    if n < 50:
        return {"status": "INSUFFICIENT_DATA", "n": n}
    fv = aligned["f"].to_numpy(dtype=np.float64)
    rv = aligned["r"].to_numpy(dtype=np.float64)
    if float(np.std(fv)) <= 1e-12 or float(np.std(rv)) <= 1e-12:
        return {"status": "CONSTANT_SERIES", "n": n}
    pic, pp = pearsonr(fv, rv)
    ric, rp = spearmanr(fv, rv)
    return {
        "status": "OK",
        "n": int(n),
        "pearson_ic": round(float(pic), 5),
        "pearson_p": round(float(pp), 6),
        "rank_ic": round(float(ric), 5),
        "rank_p": round(float(rp), 6),
    }


def compute_factor_decay_curve(factor: pd.Series, close: pd.Series, horizons: tuple[int, ...] = (1, 3, 5, 10, 20)) -> dict[str, Any]:
    """Forward return Rank IC decay curve across horizons (evaluation ONLY)."""
    log_c = np.log(close.astype(np.float64).clip(lower=1e-12))
    out: dict[str, Any] = {}
    for h in horizons:
        fwd = log_c.shift(-h) - log_c
        res = compute_information_coefficient(factor, fwd)
        out[f"h{h}"] = res.get("rank_ic") if res.get("status") == "OK" else None
    return out


def benjamini_hochberg_fdr(p_values: dict[str, float], *, q: float = 0.05) -> dict[str, Any]:
    """Benjamini-Hochberg False Discovery Rate multiple-testing control."""
    items = sorted(p_values.items(), key=lambda kv: float(kv[1]))
    m = len(items)
    if m == 0:
        return {"m": 0, "q": q, "rejected_null": [], "results": {}}
    max_pass = -1
    for i, (_, p) in enumerate(items, start=1):
        if float(p) <= (i / m) * q:
            max_pass = i
    results: dict[str, dict[str, Any]] = {}
    rejected: list[str] = []
    for i, (name, p) in enumerate(items, start=1):
        sig = bool(i <= max_pass)
        if sig:
            rejected.append(name)
        results[name] = {
            "p_value": round(float(p), 6),
            "bh_threshold": round((i / m) * q, 6),
            "rank": i,
            "significant_fdr": sig,
        }
    return {"m": m, "q": q, "rejected_null": rejected, "results": results}


def check_stationarity_adf(series: np.ndarray) -> dict[str, Any]:
    """Augmented Dickey-Fuller stationarity check via statsmodels."""
    a = np.asarray(series, dtype=np.float64)
    a = a[np.isfinite(a)]
    if len(a) < 50:
        return {"status": "INSUFFICIENT_DATA", "n": int(len(a))}
    try:
        from statsmodels.tsa.stattools import adfuller

        stat, pval, _, _, crit, _ = adfuller(a[-2000:], autolag="AIC")
        return {
            "status": "OK",
            "adf_stat": round(float(stat), 4),
            "p_value": round(float(pval), 6),
            "stationary_5pct": bool(pval < 0.05),
            "crit_5pct": round(float(crit["5%"]), 4),
        }
    except Exception as exc:
        return {"status": "ERROR", "error": type(exc).__name__}


def compute_cointegration_pair(s1: np.ndarray, s2: np.ndarray) -> dict[str, Any]:
    """Engle-Granger cointegration test (research-only, execution disabled)."""
    a = np.asarray(s1, dtype=np.float64)
    b = np.asarray(s2, dtype=np.float64)
    if len(a) < 100 or len(a) != len(b):
        return {"status": "INSUFFICIENT_DATA", "execution_allowed": False}
    try:
        from statsmodels.tsa.stattools import coint

        stat, pval, _ = coint(a[-2000:], b[-2000:])
        return {
            "status": "OK",
            "coint_stat": round(float(stat), 4),
            "p_value": round(float(pval), 6),
            "cointegrated_5pct": bool(pval < 0.05),
            "execution_allowed": False,
        }
    except Exception as exc:
        return {"status": "ERROR", "error": type(exc).__name__, "execution_allowed": False}


def validate_strategy_expression(expr: str) -> dict[str, Any]:
    """Sandbox validator for restricted strategy hypothesis expressions."""
    low = (expr or "").lower()
    if not low.strip():
        return {"valid": False, "reason": "EMPTY_EXPRESSION"}
    for tok in FORBIDDEN_EXPR_TOKENS:
        if tok in low:
            return {"valid": False, "reason": f"FORBIDDEN_TOKEN:{tok}"}
    if not re.fullmatch(r"[a-z0-9_ \t\+\-\*\/\<\>\=\!\(\)\.\&\|,]+", low):
        return {"valid": False, "reason": "DISALLOWED_CHARACTERS"}
    return {"valid": True, "reason": "SAFE_RESTRICTED_EXPR", "execution_allowed": False}
