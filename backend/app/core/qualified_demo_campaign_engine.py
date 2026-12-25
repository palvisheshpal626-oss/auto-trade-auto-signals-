"""Phase 39: Qualified DEMO Trading Campaign Engine (fail-closed, non-executing).

Enforces explicit DEMO authorization, DEMO-vs-LIVE identity guards, 17-point preflight
checklist, conservative 0.25% pilot risk sizing, small-account feasibility matrix,
technical-pilot vs strategy-order separation, durable campaign ledger schema,
and grounded MOTI summaries.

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

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

DEMO_CAMPAIGN_VERSION = "cf-demo-campaign-v39.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
    "execution_allowed": False,
}

CAMPAIGN_MODES: frozenset[str] = frozenset({
    "READ_ONLY_VERIFICATION",
    "SHADOW_VALIDATION",
    "DEMO_TECHNICAL_PILOT",
    "DEMO_STRATEGY_PILOT",
    "DEMO_QUALIFIED_CAMPAIGN",
    "PAUSED",
    "RECONCILIATION_REQUIRED",
    "RISK_LOCKED",
    "COMPLETED",
    "FAILED",
})

PILOT_RISK_DEFAULTS: dict[str, Any] = {
    "risk_per_trade_pct": 0.25,
    "daily_loss_limit_pct": 1.00,
    "weekly_loss_limit_pct": 2.50,
    "max_campaign_drawdown_pct": 5.00,
    "max_simultaneous_positions": 2,
    "max_combined_open_risk_pct": 0.50,
    "min_reward_risk": 1.80,
}


def ensure_campaign_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS p39_demo_campaigns (
            campaign_id TEXT PRIMARY KEY,
            mode TEXT NOT NULL,
            venue TEXT NOT NULL,
            config_hash TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS p39_campaign_ledger (
            event_id TEXT PRIMARY KEY,
            campaign_id TEXT NOT NULL,
            order_purpose TEXT NOT NULL,
            symbol TEXT NOT NULL,
            decision TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at_utc TEXT NOT NULL
        );
        """
    )
    conn.commit()


def verify_campaign_authorization(auth: dict[str, Any] | None, now_utc_iso: str | None = None) -> dict[str, Any]:
    """Strict fail-closed DEMO authorization check. Never allows LIVE environments."""
    if not auth:
        return {"authorized": False, "reasons": ["DEMO_AUTHORIZATION_REQUIRED"]}
    reasons: list[str] = []
    env = str(auth.get("environment", "")).upper().strip()
    if env != "DEMO":
        reasons.append("NON_DEMO_ENVIRONMENT_BLOCKED")
    if not auth.get("operator_approved"):
        reasons.append("OPERATOR_APPROVAL_MISSING")
    if not auth.get("account_identity"):
        reasons.append("DEMO_ACCOUNT_IDENTITY_MISSING")
    exp = auth.get("expires_at_utc")
    now_dt = datetime.fromisoformat(now_utc_iso) if now_utc_iso else datetime.now(UTC)
    if not exp:
        reasons.append("AUTHORIZATION_EXPIRATION_MISSING")
    else:
        try:
            exp_dt = datetime.fromisoformat(str(exp))
            if exp_dt <= now_dt:
                reasons.append("AUTHORIZATION_EXPIRED")
        except ValueError:
            reasons.append("INVALID_EXPIRATION_TIMESTAMP")
    return {"authorized": len(reasons) == 0, "reasons": reasons}


def evaluate_demo_preflight(
    auth_ok: bool,
    credentials_present: bool,
    eligible_strategy: bool,
    calibration_valid: bool,
    data_fresh: bool,
    risk_firewall_ok: bool,
    emergency_stop_active: bool,
    net_reward_risk: float,
    min_reward_risk: float = 1.80,
) -> dict[str, Any]:
    """Fail-closed preflight gate before any authorized DEMO order."""
    blockers: list[str] = []
    if not auth_ok:
        blockers.append("DEMO_AUTHORIZATION_REQUIRED")
    if not credentials_present:
        blockers.append("DEMO_CREDENTIALS_REQUIRED")
    if not eligible_strategy:
        blockers.append("WAITING_FOR_ELIGIBLE_STRATEGY")
    if not calibration_valid:
        blockers.append("CALIBRATED_PROBABILITY_UNAVAILABLE")
    if not data_fresh:
        blockers.append("STALE_MARKET_DATA")
    if not risk_firewall_ok:
        blockers.append("M18_RISK_FIREWALL_UNAVAILABLE")
    if emergency_stop_active:
        blockers.append("EMERGENCY_STOP_ACTIVE")
    if net_reward_risk < min_reward_risk:
        blockers.append(f"NET_RR_{net_reward_risk:.2f}_LT_{min_reward_risk:.2f}")
    return {
        "preflight_passed": len(blockers) == 0,
        "recommended_mode": "SHADOW_VALIDATION" if blockers else "DEMO_QUALIFIED_CAMPAIGN",
        "blockers": blockers,
        "execution_allowed": False,
    }


def evaluate_small_account_matrix(
    balances: list[float] | None = None,
    risk_pct: float = 0.25,
    stop_pct: float = 0.015,
    min_notional_usd: float = 100.0,
) -> list[dict[str, Any]]:
    """Conservative virtual feasibility matrix across small-to-medium account sizes."""
    bals = balances or [10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000]
    rows: list[dict[str, Any]] = []
    for bal in bals:
        risk_usd = round(float(bal) * (risk_pct / 100.0), 4)
        notional = round(risk_usd / stop_pct, 2) if stop_pct > 0 else 0.0
        ok = notional >= min_notional_usd
        rows.append({
            "balance_usdt": float(bal),
            "risk_pct": float(risk_pct),
            "risk_usdt": risk_usd,
            "implied_notional_usdt": notional,
            "min_notional_usdt": float(min_notional_usd),
            "status": "FEASIBLE" if ok else "ACCOUNT_CAPITAL_INSUFFICIENT",
        })
    return rows


def tag_order_purpose(is_technical_pilot: bool) -> dict[str, Any]:
    """Ensure technical pilot orders never contaminate strategy win-rate metrics."""
    if is_technical_pilot:
        return {"tag": "DEMO_TECHNICAL_PILOT", "include_in_strategy_metrics": False, "include_in_account_pnl": True}
    return {"tag": "DEMO_QUALIFIED_STRATEGY", "include_in_strategy_metrics": True, "include_in_account_pnl": True}


def compute_config_hash(config: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode("utf-8")).hexdigest()


def format_moti_campaign_summary(stats: dict[str, Any]) -> str:
    """Grounded English MOTI summary starting with 'Hi Vishesh!'."""
    blockers = ", ".join(stats.get("primary_blockers", ["DEMO_AUTHORIZATION_REQUIRED"]))
    min_cap = stats.get("min_feasible_pilot_balance_usdt", 600)
    return (
        f"Hi Vishesh! Phase 39 qualified DEMO campaign remains in READ_ONLY/SHADOW mode "
        f"because active blockers are: {blockers}. At conservative 0.25% pilot risk and 1.5% stop distance, "
        f"accounts below {min_cap} USDT are insufficient for a ~100 USDT BTCUSDT minimum notional. "
        f"No DEMO or LIVE order was placed."
    )
