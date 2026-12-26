"""Cross-symbol portfolio correlation & shared-directional-exposure guard (M18 helper).

Evaluates SIGNED position-return correlations:
    signed_corr = sign(pos_dir) * sign(cand_dir) * asset_corr(cand, pos)
so that:
- LONG A + LONG B with asset_corr = +0.80 => signed_corr = +0.80 (stacked risk)
- SHORT A + SHORT B with asset_corr = +0.80 => signed_corr = +0.80 (stacked risk)
- LONG A + SHORT B with asset_corr = -0.80 => signed_corr = +0.80 (stacked risk!)
- LONG A + SHORT B with asset_corr = +0.80 => signed_corr = -0.80 (natural offset)

Includes an atomic lock-protected reservation ledger (`AtomicPortfolioRiskGuard`)
so concurrent qualification requests cannot race past aggregate risk caps.
"""
from __future__ import annotations

from dataclasses import dataclass
import threading
import time
from typing import Any

import numpy as np


@dataclass(frozen=True)
class OpenExposure:
    symbol: str
    direction: str  # "LONG" | "SHORT"
    risk_pct: float
    reservation_id: str | None = None


def _dir_sign(direction: str) -> int:
    d = direction.upper()
    if d == "LONG":
        return 1
    if d == "SHORT":
        return -1
    raise ValueError(f"Unsupported direction for correlation guard: {direction}")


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
    conservative_missing_corr: float | None = None,
) -> dict[str, Any]:
    """Block new trades that stack signed correlated risk above aggregate limits."""
    sym = candidate_symbol.upper()
    d = candidate_direction.upper()
    c_sign = _dir_sign(d)
    cand_risk = max(0.0, float(candidate_risk_pct))

    total_open_risk = sum(max(0.0, float(p.risk_pct)) for p in open_positions)
    correlated_risk = 0.0
    correlated_with: list[dict[str, Any]] = []
    missing_corr_pairs: list[str] = []

    for pos in open_positions:
        ps = pos.symbol.upper()
        pd = pos.direction.upper()
        p_sign = _dir_sign(pd)
        if ps == sym:
            asset_corr: float | None = 1.0
        elif (sym, ps) in corr_matrix:
            asset_corr = float(corr_matrix[(sym, ps)])
        elif (ps, sym) in corr_matrix:
            asset_corr = float(corr_matrix[(ps, sym)])
        else:
            asset_corr = None
            missing_corr_pairs.append(f"{sym}:{ps}")

        if asset_corr is None:
            if conservative_missing_corr is None:
                continue
            signed_corr = float(conservative_missing_corr)
        else:
            signed_corr = float(c_sign * p_sign * asset_corr)

        if signed_corr >= corr_threshold:
            correlated_risk += max(0.0, float(pos.risk_pct))
            correlated_with.append({
                "symbol": ps,
                "direction": pd,
                "asset_corr": round(asset_corr, 4) if asset_corr is not None else None,
                "signed_corr": round(signed_corr, 4),
                "risk_pct": round(float(pos.risk_pct), 4),
            })

    projected_total = total_open_risk + cand_risk
    projected_corr = correlated_risk + cand_risk
    reasons: list[str] = []
    if projected_total > max_portfolio_risk_pct + 1e-9:
        reasons.append(f"TOTAL_PORTFOLIO_RISK_EXCEEDED:{projected_total:.3f}%>{max_portfolio_risk_pct:.3f}%")
    if correlated_with and projected_corr > max_correlated_risk_pct + 1e-9:
        reasons.append(f"CORRELATED_DIRECTIONAL_RISK_EXCEEDED:{projected_corr:.3f}%>{max_correlated_risk_pct:.3f}%")

    return {
        "allowed": len(reasons) == 0,
        "candidate_symbol": sym,
        "candidate_direction": d,
        "candidate_risk_pct": round(cand_risk, 4),
        "open_total_risk_pct": round(total_open_risk, 4),
        "projected_total_risk_pct": round(projected_total, 4),
        "projected_correlated_risk_pct": round(projected_corr, 4),
        "correlated_with": correlated_with,
        "missing_corr_pairs": missing_corr_pairs,
        "correlation_data_complete": len(missing_corr_pairs) == 0,
        "rejection_reasons": reasons,
    }


