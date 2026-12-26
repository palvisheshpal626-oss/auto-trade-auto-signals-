"""Phase 47: Causal Alpha Discovery, Feature Quality Firewall & IC Engine (non-executing).

Extends Phase 28 alpha discovery and Phase 42-46 research stack without duplicating
M18 Risk Firewall, M19 Execution, or M21 Continuous Learning.

Provides:
- Deterministic causal feature primitives (simple return, lagged relative volume,
  order-book imbalance, aggressor volume delta, relative strength vs BTC).
- Causal funding availability guard and delayed pivot confirmation guard.
- Feature quality & leakage firewall (`validate_feature_matrix` -> `LEAKAGE_DETECTED`).
- Spearman Rank Information Coefficient (`compute_rank_ic`).
- Redundant feature pair detector (`find_redundant_pairs`).
- Grounded MOTI alpha summary formatter (`Hi Vishesh!`).

Hard safety lock:
- shadow_mode = True
- live_trading_enabled = False
- real_trading_authorized = False
- auto_promotion_applied = False
- adapter_capability = DATA_ONLY
- min_reward_risk = 1.80
- execution_allowed = False
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

PHASE47_VERSION = "cf-alpha-engine-v47.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
    "execution_allowed": False,
}

FORBIDDEN_LEAK_TOKENS: tuple[str, ...] = (
    "fwd_", "future_", "target_", "outcome", "realized_pnl", "net_r_", "mae_r", "mfe_r",
)


def calc_simple_return(prev_price: float, curr_price: float) -> float:
    if prev_price <= 0 or not (math.isfinite(prev_price) and math.isfinite(curr_price)):
        raise ValueError("Invalid prices for simple return")
    return (float(curr_price) - float(prev_price)) / float(prev_price)


def calc_relative_volume_causal(curr_volume: float, history_volumes: np.ndarray) -> float | None:
    """Relative volume using strictly PRIOR history (excludes current observation)."""
    h = np.asarray(history_volumes, dtype=float)
    h = h[np.isfinite(h) & (h >= 0)]
    if len(h) == 0:
        return None
    avg = float(np.mean(h))
    if avg <= 0.0:
        return None
    return float(curr_volume) / avg


def calc_order_book_imbalance(bid_depth: float, ask_depth: float) -> float | None:
    tot = float(bid_depth) + float(ask_depth)
    if tot <= 0.0 or bid_depth < 0 or ask_depth < 0:
        return None
    return (float(bid_depth) - float(ask_depth)) / tot


def calc_volume_delta(aggr_buy_vol: float, aggr_sell_vol: float) -> float:
    return float(aggr_buy_vol) - float(aggr_sell_vol)


def calc_relative_return(inst_ret: float, btc_ret: float) -> float:
    return float(inst_ret) - float(btc_ret)


def funding_if_available(value: float, published_ts_ms: int, decision_ts_ms: int) -> float | None:
    """Return funding observation ONLY if published on or before decision timestamp."""
    if int(published_ts_ms) > int(decision_ts_ms):
        return None
    return float(value) if math.isfinite(value) else None


def pivot_if_confirmed(value: float, pivot_bar_idx: int, confirm_bars: int, current_bar_idx: int) -> float | None:
    """Return pivot ONLY after confirm_bars subsequent candles have closed."""
    if int(current_bar_idx) < int(pivot_bar_idx) + int(confirm_bars):
        return None
    return float(value) if math.isfinite(value) else None


def validate_feature_matrix(df: pd.DataFrame, feature_cols: list[str]) -> dict[str, Any]:
    """Audit feature matrix for NaN, Inf, constant columns, and forbidden future-leak names."""
    leaking: list[str] = []
    invalid_inf: list[str] = []
    high_nan: list[str] = []
    constant: list[str] = []
    valid: list[str] = []

    for col in feature_cols:
        lc = col.lower()
        if any(tok in lc for tok in FORBIDDEN_LEAK_TOKENS):
            leaking.append(col)
            continue
        if col not in df.columns:
            high_nan.append(col)
            continue
        arr = df[col].to_numpy(dtype=float)
        if np.isinf(arr).any():
            invalid_inf.append(col)
            continue
        nan_frac = float(np.isnan(arr).mean()) if len(arr) else 1.0
        if nan_frac > 0.20:
            high_nan.append(col)
            continue
        fin = arr[np.isfinite(arr)]
        if len(fin) < 2 or float(np.std(fin)) < 1e-12:
            constant.append(col)
            continue
        valid.append(col)

    status = "LEAKAGE_DETECTED" if leaking else ("VALID" if not invalid_inf else "INVALID_INF_FOUND")
    return {
        "status": status,
        "valid_features": valid,
        "leaking_features": leaking,
        "invalid_inf_features": invalid_inf,
        "high_nan_features": high_nan,
        "constant_features": constant,
    }


def compute_rank_ic(feature_vals: np.ndarray, fwd_returns: np.ndarray) -> float | None:
    """Compute Spearman rank Information Coefficient between a causal factor and forward return."""
    x = np.asarray(feature_vals, dtype=float)
    y = np.asarray(fwd_returns, dtype=float)
    mask = np.isfinite(x) & np.isfinite(y)
    if mask.sum() < 30:
        return None
    if np.std(x[mask]) < 1e-12 or np.std(y[mask]) < 1e-12:
        return 0.0
    corr, _ = spearmanr(x[mask], y[mask])
    return round(float(corr), 5) if math.isfinite(float(corr)) else None


def find_redundant_pairs(df: pd.DataFrame, feature_cols: list[str], threshold: float = 0.85) -> list[dict[str, Any]]:
    """Identify highly correlated redundant feature pairs (|Spearman| >= threshold)."""
    if len(feature_cols) < 2:
        return []
    corr = df[feature_cols].corr(method="spearman")
    pairs: list[dict[str, Any]] = []
    for i in range(len(feature_cols)):
        for j in range(i + 1, len(feature_cols)):
            c = float(corr.iloc[i, j])
            if math.isfinite(c) and abs(c) >= threshold:
                pairs.append({
                    "feature_a": feature_cols[i],
                    "feature_b": feature_cols[j],
                    "spearman_corr": round(c, 4),
                })
    pairs.sort(key=lambda x: -abs(x["spearman_corr"]))
    return pairs


def format_moti_phase47_summary(stats: dict[str, Any]) -> str:
    """Grounded English MOTI alpha summary starting with 'Hi Vishesh!'."""
    n_f = stats.get("valid_feature_count", 0)
    top_ic = stats.get("top_factor_ic_24h", 0.0)
    top_name = stats.get("top_factor_name", "none")
    red_n = stats.get("redundant_pair_count", 0)
    return (
        f"Hi Vishesh! Phase 47 audited {n_f} causal Crypto Futures alpha features across Tier-1 H1 data "
        f"({red_n} redundant pairs flagged). Strongest 24h rank IC was {top_name} ({top_ic}), and zero "
        f"alpha factors were auto-promoted without independent cost-robust validation. Live trading remains disabled."
    )
