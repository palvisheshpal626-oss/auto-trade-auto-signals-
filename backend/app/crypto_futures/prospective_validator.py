"""Phase 18 Prospective 80% Win Rate Validation & Shadow Campaign Engine.

Version: cf-prospective-validator-v18.0.0

Implements:
- Non-destructive SQLite prospective campaign registry & exact-once settlement ledger
- Immutable SHA-256 freezing & mutation detection for strategies/models/calibration/risk
- Strict `prospective_start_timestamp` UTC boundary (never imports historical signals)
- Phase 17 entry-gate verification (`NO_ELIGIBLE_CHALLENGER` when 0 pass)
- Primary economic win-rate definition (breakevens in denominator) + Wilson 95% CI
- Predeclared checkpoints (30 / 60 / 100 / 250 / 500 / 1000 independent events)
- Observed vs statistically supported 80% target classification
- Sample-size planning with cluster design-effect (DEFF) adjustment
- Canonical opportunity deduplication & event clustering
- Grounded MOTI summary helper ("Hi Vishesh!")

Safety lock (non-overridable):
- shadow_mode = True
- live_trading_enabled = False
- real_trading_authorized = False
- adapter_capability = "DATA_ONLY"
- auto_promotion_applied = False
- execution_allowed = False
- min_reward_risk = 1.80
- demo_readiness = "NOT_READY_FOR_DEMO"
- real_account_verdict = "NOT_READY_FOR_LIVE"
- target_status = "TARGET_NOT_ACHIEVED"
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.crypto_futures.probability_engine import wilson_ci_95

PROSPECTIVE_VERSION = "cf-prospective-validator-v18.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "adapter_capability": "DATA_ONLY",
    "auto_promotion_applied": False,
    "execution_allowed": False,
    "min_reward_risk": 1.80,
    "demo_readiness": "NOT_READY_FOR_DEMO",
    "real_account_verdict": "NOT_READY_FOR_LIVE",
    "target_status": "TARGET_NOT_ACHIEVED",
}

CAMPAIGN_TYPES = frozenset(
    {
        "EXPLORATORY_SHADOW",
        "FROZEN_PROSPECTIVE",
        "FROZEN_ADAPTIVE_POLICY",
        "PORTFOLIO_PROSPECTIVE",
        "EXECUTION_RESEARCH",
    }
)

CAMPAIGN_STATUSES = frozenset(
    {
        "CREATED",
        "PREFLIGHT_PENDING",
        "WAITING_FOR_ELIGIBLE_CHALLENGER",
        "RUNNING",
        "WAITING_FOR_OPPORTUNITY",
        "WAITING_FOR_MARKET_DATA",
        "PAUSED",
        "SAFETY_STOPPED",
        "CHECKPOINT_REACHED",
        "VALIDATION_PENDING",
        "COMPLETED",
        "FAILED",
        "INVALIDATED",
        "ARCHIVED",
    }
)

CHECKPOINTS: tuple[int, ...] = (30, 60, 100, 250, 500, 1000)
PRIMARY_CHECKPOINT = 500
TARGET_WIN_RATE_PCT = 80.0

PROSPECTIVE_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS cf_prospective_campaigns (
    campaign_id TEXT PRIMARY KEY,
    campaign_name TEXT NOT NULL,
    campaign_type TEXT NOT NULL,
    campaign_status TEXT NOT NULL,
    status_reason TEXT,
    creation_timestamp TEXT NOT NULL,
    evaluation_start_timestamp TEXT NOT NULL,
    evaluation_end_timestamp TEXT,
    git_commit TEXT NOT NULL,
    dataset_reference TEXT NOT NULL,
    strategy_registry_version TEXT NOT NULL,
    model_registry_version TEXT NOT NULL,
    feature_schema_hash TEXT NOT NULL,
    calibration_hash TEXT NOT NULL,
    entry_policy_hash TEXT NOT NULL,
    exit_policy_hash TEXT NOT NULL,
    risk_configuration_hash TEXT NOT NULL,
    execution_assumption_hash TEXT NOT NULL,
    instrument_universe_policy TEXT NOT NULL,
    primary_metric TEXT NOT NULL,
    primary_checkpoint INTEGER NOT NULL,
    acceptance_criteria_json TEXT NOT NULL,
    stopping_rules_json TEXT NOT NULL,
    frozen_hashes_json TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cf_prospective_settlement_ledger (
    idempotency_key TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL,
    position_id TEXT NOT NULL,
    opportunity_id TEXT NOT NULL,
    event_cluster_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    direction TEXT NOT NULL,
    strategy_id TEXT NOT NULL,
    entry_timestamp_utc TEXT NOT NULL,
    exit_timestamp_utc TEXT NOT NULL,
    gross_pnl_r REAL NOT NULL,
    cost_r REAL NOT NULL,
    net_r REAL NOT NULL,
    outcome TEXT NOT NULL,
    tolerance_r REAL NOT NULL,
    calibrated_probability REAL,
    raw_probability REAL,
    expected_net_r REAL,
    mae_r REAL,
    mfe_r REAL,
    settled_at_utc TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cf_psl_campaign ON cf_prospective_settlement_ledger(campaign_id, exit_timestamp_utc);

CREATE TABLE IF NOT EXISTS cf_prospective_events (
    event_id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    severity TEXT NOT NULL,
    message TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at_utc TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cf_pe_campaign ON cf_prospective_events(campaign_id, created_at_utc);
"""