def compute_pairwise_corr(returns_a: list[float], returns_b: list[float], window: int | None = None) -> float:
    a = np.asarray(returns_a, dtype=np.float64)
    b = np.asarray(returns_b, dtype=np.float64)
    n = min(len(a), len(b))
    if window is not None and window > 0:
        n = min(n, int(window))
    if n < 30:
        return 0.0
    a, b = a[-n:], b[-n:]
    if np.std(a) < 1e-12 or np.std(b) < 1e-12:
        return 0.0
    return round(float(np.corrcoef(a, b)[0, 1]), 4)


def compute_rolling_pairwise_corr(
    returns_a: list[float],
    returns_b: list[float],
    windows: tuple[int, ...] = (72, 168, 720),
) -> dict[str, float | None]:
    """Compute pairwise correlations across multiple rolling bar windows."""
    out: dict[str, float | None] = {}
    n = min(len(returns_a), len(returns_b))
    for w in windows:
        if n < max(30, w):
            out[f"w{w}"] = None
        else:
            out[f"w{w}"] = compute_pairwise_corr(returns_a, returns_b, window=w)
    return out


class AtomicPortfolioRiskGuard:
    """Thread-safe atomic reservation ledger preventing concurrent portfolio risk races."""

    def __init__(self, default_ttl_seconds: float = 300.0) -> None:
        self._lock = threading.Lock()
        self._default_ttl = float(default_ttl_seconds)
        self._reservations: dict[str, tuple[OpenExposure, float]] = {}

    def _prune_expired(self, now: float) -> None:
        expired = [rid for rid, (_, exp_ts) in self._reservations.items() if exp_ts <= now]
        for rid in expired:
            self._reservations.pop(rid, None)

    def try_reserve(
        self,
        reservation_id: str,
        candidate_symbol: str,
        candidate_direction: str,
        candidate_risk_pct: float,
        existing_open: list[OpenExposure],
        corr_matrix: dict[tuple[str, str], float],
        *,
        ttl_seconds: float | None = None,
        corr_threshold: float = 0.65,
        max_correlated_risk_pct: float = 1.00,
        max_portfolio_risk_pct: float = 3.00,
        conservative_missing_corr: float | None = None,
    ) -> dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            self._prune_expired(now)
            combined = list(existing_open) + [exp for exp, _ in self._reservations.values()]
            res = evaluate_correlated_exposure(
                candidate_symbol=candidate_symbol,
                candidate_direction=candidate_direction,
                candidate_risk_pct=candidate_risk_pct,
                open_positions=combined,
                corr_matrix=corr_matrix,
                corr_threshold=corr_threshold,
                max_correlated_risk_pct=max_correlated_risk_pct,
                max_portfolio_risk_pct=max_portfolio_risk_pct,
                conservative_missing_corr=conservative_missing_corr,
            )
            if res["allowed"]:
                ttl = self._default_ttl if ttl_seconds is None else float(ttl_seconds)
                self._reservations[reservation_id] = (
                    OpenExposure(
                        symbol=candidate_symbol.upper(),
                        direction=candidate_direction.upper(),
                        risk_pct=float(candidate_risk_pct),
                        reservation_id=reservation_id,
                    ),
                    now + max(1.0, ttl),
                )
                res["reserved"] = True
                res["reservation_id"] = reservation_id
            else:
                res["reserved"] = False
                res["reservation_id"] = None
            return res

    def release(self, reservation_id: str) -> bool:
        with self._lock:
            return self._reservations.pop(reservation_id, None) is not None

    def snapshot(self) -> list[OpenExposure]:
        now = time.monotonic()
        with self._lock:
            self._prune_expired(now)
            return [exp for exp, _ in self._reservations.values()]
