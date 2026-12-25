"""Phase 6, 7 & 9: Interval-Aware Purged CV, Locked Holdout, Tournament & Entry-Filter Ablation."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

import numpy as np
import pandas as pd

from app.fund_manager.performance import wilson_ci_95
from app.quant_research.meta_labeling import build_triple_barrier_labels
from app.quant_research.regime_classifier import MarketRegimeEngine, MarketRegimeLabel


class StrategyLifecycleState(StrEnum):
    RESEARCH = "RESEARCH"
    BACKTESTED = "BACKTESTED"
    OOS_VALIDATED = "OOS_VALIDATED"
    SHADOW = "SHADOW"
    DEMO_CANDIDATE = "DEMO_CANDIDATE"
    DEMO_APPROVED = "DEMO_APPROVED"
    DEGRADED = "DEGRADED"
    QUARANTINED = "QUARANTINED"
    DISABLED = "DISABLED"


@dataclass
class PurgedIntervalSplit:
    fold: int
    train_indices: np.ndarray
    test_indices: np.ndarray
    purged_count: int
    embargo_count: int


def purged_embargoed_splits(
    n_samples: int,
    n_splits: int = 4,
    label_horizon: int = 16,
    embargo_bars: int = 8,
    holdout_pct: float = 0.20,
) -> tuple[list[PurgedIntervalSplit], tuple[int, int]]:
    """Chronological purged/embargoed splits on [0, dev_end) + locked holdout [dev_end, n_samples)."""
    dev_end = max(40, int(n_samples * (1.0 - holdout_pct)))
    holdout_range = (dev_end, n_samples)
    fold_size = max(15, dev_end // (n_splits + 1))
    splits: list[PurgedIntervalSplit] = []

    for k in range(n_splits):
        test_start = fold_size * (k + 1)
        test_end = min(dev_end, test_start + fold_size)
        if test_end - test_start < 5:
            continue
        purge_start = max(0, test_start - label_horizon)
        train_idx = np.arange(0, purge_start, dtype=int)
        test_idx = np.arange(test_start, test_end, dtype=int)
        if len(train_idx) < 15:
            continue
        splits.append(
            PurgedIntervalSplit(
                fold=k + 1,
                train_indices=train_idx,
                test_indices=test_idx,
                purged_count=test_start - purge_start,
                embargo_count=min(embargo_bars, max(0, dev_end - test_end)),
            )
        )
    return splits, holdout_range


@dataclass
class AblationResult:
    filter_name: str
    oos_trades: int
    win_rate_pct: float
    win_rate_ci_95: list[float]
    net_expectancy_r: float
    profit_factor: float
    accepted: bool
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "filter_name": self.filter_name,
            "oos_trades": self.oos_trades,
            "win_rate_pct": round(self.win_rate_pct, 2),
            "win_rate_ci_95": self.win_rate_ci_95,
            "net_expectancy_r": round(self.net_expectancy_r, 4),
            "profit_factor": round(self.profit_factor, 3),
            "accepted": self.accepted,
            "reason": self.reason,
        }


def run_entry_filter_ablation(
    df: pd.DataFrame,
    features: pd.DataFrame,
    signals: pd.Series,
    cost_pct: float = 0.0004,
) -> list[AblationResult]:
    """Phase 9: Test Baseline vs Spread-to-ATR, Regime, Session & Combined filters on OOS half."""
    labeled = build_triple_barrier_labels(df, signals, cost_pct=cost_pct)
    if labeled.empty or len(labeled) < 10:
        return [
            AblationResult(
                filter_name="BASELINE",
                oos_trades=len(labeled),
                win_rate_pct=0.0,
                win_rate_ci_95=[0.0, 0.0],
                net_expectancy_r=0.0,
                profit_factor=0.0,
                accepted=False,
                reason="INSUFFICIENT DATA (<10 labeled signals)",
            )
        ]

    # Use chronological OOS tail (second half of labeled signals)
    oos = labeled.iloc[len(labeled) // 2 :].copy()
    regimes = MarketRegimeEngine().classify_series(features)

    def _eval(name: str, mask: np.ndarray, base_exp: float | None = None) -> AblationResult:
        sub = oos[mask]
        cnt = len(sub)
        if cnt < 4:
            return AblationResult(
                filter_name=name,
                oos_trades=cnt,
                win_rate_pct=0.0,
                win_rate_ci_95=[0.0, 0.0],
                net_expectancy_r=0.0,
                profit_factor=0.0,
                accepted=False,
                reason="INSUFFICIENT DATA (<4 OOS trades after filter)",
            )
        wins = int((sub["net_return"] > 0).sum())
        wr = (wins / cnt) * 100.0
        ci_lo, ci_hi = wilson_ci_95(wins, cnt)
        rets = sub["net_return"].to_numpy(dtype=float)
        gp = float(rets[rets > 0].sum())
        gl = float(abs(rets[rets < 0].sum()))
        pf = gp / gl if gl > 0 else (gp if gp > 0 else 0.0)
        exp = float(rets.mean()) * 1000.0  # scaled bps/R proxy
        if base_exp is None:
            accepted = True
            reason = "Baseline OOS reference"
        else:
            accepted = exp > base_exp and pf >= 1.0
            reason = (
                f"Improves OOS expectancy ({exp:.3f} > {base_exp:.3f})"
                if accepted
                else f"Rejected (OOS exp {exp:.3f} <= baseline {base_exp:.3f})"
            )
        return AblationResult(
            filter_name=name,
            oos_trades=cnt,
            win_rate_pct=wr,
            win_rate_ci_95=[ci_lo, ci_hi],
            net_expectancy_r=exp,
            profit_factor=pf,
            accepted=accepted,
            reason=reason,
        )

    bar_idx = oos["bar_index"].to_numpy(dtype=int)
    base_mask = np.ones(len(oos), dtype=bool)
    base_res = _eval("BASELINE", base_mask, None)

    spread_ok = np.array([float(features.iloc[i].get("spread_to_atr", 0.0)) <= 0.35 for i in bar_idx])
    res_spread = _eval("BASELINE + SPREAD_TO_ATR", spread_ok, base_res.net_expectancy_r)

    regime_ok = np.array(
        [
            regimes[i]
            in (
                MarketRegimeLabel.STRONG_UPTREND,
                MarketRegimeLabel.STRONG_DOWNTREND,
                MarketRegimeLabel.BREAKOUT,
                MarketRegimeLabel.LOW_VOLATILITY,
            )
            for i in bar_idx
        ]
    )
    res_regime = _eval("BASELINE + REGIME_COMPAT", regime_ok, base_res.net_expectancy_r)

    session_ok = np.array(
        [
            (float(features.iloc[i].get("is_london", 0.0)) > 0.5)
            or (float(features.iloc[i].get("is_ny", 0.0)) > 0.5)
            for i in bar_idx
        ]
    )
    res_session = _eval("BASELINE + SESSION_FILTER", session_ok, base_res.net_expectancy_r)

    combo_mask = base_mask.copy()
    if res_spread.accepted:
        combo_mask &= spread_ok
    if res_regime.accepted:
        combo_mask &= regime_ok
    if res_session.accepted:
        combo_mask &= session_ok
    res_combo = _eval("BEST_VALIDATED_COMBO", combo_mask, base_res.net_expectancy_r)

    return [base_res, res_spread, res_regime, res_session, res_combo]


@dataclass
class TournamentCandidate:
    strategy_id: str
    state: StrategyLifecycleState
    oos_trades: int
    oos_win_rate_pct: float
    win_rate_ci_95: list[float]
    oos_expectancy: float
    oos_profit_factor: float
    oos_max_dd_pct: float
    is_champion: bool = False
    requires_human_approval: bool = True
    approved_by_human: bool = False
    notes: str = ""
    updated_at_utc: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return {
            "strategy_id": self.strategy_id,
            "state": self.state.value,
            "oos_trades": self.oos_trades,
            "oos_win_rate_pct": round(self.oos_win_rate_pct, 2),
            "win_rate_ci_95": self.win_rate_ci_95,
            "oos_expectancy": round(self.oos_expectancy, 4),
            "oos_profit_factor": round(self.oos_profit_factor, 3),
            "oos_max_dd_pct": round(self.oos_max_dd_pct, 2),
            "is_champion": self.is_champion,
            "requires_human_approval": self.requires_human_approval,
            "approved_by_human": self.approved_by_human,
            "notes": self.notes,
            "updated_at_utc": self.updated_at_utc,
        }


def adwin_change_detected(values: list[float], min_window: int = 10, delta: float = 0.25) -> tuple[bool, float]:
    """Concept-drift detector using River ADWIN when available, with two-window z-test confirmation."""
    if len(values) < min_window * 2:
        return False, 0.0
    river_detected = False
    try:
        from river.drift import ADWIN  # type: ignore

        adwin = ADWIN(delta=min(0.5, max(0.002, delta * 0.1)))
        for val in values:
            adwin.update(float(val))
            if adwin.drift_detected:
                river_detected = True
    except Exception:
        river_detected = False

    arr = np.asarray(values, dtype=float)
    std = float(np.std(arr))
    if std <= 1e-9:
        return bool(river_detected), 0.0
    best_z = 0.0
    for split in range(min_window, len(arr) - min_window + 1):
        left = arr[:split]
        right = arr[split:]
        se = std * np.sqrt(1.0 / len(left) + 1.0 / len(right))
        if se <= 1e-9:
            continue
        z = abs(float(right.mean()) - float(left.mean())) / se
        if z > best_z:
            best_z = z
    threshold = max(2.0, 2.5 - delta)
    return bool(river_detected or (best_z >= threshold)), round(float(best_z), 3)