def sha256_canonical(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def ensure_prospective_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(PROSPECTIVE_SCHEMA_SQL)
    conn.commit()


def evaluate_phase17_entry_gate(phase17_report: dict[str, Any] | None) -> dict[str, Any]:
    """Verify whether any Phase 17 strategy qualified for FROZEN_PROSPECTIVE."""
    if not phase17_report:
        return {
            "eligible_count": 0,
            "eligible_strategies": [],
            "gate_status": "NO_ELIGIBLE_CHALLENGER",
            "allowed_campaign_type": "EXPLORATORY_SHADOW",
            "reason": "Phase 17 evidence report unavailable.",
        }
    eligible = [
        s["strategy_id"]
        for s in phase17_report.get("strategy_summaries", [])
        if s.get("classification", {}).get("classification") == "FROZEN_PROSPECTIVE_CHALLENGER"
    ]
    if not eligible:
        return {
            "eligible_count": 0,
            "eligible_strategies": [],
            "gate_status": "NO_ELIGIBLE_CHALLENGER",
            "allowed_campaign_type": "EXPLORATORY_SHADOW",
            "reason": "0/7 Phase 17 strategies survived 1.0x/1.5x/2.0x cost stress; only EXPLORATORY_SHADOW permitted.",
        }
    return {
        "eligible_count": len(eligible),
        "eligible_strategies": eligible,
        "gate_status": "ELIGIBLE_CHALLENGER_AVAILABLE",
        "allowed_campaign_type": "FROZEN_PROSPECTIVE",
        "reason": f"{len(eligible)} Phase 17 challenger(s) passed predeclared gates.",
    }


def build_frozen_hashes(
    *,
    strategies: dict[str, Any],
    models: dict[str, Any],
    feature_schema: list[str],
    calibration: dict[str, Any],
    entry_policy: dict[str, Any],
    exit_policy: dict[str, Any],
    risk_config: dict[str, Any],
    execution_assumptions: dict[str, Any],
) -> dict[str, str]:
    return {
        "strategy_hash": sha256_canonical(strategies),
        "model_hash": sha256_canonical(models),
        "feature_schema_hash": sha256_canonical(feature_schema),
        "calibration_hash": sha256_canonical(calibration),
        "entry_policy_hash": sha256_canonical(entry_policy),
        "exit_policy_hash": sha256_canonical(exit_policy),
        "risk_configuration_hash": sha256_canonical(risk_config),
        "execution_assumption_hash": sha256_canonical(execution_assumptions),
    }


def detect_config_mutation(frozen_hashes: dict[str, str], current_hashes: dict[str, str]) -> dict[str, Any]:
    changed = [
        k for k in sorted(set(frozen_hashes) | set(current_hashes))
        if frozen_hashes.get(k) != current_hashes.get(k)
    ]
    return {
        "mutated": len(changed) > 0,
        "changed_keys": changed,
        "recommended_status": "PAUSED" if changed else "RUNNING",
        "reason": f"Configuration mutation detected in: {', '.join(changed)}" if changed else "All frozen hashes match.",
    }


def is_strictly_prospective(decision_timestamp_utc: str, prospective_start_utc: str) -> bool:
    """Reject any decision generated at or before the campaign start boundary."""
    d_ts = datetime.fromisoformat(decision_timestamp_utc.replace("Z", "+00:00"))
    s_ts = datetime.fromisoformat(prospective_start_utc.replace("Z", "+00:00"))
    if d_ts.tzinfo is None:
        d_ts = d_ts.replace(tzinfo=UTC)
    if s_ts.tzinfo is None:
        s_ts = s_ts.replace(tzinfo=UTC)
    return d_ts > s_ts


def canonical_opportunity_key(symbol: str, timeframe: str, direction: str, strategy_id: str, entry_bucket_utc: str) -> str:
    raw = f"{symbol.upper()}|{timeframe.upper()}|{direction.upper()}|{strategy_id}|{entry_bucket_utc}"
    return f"opp-{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16]}"


def classify_economic_outcome(net_r: float, *, tolerance_r: float = 0.01) -> str:
    if net_r > tolerance_r:
        return "WIN"
    if net_r < -tolerance_r:
        return "LOSS"
    return "BREAKEVEN"


def compute_prospective_metrics(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Primary economic win rate includes BREAKEVEN in the denominator."""
    total = len(records)
    if total == 0:
        return {
            "finalized_positions": 0,
            "wins": 0,
            "losses": 0,
            "breakeven": 0,
            "independent_event_clusters": 0,
            "primary_win_rate_pct": None,
            "secondary_wl_win_rate_pct": None,
            "wilson_ci_95": {"low_pct": None, "high_pct": None},
            "net_expectancy_r": None,
            "profit_factor": None,
            "total_net_r": 0.0,
            "max_dd_r": 0.0,
            "observed_target_status": "INSUFFICIENT_INDEPENDENT_EVIDENCE",
            "statistical_target_status": "INSUFFICIENT_INDEPENDENT_EVIDENCE",
            "expectancy_status": "INSUFFICIENT_EVIDENCE",
        }
    wins = sum(1 for r in records if r["outcome"] == "WIN")
    losses = sum(1 for r in records if r["outcome"] == "LOSS")
    be = sum(1 for r in records if r["outcome"] == "BREAKEVEN")
    clusters = len({r["event_cluster_id"] for r in records if r.get("event_cluster_id")})
    net_rs = [float(r["net_r"]) for r in records]
    gp = sum(x for x in net_rs if x > 0.0)
    gl = abs(sum(x for x in net_rs if x < 0.0))
    eq = peak = max_dd = 0.0
    for x in net_rs:
        eq += x
        if eq > peak:
            peak = eq
        max_dd = max(max_dd, peak - eq)

    primary_wr = round((wins / total) * 100.0, 2)
    sec_wr = round((wins / (wins + losses)) * 100.0, 2) if (wins + losses) > 0 else None
    ci_lo, ci_hi = wilson_ci_95(wins, total)
    mean_r = round(sum(net_rs) / total, 4)

    if clusters < 30:
        obs_status = "INSUFFICIENT_INDEPENDENT_EVIDENCE"
        stat_status = "INSUFFICIENT_INDEPENDENT_EVIDENCE"
    else:
        obs_status = "OBSERVED_TARGET_ACHIEVED" if primary_wr >= TARGET_WIN_RATE_PCT else "TARGET_NOT_ACHIEVED"
        stat_status = (
            "STATISTICALLY_SUPPORTED_TARGET"
            if (ci_lo is not None and ci_lo >= TARGET_WIN_RATE_PCT and clusters >= PRIMARY_CHECKPOINT)
            else "TARGET_NOT_ACHIEVED"
        )

    if total < 30:
        exp_status = "INSUFFICIENT_EVIDENCE"
    elif mean_r > 0.0:
        exp_status = "POSITIVE_POINT_ESTIMATE"
    else:
        exp_status = "NEGATIVE_EXPECTANCY"

    return {
        "finalized_positions": total,
        "wins": wins,
        "losses": losses,
        "breakeven": be,
        "independent_event_clusters": clusters,
        "primary_win_rate_pct": primary_wr,
        "secondary_wl_win_rate_pct": sec_wr,
        "wilson_ci_95": {"low_pct": ci_lo, "high_pct": ci_hi},
        "net_expectancy_r": mean_r,
        "profit_factor": round(gp / gl, 3) if gl > 1e-12 else None,
        "total_net_r": round(sum(net_rs), 3),
        "max_dd_r": round(max_dd, 3),
        "observed_target_status": obs_status,
        "statistical_target_status": stat_status,
        "expectancy_status": exp_status,
    }


def evaluate_checkpoints(independent_events: int) -> list[dict[str, Any]]:
    return [
        {
            "checkpoint": cp,
            "primary": cp == PRIMARY_CHECKPOINT,
            "observed_independent_events": independent_events,
            "remaining": max(0, cp - independent_events),
            "status": f"CHECKPOINT_{cp}_COMPLETE" if independent_events >= cp else "VALIDATION_PENDING",
        }
        for cp in CHECKPOINTS
    ]


def plan_sample_size(
    *,
    p0: float = 0.80,
    p1: float = 0.85,
    alpha: float = 0.05,
    power: float = 0.80,
    design_effect: float = 1.5,
) -> dict[str, Any]:
    """One-sided binomial sample size estimate adjusted by cluster design effect."""
    z_alpha = 1.6449 if abs(alpha - 0.05) < 1e-6 else 2.3263
    z_beta = 0.8416 if abs(power - 0.80) < 1e-6 else 1.2816
    delta = max(abs(p1 - p0), 1e-4)
    num = (z_alpha * math.sqrt(p0 * (1.0 - p0)) + z_beta * math.sqrt(p1 * (1.0 - p1))) ** 2
    n_indep = math.ceil(num / (delta**2))
    n_raw = math.ceil(n_indep * max(1.0, design_effect))
    return {
        "h0_win_rate": p0,
        "h1_win_rate": p1,
        "alpha_one_sided": alpha,
        "power": power,
        "design_effect_deff": design_effect,
        "required_independent_events": n_indep,
        "required_raw_positions_adjusted": n_raw,
    }


def create_campaign(
    conn: sqlite3.Connection,
    *,
    campaign_name: str,
    campaign_type: str,
    campaign_status: str,
    status_reason: str,
    git_commit: str,
    dataset_reference: str,
    frozen_hashes: dict[str, str],
    evaluation_start_timestamp: str | None = None,
    primary_checkpoint: int = PRIMARY_CHECKPOINT,
) -> dict[str, Any]:
    if campaign_type not in CAMPAIGN_TYPES:
        raise ValueError(f"Unsupported campaign_type: {campaign_type}")
    if campaign_status not in CAMPAIGN_STATUSES:
        raise ValueError(f"Unsupported campaign_status: {campaign_status}")
    ensure_prospective_schema(conn)
    now_utc = datetime.now(UTC).isoformat()
    start_ts = evaluation_start_timestamp or now_utc
    cid = f"p18-{campaign_type.lower()[:12]}-{uuid.uuid4().hex[:8]}"
    criteria = {
        "min_primary_win_rate_pct": TARGET_WIN_RATE_PCT,
        "min_expectancy_r": 0.0,
        "min_profit_factor": 1.0,
        "min_reward_risk": 1.80,
        "primary_checkpoint_independent_events": primary_checkpoint,
        "require_lower_ci_above_target_for_stat_proof": True,
    }
    stopping = {
        "max_drawdown_r_stop": 25.0,
        "stop_on_config_mutation": True,
        "stop_on_data_integrity_failure": True,
        "stop_on_settlement_defect": True,
        "allow_early_stop_on_favorable_wr": False,
    }
    conn.execute(
        """
        INSERT INTO cf_prospective_campaigns (
            campaign_id, campaign_name, campaign_type, campaign_status, status_reason,
            creation_timestamp, evaluation_start_timestamp, evaluation_end_timestamp,
            git_commit, dataset_reference, strategy_registry_version, model_registry_version,
            feature_schema_hash, calibration_hash, entry_policy_hash, exit_policy_hash,
            risk_configuration_hash, execution_assumption_hash, instrument_universe_policy,
            primary_metric, primary_checkpoint, acceptance_criteria_json, stopping_rules_json,
            frozen_hashes_json, updated_at_utc
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            cid, campaign_name, campaign_type, campaign_status, status_reason,
            now_utc, start_ts, None,
            git_commit, dataset_reference, "cf-strategies-v17", "cf-models-v12",
            frozen_hashes.get("feature_schema_hash", ""),
            frozen_hashes.get("calibration_hash", ""),
            frozen_hashes.get("entry_policy_hash", ""),
            frozen_hashes.get("exit_policy_hash", ""),
            frozen_hashes.get("risk_configuration_hash", ""),
            frozen_hashes.get("execution_assumption_hash", ""),
            "binance_usdm_perpetual_dynamic_517_priority_5majors",
            "economic_win_rate_incl_breakeven",
            primary_checkpoint,
            json.dumps(criteria),
            json.dumps(stopping),
            json.dumps(frozen_hashes, sort_keys=True),
            now_utc,
        ),
    )
    conn.execute(
        """
        INSERT INTO cf_prospective_events (event_id, campaign_id, event_type, severity, message, payload_json, created_at_utc)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (f"evt-{uuid.uuid4().hex[:12]}", cid, "CAMPAIGN_CREATED", "INFO", status_reason, json.dumps({"status": campaign_status}), now_utc),
    )
    conn.commit()
    return {
        "campaign_id": cid,
        "campaign_name": campaign_name,
        "campaign_type": campaign_type,
        "campaign_status": campaign_status,
        "status_reason": status_reason,
        "evaluation_start_timestamp": start_ts,
        "git_commit": git_commit,
        "primary_checkpoint": primary_checkpoint,
        "frozen_hashes": frozen_hashes,
        "safety_lock": SAFETY_LOCK,
    }


def record_settlement_idempotent(
    conn: sqlite3.Connection,
    *,
    campaign_id: str,
    campaign_start_utc: str,
    position_id: str,
    opportunity_id: str,
    event_cluster_id: str,
    symbol: str,
    timeframe: str,
    direction: str,
    strategy_id: str,
    entry_timestamp_utc: str,
    exit_timestamp_utc: str,
    gross_pnl_r: float,
    cost_r: float,
    tolerance_r: float = 0.01,
    calibrated_probability: float | None = None,
    raw_probability: float | None = None,
    expected_net_r: float | None = None,
    mae_r: float | None = None,
    mfe_r: float | None = None,
) -> dict[str, Any]:
    """Exactly-once prospective settlement; rejects historical entries before start boundary."""
    if not is_strictly_prospective(entry_timestamp_utc, campaign_start_utc):
        return {"accepted": False, "reason": "HISTORICAL_BEFORE_PROSPECTIVE_START"}
    ensure_prospective_schema(conn)
    idem_key = f"settle-{campaign_id}-{position_id}"
    net_r = round(float(gross_pnl_r) - float(cost_r), 6)
    outcome = classify_economic_outcome(net_r, tolerance_r=tolerance_r)
    now_utc = datetime.now(UTC).isoformat()
    try:
        conn.execute(
            """
            INSERT INTO cf_prospective_settlement_ledger (
                idempotency_key, campaign_id, position_id, opportunity_id, event_cluster_id,
                symbol, timeframe, direction, strategy_id, entry_timestamp_utc, exit_timestamp_utc,
                gross_pnl_r, cost_r, net_r, outcome, tolerance_r,
                calibrated_probability, raw_probability, expected_net_r, mae_r, mfe_r, settled_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                idem_key, campaign_id, position_id, opportunity_id, event_cluster_id,
                symbol, timeframe, direction, strategy_id, entry_timestamp_utc, exit_timestamp_utc,
                round(float(gross_pnl_r), 6), round(float(cost_r), 6), net_r, outcome, tolerance_r,
                calibrated_probability, raw_probability, expected_net_r, mae_r, mfe_r, now_utc,
            ),
        )
        conn.commit()
        return {"accepted": True, "duplicate": False, "idempotency_key": idem_key, "outcome": outcome, "net_r": net_r}
    except sqlite3.IntegrityError:
        return {"accepted": True, "duplicate": True, "idempotency_key": idem_key, "outcome": outcome, "net_r": net_r}


def transition_campaign_status(
    conn: sqlite3.Connection,
    campaign_id: str,
    new_status: str,
    reason: str,
) -> dict[str, Any]:
    if new_status not in CAMPAIGN_STATUSES:
        raise ValueError(f"Unsupported status: {new_status}")
    now_utc = datetime.now(UTC).isoformat()
    conn.execute(
        "UPDATE cf_prospective_campaigns SET campaign_status = ?, status_reason = ?, updated_at_utc = ? WHERE campaign_id = ?",
        (new_status, reason, now_utc, campaign_id),
    )
    conn.execute(
        """
        INSERT INTO cf_prospective_events (event_id, campaign_id, event_type, severity, message, payload_json, created_at_utc)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (f"evt-{uuid.uuid4().hex[:12]}", campaign_id, f"STATUS_{new_status}", "INFO", reason, json.dumps({"new_status": new_status}), now_utc),
    )
    conn.commit()
    return {"campaign_id": campaign_id, "campaign_status": new_status, "reason": reason, "updated_at_utc": now_utc}


def build_moti_prospective_summary(
    *,
    campaign_status: str,
    prospective_metrics: dict[str, Any],
    historical_resolved: int,
    historical_win_rate_pct: float | None,
) -> str:
    """Grounded English summary for MOTI starting with 'Hi Vishesh!'."""
    p_n = int(prospective_metrics.get("finalized_positions", 0))
    p_wr = prospective_metrics.get("primary_win_rate_pct")
    if p_n == 0:
        return (
            f"Hi Vishesh! Your prospective campaign status is {campaign_status}. "
            f"Zero new prospective shadow positions have finalized yet after the start boundary. "
            f"Separately, your historical exploratory shadow log has {historical_resolved} resolved trades "
            f"at {historical_win_rate_pct}% win rate. The 80% target is TARGET_NOT_ACHIEVED and live trading remains disabled."
        )
    return (
        f"Hi Vishesh! Your prospective campaign status is {campaign_status} with {p_n} finalized shadow positions "
        f"at {p_wr}% economic win rate (net expectancy {prospective_metrics.get('net_expectancy_r')}R). "
        f"Target status: {prospective_metrics.get('statistical_target_status')}. Live trading remains disabled."
    )
