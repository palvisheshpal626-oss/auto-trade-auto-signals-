"""AI High-Confidence Opportunity Hunter (80% Calibrated Win-Probability Gate & State Machine)."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

import numpy as np
from pydantic import BaseModel, Field

from app.fund_manager.performance import wilson_ci_95


class OpportunityHunterState(StrEnum):
    INITIALIZING = "INITIALIZING"
    CONNECTING_MT5 = "CONNECTING_MT5"
    VALIDATING_DATA = "VALIDATING_DATA"
    SCANNING = "SCANNING"
    ANALYZING = "ANALYZING"
    RANKING = "RANKING"
    WAITING_FOR_SETUP = "WAITING_FOR_SETUP"
    HUNTING_FOR_80_PERCENT_SETUP = "HUNTING_FOR_80_PERCENT_SETUP"
    HIGH_CONFIDENCE_CANDIDATE_FOUND = "HIGH_CONFIDENCE_CANDIDATE_FOUND"
    RISK_VALIDATION = "RISK_VALIDATION"
    READY_FOR_DEMO_EXECUTION = "READY_FOR_DEMO_EXECUTION"
    TRADE_EXECUTED = "TRADE_EXECUTED"
    POSITION_MONITORING = "POSITION_MONITORING"
    DAILY_PROFIT_LIMIT_REACHED = "DAILY_PROFIT_LIMIT_REACHED"
    DAILY_LOSS_LIMIT_REACHED = "DAILY_LOSS_LIMIT_REACHED"
    PAUSED = "PAUSED"
    SAFETY_HALT = "SAFETY_HALT"
    STOPPED = "STOPPED"


class OpportunityHunterConfig(BaseModel):
    hunter_enabled: bool = True
    min_calibrated_win_probability: float = Field(default=0.80, ge=0.50, le=0.95)
    probability_mode: str = "STRICT_VALIDATED"
    auto_scan_when_open: bool = True
    scan_broker_universe: bool = True
    include_forex: bool = True
    include_crypto: bool = True
    use_all_validated_strategies: bool = True
    require_positive_env: bool = True
    require_oos_validation: bool = True
    require_regime_compatibility: bool = True
    continue_scanning_when_empty: bool = True
    require_lower_ci_bound: bool = False
    min_lower_ci_pct: float = Field(default=70.0, ge=0.0, le=99.0)
    min_validation_sample: int = Field(default=30, ge=10, le=1000)
    max_signal_age_sec: int = Field(default=180, ge=15, le=3600)
    scan_interval_sec: int = Field(default=60, ge=15, le=3600)
    auto_execute_demo: bool = False  # OFF until explicitly enabled by user
    execution_mode: str = "MT5_DEMO"
    live_execution_enabled: bool = False  # Permanently disabled


class GateEvaluationResult(BaseModel):
    symbol: str
    direction: str
    strategy_id: str
    passed: bool
    decision: str  # HIGH_CONFIDENCE_QUALIFIED | ABSTAIN | REJECT
    configured_threshold: float = 0.80
    probability_gate_passed: bool = False
    other_gates_passed: bool = False
    calibrated_probability: float | None = None
    raw_probability: float | None = None
    calibration_status: str = "INSUFFICIENT_DATA"
    expected_net_value_r: float | None = None
    labeled_sample_size: int = 0
    gate_failures: list[str] = Field(default_factory=list)
    evaluated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


def evaluate_80pct_gate(
    candidate: dict[str, Any],
    config: OpportunityHunterConfig,
) -> GateEvaluationResult:
    """Strictly evaluate a candidate against the 80%+ calibrated probability & risk gates."""
    sym = str(candidate.get("symbol", "UNKNOWN"))
    direction = str(candidate.get("direction", "WAIT"))
    strat = str(candidate.get("selected_strategy", "UNKNOWN"))
    qi = candidate.get("quant_intelligence") or {}

    cal_status = str(qi.get("calibration_status", "INSUFFICIENT_DATA"))
    cal_prob = qi.get("calibrated_probability")
    model_version = qi.get("model_version")
    if not model_version:
        cal_status = "UNCALIBRATED"
        cal_prob = None
    raw_prob = qi.get("raw_probability")
    env_r = qi.get("expected_net_value_r")
    audit = qi.get("training_audit") or {}
    sample_n = int(audit.get("labeled_examples", 0) or 0)
    reg_ok = bool(qi.get("regime_compatible", False))
    data_valid = bool(qi.get("data_valid", False))
    freshness = float(candidate.get("signal_freshness_sec", 0.0) or 0.0)

    failures: list[str] = []
    prob_gate_ok = False
    other_failures: list[str] = []
    if direction not in ("BUY", "SELL"):
        other_failures.append(f"Direction is {direction} (not BUY/SELL)")
    if not data_valid:
        other_failures.append("Market data gate failed or unavailable")
    if freshness > config.max_signal_age_sec:
        other_failures.append(f"Signal expired ({freshness:.0f}s > {config.max_signal_age_sec}s)")
    if cal_status != "CALIBRATED" or cal_prob is None:
        failures.append(f"Probability is {cal_status} (calibrated_probability=null); cannot pass strict gate")
    else:
        if float(cal_prob) < config.min_calibrated_win_probability:
            failures.append(
                f"Calibrated probability {float(cal_prob)*100:.2f}% < {config.min_calibrated_win_probability*100:.1f}% required"
            )
        else:
            prob_gate_ok = True
    if sample_n < config.min_validation_sample:
        other_failures.append(f"Validation sample {sample_n} < {config.min_validation_sample} minimum")
    if config.require_positive_env:
        if env_r is None or float(env_r) <= 0.0:
            other_failures.append(f"Expected Net Value ({env_r}R) is not positive")
    if config.require_regime_compatibility and not reg_ok:
        other_failures.append(f"Regime mismatch: {qi.get('regime_note', qi.get('regime', 'UNCERTAIN'))}")

    failures.extend(other_failures)
    passed = len(failures) == 0
    if passed:
        decision = "HIGH_CONFIDENCE_QUALIFIED"
    elif cal_status != "CALIBRATED" or cal_prob is None or sample_n < config.min_validation_sample:
        decision = "ABSTAIN"
    else:
        decision = "REJECT"

    return GateEvaluationResult(
        symbol=sym,
        direction=direction,
        strategy_id=strat,
        passed=passed,
        decision=decision,
        configured_threshold=float(config.min_calibrated_win_probability),
        probability_gate_passed=prob_gate_ok,
        other_gates_passed=len(other_failures) == 0,
        calibrated_probability=float(cal_prob) if cal_prob is not None else None,
        raw_probability=float(raw_prob) if raw_prob is not None else None,
        calibration_status=cal_status,
        expected_net_value_r=float(env_r) if env_r is not None else None,
        labeled_sample_size=sample_n,
        gate_failures=failures,
    )


def compute_probability_band_cohorts(
    records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Compute historical reliability cohorts across 80-85%, 85-90%, 90-95%, 95-100%."""
    bands = [
        ("80-85%", 0.80, 0.85),
        ("85-90%", 0.85, 0.90),
        ("90-95%", 0.90, 0.95),
        ("95-100%", 0.95, 1.01),
    ]
    out: list[dict[str, Any]] = []
    for label, lo, hi in bands:
        sub = [
            r
            for r in records
            if r.get("calibrated_probability") is not None
            and lo <= float(r["calibrated_probability"]) < hi
        ]
        n = len(sub)
        if n == 0:
            out.append(
                {
                    "band": label,
                    "observations": 0,
                    "wins": 0,
                    "losses": 0,
                    "timeouts": 0,
                    "empirical_win_rate_pct": None,
                    "ci_95": [0.0, 0.0],
                    "avg_net_win_r": 0.0,
                    "avg_net_loss_r": 0.0,
                    "net_expectancy_r": 0.0,
                    "status": "INSUFFICIENT_DATA",
                }
            )
            continue
        wins = sum(1 for r in sub if float(r.get("net_r", 0.0)) > 0)
        losses = sum(1 for r in sub if float(r.get("net_r", 0.0)) < 0)
        timeouts = n - wins - losses
        wr = (wins / n) * 100.0
        ci_lo, ci_hi = wilson_ci_95(wins, n)
        win_rs = [float(r["net_r"]) for r in sub if float(r.get("net_r", 0.0)) > 0]
        loss_rs = [abs(float(r["net_r"])) for r in sub if float(r.get("net_r", 0.0)) < 0]
        all_rs = [float(r.get("net_r", 0.0)) for r in sub]
        out.append(
            {
                "band": label,
                "observations": n,
                "wins": wins,
                "losses": losses,
                "timeouts": timeouts,
                "empirical_win_rate_pct": round(wr, 2),
                "ci_95": [ci_lo, ci_hi],
                "avg_net_win_r": round(float(np.mean(win_rs)), 3) if win_rs else 0.0,
                "avg_net_loss_r": round(float(np.mean(loss_rs)), 3) if loss_rs else 0.0,
                "net_expectancy_r": round(float(np.mean(all_rs)), 4),
                "status": "RELIABLE" if n >= 20 else "SMALL_SAMPLE",
            }
        )
    return out
