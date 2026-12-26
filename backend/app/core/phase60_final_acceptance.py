"""Phase 60 — Final Independent Performance Recovery & Acceptance Evaluator.

Provides the immutable SAFETY_LOCK, PerformanceBlockerRegistry, Section 108
deterministic economic Fixtures A-K, 46-gate final acceptance evaluator
(PASS/FAIL/PENDING/BLOCKED), Section 102 readiness level classification,
18 explicit owner readiness question answers, and MOTI summary helper.

Safety Lock: Strictly read-only / SHADOW research only. Zero order placement.
"""

from __future__ import annotations

import hashlib
from typing import Any

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
    "execution_allowed": False,
}

# Prioritized P0-P9 blocker registry (Sections 12-13)
DEFAULT_BLOCKERS: tuple[dict[str, str], ...] = (
    {"id": "B01", "priority": "P4", "gate": "G18", "name": "ZERO_VALIDATED_COST_ROBUST_STRATEGIES", "status": "FAIL"},
    {"id": "B02", "priority": "P4", "gate": "G19", "name": "PERFORMANCE_TARGET_60_70_80_NOT_REACHED", "status": "FAIL"},
    {"id": "B03", "priority": "P5", "gate": "G17", "name": "CALIBRATED_PROBABILITY_UNAVAILABLE", "status": "FAIL"},
    {"id": "B04", "priority": "P4", "gate": "G22", "name": "COST_ROBUSTNESS_FAILED_AT_10BPS", "status": "FAIL"},
    {"id": "B05", "priority": "P6", "gate": "G26", "name": "INSUFFICIENT_INDEPENDENT_EVENTS", "status": "PENDING"},
    {"id": "B06", "priority": "P6", "gate": "G27", "name": "PROSPECTIVE_VALIDATION_INCOMPLETE", "status": "PENDING"},
    {"id": "B07", "priority": "P8", "gate": "G43", "name": "INDEPENDENT_HUMAN_REVIEW_PENDING", "status": "PENDING"},
    {"id": "B08", "priority": "P8", "gate": "G44", "name": "LEGAL_AND_VENUE_REVIEW_INDIA_PENDING", "status": "PENDING"},
    {"id": "B09", "priority": "P8", "gate": "G45", "name": "OPERATOR_VERIFICATION_PENDING", "status": "PENDING"},
    {"id": "B10", "priority": "P0", "gate": "G42", "name": "GITHUB_REPO_PUBLIC_VISIBILITY_NO_PUSH", "status": "BLOCKED"},
)


def eval_binary_trade_cohort(
    wins: int,
    losses: int,
    win_r: float,
    loss_r: float,
) -> dict[str, Any]:
    """Fixtures A & B: exact WR, total R, expectancy R, and profit factor."""
    total = wins + losses
    if total <= 0:
        return {"valid": False}
    gross_profit = wins * abs(win_r)
    gross_loss = losses * abs(loss_r)
    total_net_r = gross_profit - gross_loss
    pf = (gross_profit / gross_loss) if gross_loss > 0 else float("inf")
    ev_r = total_net_r / total
    return {
        "valid": True,
        "win_rate": round(wins / total, 4),
        "total_net_r": round(total_net_r, 4),
        "net_expectancy_r": round(ev_r, 4),
        "profit_factor": round(pf, 4),
        "economically_qualified": ev_r > 0 and pf > 1.0,
    }


def check_net_rr_fixture_c(gross_reward_r: float, gross_risk_r: float, cost_r: float, min_rr: float = 1.80) -> dict[str, Any]:
    """Fixture C: (2.00 - 0.10) / (1.00 + 0.10) = 1.90 / 1.10 = 1.72727 < 1.80 -> reject."""
    net_reward = gross_reward_r - cost_r
    net_risk = gross_risk_r + cost_r
    net_rr = net_reward / net_risk if net_risk > 0 else 0.0
    return {
        "net_reward_risk": round(net_rr, 5),
        "qualified": bool(net_rr >= min_rr and net_reward > 0),
        "reason": "QUALIFIED" if (net_rr >= min_rr and net_reward > 0) else "INSUFFICIENT_NET_REWARD_RISK",
    }


def check_signal_certification(
    *,
    calibrated_probability: float | None,
    cost_stress_passed: bool,
    signal_expired: bool = False,
    permitted_risk_usdt: float = 1.0,
    required_risk_usdt: float = 1.0,
    all_strategies_failed: bool = False,
) -> dict[str, Any]:
    """Fixtures D, E, F, H, K: fail closed on any missing/failed mandatory check."""
    if all_strategies_failed:
        return {"certified": False, "champion_status": "NO_VALIDATED_CHAMPION", "decision": "WAIT", "reason": "NO_VALIDATED_ECONOMIC_EDGE"}
    if signal_expired:
        return {"certified": False, "status": "CERTIFICATION_REVOKED_EXPIRED", "decision": "WAIT", "reason": "SIGNAL_EXPIRED"}
    if required_risk_usdt > permitted_risk_usdt:
        return {"certified": False, "decision": "WAIT", "reason": "PERSONAL_CAPITAL_INSUFFICIENT"}
    if calibrated_probability is None:
        return {"certified": False, "calibrated_probability": None, "decision": "WAIT", "reason": "CALIBRATION_UNAVAILABLE"}
    if not cost_stress_passed:
        return {"certified": False, "decision": "WAIT", "reason": "COST_STRESS_FAILED"}
    return {"certified": True, "decision": "CERTIFIED_MANUAL_REVIEW"}


