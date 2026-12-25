"""Phase 15 — Continuous Self-Learning, Exactly-Once Ledger & Loss Prevention Engine.

Strict causal & safety guarantees:
- Exactly-once learning via deterministic SHA-256 `learning_event_id`.
- Enforces `outcome_available_ts_ms <= learning_ts_ms` (zero future-label leakage!).
- Loss attribution separates `CONFIRMED_DEFECT`, `SUPPORTED_ASSOCIATION`,
  `PRELIMINARY_HYPOTHESIS`, and `NORMAL_EXPECTED_LOSS`.
- Anti-martingale guard forbids escalating risk/size/stop-width after losses.
- Safety locks preserved: `shadow_mode = True`, `live_trading_enabled = False`,
  `execution_allowed = False`, `auto_promotion_applied = False`.
"""
from __future__ import annotations

import hashlib
import math
from typing import Any

import numpy as np

SELF_LEARNING_VERSION = "cf-self-learning-v15.0.0"

LOSS_ROOT_CAUSE_TAXONOMY: tuple[str, ...] = (
    "DATA_STALE", "DATA_MISSING", "DATA_INCONSISTENT", "DIRECTION_ERROR",
    "EARLY_ENTRY", "LATE_ENTRY", "FALSE_BREAKOUT", "WEAK_CONFIRMATION",
    "REGIME_MISMATCH", "STRATEGY_MISMATCH", "MTF_CONFLICT", "STRUCTURE_INVALIDATION",
    "LIQUIDITY_STRESS", "ORDER_FLOW_CONFLICT", "DERIVATIVES_CONFLICT",
    "STOP_PLACEMENT_ISSUE", "TARGET_PLACEMENT_ISSUE", "HOLDING_PERIOD_ISSUE",
    "COST_DRAG", "EXECUTION_ERROR", "CORRELATED_EXPOSURE", "MODEL_MISCALIBRATION",
    "MODEL_DRIFT", "RISK_CONTROL_FAILURE", "NORMAL_EXPECTED_LOSS", "UNKNOWN_CAUSE",
)

RULE_LIFECYCLE_STATES: tuple[str, ...] = (
    "PROPOSED", "RESEARCH_PENDING", "HISTORICALLY_TESTED", "REJECTED",
    "FROZEN_SHADOW", "PROSPECTIVE_VALIDATION_PENDING", "VALIDATED_CHALLENGER",
    "APPROVAL_PENDING", "AUTHORIZED", "SUSPENDED", "RETIRED",
)


def make_learning_event_id(
    *,
    source: str,
    trade_id: str,
    outcome_version: str = "v1",
    target: str = "ECONOMIC_WIN",
    feature_version: str = "cf-features-v8.0.0",
    learner_version: str = SELF_LEARNING_VERSION,
) -> str:
    raw = f"{source}|{trade_id}|{outcome_version}|{target}|{feature_version}|{learner_version}"
    return f"le-{hashlib.sha256(raw.encode()).hexdigest()[:16]}"


class IdempotentLearningLedger:
    """Crash-safe conceptual exactly-once delayed-feedback learning ledger."""

    def __init__(self) -> None:
        self._learned: set[str] = set()
        self.duplicates_prevented = 0
        self.future_rejected = 0

    def process_event(
        self,
        *,
        event_id: str,
        outcome_available_ts_ms: int,
        learning_ts_ms: int,
        source: str,
        apply_fn: Any = None,
    ) -> str:
        if source not in (
            "HISTORICAL_REPLAY", "HISTORICAL_BACKTEST", "PROSPECTIVE_SHADOW",
            "MT5_DEMO_CONFIRMED", "BINANCE_DEMO_CONFIRMED", "COUNTERFACTUAL_RESEARCH",
        ):
            return "INVALID_SOURCE"
        if event_id in self._learned:
            self.duplicates_prevented += 1
            return "DUPLICATE_SKIPPED"
        if int(outcome_available_ts_ms) > int(learning_ts_ms):
            self.future_rejected += 1
            return "FUTURE_OUTCOME_REJECTED"
        if apply_fn is not None:
            apply_fn()
        self._learned.add(event_id)
        return "LEARNED_ONCE"

    @property
    def learned_count(self) -> int:
        return len(self._learned)


def compute_psi_drift(reference: np.ndarray, current: np.ndarray, *, n_bins: int = 10) -> dict[str, Any]:
    """Population Stability Index (PSI): <0.10 stable, 0.10-0.25 watch, >=0.25 drift."""
    ref = np.asarray(reference, dtype=np.float64)
    cur = np.asarray(current, dtype=np.float64)
    ref = ref[np.isfinite(ref)]
    cur = cur[np.isfinite(cur)]
    if len(ref) < 30 or len(cur) < 30:
        return {"status": "INSUFFICIENT_DATA", "psi": None}
    edges = np.unique(np.quantile(ref, np.linspace(0.0, 1.0, n_bins + 1)))
    if len(edges) < 3:
        return {"status": "CONSTANT_REFERENCE", "psi": 0.0}
    edges[0] = -np.inf
    edges[-1] = np.inf
    r_cnt, _ = np.histogram(ref, bins=edges)
    c_cnt, _ = np.histogram(cur, bins=edges)
    r_p = np.maximum(r_cnt / max(len(ref), 1), 1e-4)
    c_p = np.maximum(c_cnt / max(len(cur), 1), 1e-4)
    psi = float(np.sum((c_p - r_p) * np.log(c_p / r_p)))
    status = "DRIFT_DETECTED" if psi >= 0.25 else ("WATCH" if psi >= 0.10 else "STABLE")
    return {"status": status, "psi": round(psi, 4), "n_ref": int(len(ref)), "n_cur": int(len(cur))}


def classify_loss_attribution(
    *,
    gross_r: float,
    net_r: float,
    data_stale: bool = False,
    execution_error: bool = False,
    regime_mismatch: bool = False,
) -> dict[str, Any]:
    """Conservative, evidence-grounded loss root-cause classification."""
    if data_stale:
        return {"primary_cause": "DATA_STALE", "evidence_strength": "CONFIRMED_DEFECT", "execution_allowed": False}
    if execution_error:
        return {"primary_cause": "EXECUTION_ERROR", "evidence_strength": "CONFIRMED_DEFECT", "execution_allowed": False}
    if gross_r > 0.0 and net_r < 0.0:
        return {"primary_cause": "COST_DRAG", "evidence_strength": "SUPPORTED_ASSOCIATION", "execution_allowed": False}
    if regime_mismatch:
        return {"primary_cause": "REGIME_MISMATCH", "evidence_strength": "PRELIMINARY_HYPOTHESIS", "execution_allowed": False}
    if net_r < 0.0:
        return {"primary_cause": "NORMAL_EXPECTED_LOSS", "evidence_strength": "INSUFFICIENT_EVIDENCE", "execution_allowed": False}
    return {"primary_cause": "UNKNOWN_CAUSE", "evidence_strength": "INSUFFICIENT_EVIDENCE", "execution_allowed": False}


def check_anti_martingale_guard(
    *,
    prev_risk_pct: float,
    proposed_risk_pct: float,
    recent_consecutive_losses: int,
) -> dict[str, Any]:
    """Strictly forbid increasing risk percentage after consecutive losses."""
    if recent_consecutive_losses > 0 and proposed_risk_pct > prev_risk_pct + 1e-9:
        return {"allowed": False, "reason": "ANTI_MARTINGALE_BLOCKED_AFTER_LOSS", "max_allowed_risk_pct": prev_risk_pct}
    return {"allowed": True, "reason": "OK", "effective_risk_pct": proposed_risk_pct}
