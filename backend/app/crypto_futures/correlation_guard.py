"""Cross-symbol portfolio correlation & shared-directional-exposure guard (M18 helper)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np


@dataclass(frozen=True)
class OpenExposure:
    symbol: str
    direction: str  # "LONG" | "SHORT"
    risk_pct: float


def evaluate_correlated_exposure(
    candidate_symbol: str,
    candidate_direction: str,
    candidate_risk_pct: float,
    open_positions: list[OpenExposure],
    corr_matrix: dict[tuple[str, str], float],
    *,
    corr_threshold: float = 0.65,
    max_correlated_risk_pct: float = 1.00,
    max_portfolio_risk_pct: float = 3.00,
) -> dict[str, Any]:
    """Block/scale new trades that stack correlated directional risk above aggregate limits."""
    sym = candidate_symbol.upper()
    d = candidate_direction.upper()
    total_open_risk = sum(max(0.0, float(p.risk_pct)) for p in open_positions)
    correlated_risk = 0.0
    correlated_with: list[dict[str, Any]] = []

    for pos in open_positions:
        ps = pos.symbol.upper()
        pd = pos.direction.upper()
        same_dir = (pd == d)
        if ps == sym and same_dir:
            r = 1.0
        else:
            r = float(corr_matrix.get((sym, ps), corr_matrix.get((ps, sym), 0.0)))
        if same_dir and abs(r) >= corr_threshold:
            correlated_risk += max(0.0, float(pos.risk_pct))
            correlated_with.append({"symbol": ps, "direction": pd, "corr": round(r, 4), "risk_pct": pos.risk_pct})

    projected_total = total_open_risk + candidate_risk_pct
    projected_corr = correlated_risk + candidate_risk_pct
    reasons: list[str] = []
    if projected_total > max_portfolio_risk_pct + 1e-9:
        reasons.append(f"TOTAL_PORTFOLIO_RISK_EXCEEDED:{projected_total:.3f}%>{max_portfolio_risk_pct:.3f}%")
    if correlated_with and projected_corr > max_correlated_risk_pct + 1e-9:
        reasons.append(f"CORRELATED_DIRECTIONAL_RISK_EXCEEDED:{projected_corr:.3f}%>{max_correlated_risk_pct:.3f}%")

    return {
        "allowed": len(reasons) == 0,
        "candidate_symbol": sym,
        "candidate_direction": d,
        "candidate_risk_pct": round(candidate_risk_pct, 4),
        "projected_total_risk_pct": round(projected_total, 4),
        "projected_correlated_risk_pct": round(projected_corr, 4),
        "correlated_with": correlated_with,
        "rejection_reasons": reasons,
    }


def compute_pairwise_corr(returns_a: list[float], returns_b: list[float]) -> float:
    a = np.asarray(returns_a, dtype=np.float64)
    b = np.asarray(returns_b, dtype=np.float64)
    n = min(len(a), len(b))
    if n < 30:
        return 0.0
    a, b = a[-n:], b[-n:]
    if np.std(a) < 1e-12 or np.std(b) < 1e-12:
        return 0.0
    return round(float(np.corrcoef(a, b)[0, 1]), 4)