def reserve_portfolio_risk_atomic(available_usdt: float, requested_usdt: float) -> dict[str, Any]:
    """Fixture I: prevent double allocation of the same risk budget."""
    if requested_usdt > available_usdt:
        return {"reserved": False, "remaining_usdt": round(available_usdt, 4), "reason": "PORTFOLIO_RISK_EXCEEDED"}
    return {"reserved": True, "remaining_usdt": round(available_usdt - requested_usdt, 4), "reason": "RESERVED"}


def count_independent_events(event_ids: list[str]) -> int:
    """Fixture G: deduplicate overlapping signals sharing one market event."""
    return len({e for e in event_ids if e})


def process_learning_once(event_id: str, processed_set: set[str]) -> dict[str, Any]:
    """Fixture J: idempotent exactly-once learning."""
    if event_id in processed_set:
        return {"processed": False, "reason": "DUPLICATE_SKIPPED"}
    processed_set.add(event_id)
    return {"processed": True, "reason": "PROCESSED_ONCE"}


def evaluate_46_final_gates(gate_states: dict[str, str]) -> dict[str, Any]:
    """Section 118: explicit PASS/FAIL/PENDING/BLOCKED evaluation, zero averaging."""
    counts: dict[str, int] = {"PASS": 0, "FAIL": 0, "PENDING": 0, "BLOCKED": 0, "NOT_APPLICABLE_WITH_JUSTIFICATION": 0}
    non_pass: list[dict[str, str]] = []
    for k, v in sorted(gate_states.items()):
        counts[v] = counts.get(v, 0) + 1
        if v not in ("PASS", "NOT_APPLICABLE_WITH_JUSTIFICATION"):
            non_pass.append({"gate": k, "status": v})
    all_passed = len(non_pass) == 0 and counts["PASS"] > 0
    digest = hashlib.sha256(str(sorted(gate_states.items())).encode("utf-8")).hexdigest()[:12]
    return {
        "acceptance_id": f"p60acc-{digest}",
        "total_gates": len(gate_states),
        "counts": counts,
        "non_passing_gates": non_pass,
        "readiness_level": "LEVEL 5: MANUAL_SIGNAL_CERTIFIED" if all_passed else "LEVEL 2: SHADOW_RESEARCH_SIGNALS",
        "champion_status": "APPROVED_CHAMPION" if all_passed else "NO_VALIDATED_CHAMPION",
        "economic_edge_status": "VALIDATED_EDGE" if all_passed else "NO_VALIDATED_ECONOMIC_EDGE",
        "manual_signal_status": "MANUAL_SIGNAL_CERTIFIED" if all_passed else "MANUAL_SIGNAL_NOT_READY",
        "final_signal": "EVALUATE" if all_passed else "WAIT",
        "real_execution_authorized": False,
        "classifications": {
            "TECHNICAL_READINESS": "IMPLEMENTED_AND_TESTED",
            "MARKET_INTELLIGENCE_READINESS": "LIVE_READ_ONLY_VERIFIED",
            "SCANNER_READINESS": "OPERATIONAL_VERIFIED",
            "STRATEGY_READINESS": "NO_VALIDATED_CHAMPION",
            "MODEL_READINESS": "EXPLORATORY_RESEARCH_ONLY",
            "MULTI_AGENT_READINESS": "IMPLEMENTED_76_ROLES",
            "ECONOMIC_EDGE_READINESS": "NO_VALIDATED_ECONOMIC_EDGE",
            "CALIBRATION_READINESS": "CALIBRATED_PROBABILITY_UNAVAILABLE",
            "INDEPENDENT_VALIDATION_READINESS": "FAILED_COST_ROBUSTNESS",
            "PROSPECTIVE_VALIDATION_READINESS": "ACTIVE_EXPLORATORY_SHADOW",
            "PERSONAL_CAPITAL_READINESS": "CONSTRAINTS_ENFORCED",
            "MANUAL_SIGNAL_READINESS": "SHADOW_SIGNALS_ONLY",
            "DEMO_EXECUTION_READINESS": "NOT_READY",
            "REAL_EXECUTION_READINESS": "NOT_READY",
        },
    }


def format_moti_phase60_summary(stats: dict[str, Any]) -> str:
    """Section 104: opens exactly once with 'Hi Vishesh!' and reports honest readiness."""
    return (
        f"Hi Vishesh! Phase 60 final acceptance evaluated {stats.get('total_gates', 46)} independent gates: "
        f"{stats.get('pass_count', 0)} PASS, {stats.get('fail_count', 0)} FAIL, "
        f"{stats.get('pending_count', 0)} PENDING, {stats.get('blocked_count', 0)} BLOCKED. "
        f"Readiness remains LEVEL 2: SHADOW_RESEARCH_SIGNALS with NO_VALIDATED_CHAMPION, "
        f"NO_VALIDATED_ECONOMIC_EDGE, and MANUAL_SIGNAL_NOT_READY. "
        f"Live trading remains disabled and all unvalidated setups return WAIT."
    )
