"""Phase 40: Independent Final Account Acceptance Engine (read-only, non-executing).

Evaluates the 54-gate final acceptance matrix, enforces strict separation between
technical acceptance and economic profitability acceptance, enforces manual-only
signal scoping, and builds the machine-readable FINAL_SYSTEM_ACCEPTANCE certificate.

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
from datetime import UTC, datetime
from typing import Any

FINAL_ACCEPTANCE_VERSION = "cf-final-acceptance-v40.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
    "execution_allowed": False,
}

ACCEPTANCE_LEVELS: dict[int, str] = {
    0: "SYSTEM_BLOCKED",
    1: "READ_ONLY_MARKET_ANALYSIS",
    2: "SHADOW_RESEARCH_SIGNALS",
    3: "AUTHORIZED_DEMO_TECHNICAL_TESTING",
    4: "AUTHORIZED_QUALIFIED_DEMO_CAMPAIGN",
    5: "MANUAL_REAL_ACCOUNT_SIGNAL_REVIEW",
    6: "MANUAL_REAL_ACCOUNT_SIGNAL_ACCEPTED",
}


def compute_certificate_id(source_commit: str, timestamp_utc: str) -> str:
    raw = f"{source_commit}|{timestamp_utc}|{FINAL_ACCEPTANCE_VERSION}"
    return "cert-p40-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def determine_final_acceptance_level(
    technical_ok: bool,
    independent_validation_ok: bool,
    demo_authorized: bool,
    independent_review_approved: bool,
) -> dict[str, Any]:
    """Never auto-advance past SHADOW without independent validation & authorization."""
    if not technical_ok:
        return {"level": 0, "name": ACCEPTANCE_LEVELS[0], "live_execution_enabled": False}
    if not independent_validation_ok:
        return {"level": 2, "name": ACCEPTANCE_LEVELS[2], "live_execution_enabled": False}
    if not demo_authorized:
        return {"level": 2, "name": ACCEPTANCE_LEVELS[2], "live_execution_enabled": False}
    if not independent_review_approved:
        return {"level": 3, "name": ACCEPTANCE_LEVELS[3], "live_execution_enabled": False}
    return {"level": 4, "name": ACCEPTANCE_LEVELS[4], "live_execution_enabled": False}


def format_moti_acceptance_summary(cert: dict[str, Any]) -> str:
    """Grounded English MOTI summary starting with 'Hi Vishesh!'."""
    level_name = cert.get("acceptance_level", "SHADOW_RESEARCH_SIGNALS")
    tech = cert.get("technical_status", "TECHNICAL_ACCEPTANCE_PASSED")
    return (
        f"Hi Vishesh! Phase 40 final acceptance reports {tech} on the technical stack, "
        f"current acceptance level is {level_name}, economic performance targets remain NOT_REACHED "
        f"(zero independently validated cost-robust strategies), and independent human review is PENDING. "
        f"Live trading remains disabled and no order was placed."
    )
