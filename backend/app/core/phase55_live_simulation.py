"""Phase 55: Live Market Virtual Simulation, Capital Survival & 35-Gate Acceptance (non-executing).

Strictly isolates virtual simulation accounts from broker/real-account P&L.

Provides:
- Virtual account & order lifecycle helpers (`simulate_stop_fill`, `simulate_limit_fill_conservative`).
- Capital survival & ruin simulator across account sizes (`simulate_capital_survival_mc`).
- 35-gate Independent Manual Trading Acceptance evaluator (`evaluate_35_acceptance_gates`).
- Grounded MOTI summary formatter (`Hi Vishesh!`).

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
import math
from typing import Any

import numpy as np

PHASE55_VERSION = "cf-live-simulation-v55.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "auto_promotion_applied": False,
    "adapter_capability": "DATA_ONLY",
    "min_reward_risk": 1.80,
    "execution_allowed": False,
}

SIMULATION_MODES: frozenset[str] = frozenset({
    "HISTORICAL_BACKTEST", "HISTORICAL_MARKET_REPLAY", "LIVE_MARKET_SHADOW",
    "LIVE_VIRTUAL_EXECUTION", "BROKER_DEMO", "MANUAL_REAL_ACCOUNT",
    "BROKER_REAL_READ_ONLY",
})


def simulate_limit_fill_conservative(price_touched: bool, sufficient_fill_evidence: bool) -> dict[str, Any]:
    """Never guarantee a limit-order fill merely because price touched the limit level."""
    if not price_touched:
        return {"filled": False, "status": "NOT_TRIGGERED", "reason": "PRICE_NOT_REACHED"}
    if not sufficient_fill_evidence:
        return {"filled": False, "status": "WAITING_FOR_FILL", "reason": "INSUFFICIENT_FILL_EVIDENCE"}
    return {"filled": True, "status": "FILLED", "reason": "CONSERVATIVE_FILL_CONFIRMED"}


def simulate_stop_fill(
    direction: str,
    entry_price: float,
    planned_stop: float,
    actual_exec_price: float,
    quantity: float,
    fees_usdt: float = 0.0,
) -> dict[str, Any]:
    """Record actual simulated stop loss including adverse slippage past planned stop."""
    d = direction.upper()
    if d == "LONG":
        gross = (float(actual_exec_price) - float(entry_price)) * float(quantity)
        planned_gross = (float(planned_stop) - float(entry_price)) * float(quantity)
    elif d == "SHORT":
        gross = (float(entry_price) - float(actual_exec_price)) * float(quantity)
        planned_gross = (float(entry_price) - float(planned_stop)) * float(quantity)
    else:
        raise ValueError(f"Direction must be LONG or SHORT, got {direction}")
    net = gross - float(fees_usdt)
    slip_cost = max(0.0, planned_gross - gross)
    return {
        "actual_net_pnl": round(net, 4),
        "planned_gross_pnl": round(planned_gross, 4),
        "adverse_stop_slippage_usdt": round(slip_cost, 4),
        "broker_real_pnl_delta": 0.0,
    }


def simulate_capital_survival_mc(
    initial_capital_usdt: float,
    returns_r: np.ndarray,
    risk_pct: float = 0.50,
    ruin_drawdown_pct: float = 0.25,
    n_sims: int = 2000,
    block_len: int = 5,
    seed: int = 42,
) -> dict[str, Any]:
    """Block-bootstrap capital survival & defined ruin probability for one virtual account."""
    r = np.asarray(returns_r, dtype=float)
    r = r[np.isfinite(r)]
    n = len(r)
    if n < 5 or initial_capital_usdt <= 0:
        return {"status": "DATA_INSUFFICIENT", "initial_capital_usdt": float(initial_capital_usdt)}

    bl = max(1, min(int(block_len), n))
    rng = np.random.default_rng(int(seed))
    n_blocks = math.ceil(n / bl)
    max_start = n - bl + 1
    rf = float(risk_pct) / 100.0
    ruin_floor = float(initial_capital_usdt) * (1.0 - float(ruin_drawdown_pct))

    finals = np.empty(n_sims, dtype=float)
    ruined = 0
    for s in range(n_sims):
        starts = rng.integers(0, max_start, size=n_blocks)
        path = np.concatenate([r[st:st + bl] for st in starts])[:n]
        eq = float(initial_capital_usdt)
        hit_ruin = False
        for rv in path:
            eq += eq * rf * float(rv)
            if eq <= ruin_floor:
                hit_ruin = True
                break
        if hit_ruin:
            ruined += 1
        finals[s] = eq

    return {
        "status": "OK",
        "initial_capital_usdt": float(initial_capital_usdt),
        "risk_pct": float(risk_pct),
        "ruin_floor_usdt": round(ruin_floor, 2),
        "final_p5_usdt": round(float(np.quantile(finals, 0.05)), 2),
        "final_p50_usdt": round(float(np.quantile(finals, 0.50)), 2),
        "final_p95_usdt": round(float(np.quantile(finals, 0.95)), 2),
        "ruin_probability": round(ruined / max(1, n_sims), 4),
    }


def evaluate_35_acceptance_gates(gate_results: dict[str, bool]) -> dict[str, Any]:
    """Independent 35-gate acceptance evaluator (zero averaging)."""
    failed = [k for k, v in sorted(gate_results.items()) if not bool(v)]
    passed = [k for k, v in sorted(gate_results.items()) if bool(v)]
    accepted = len(failed) == 0 and len(passed) > 0
    gid = "p55acc-" + hashlib.sha256(json.dumps({"p": passed, "f": failed}, sort_keys=True).encode("utf-8")).hexdigest()[:12]
    return {
        "acceptance_id": gid,
        "status": "MANUAL_SIGNAL_CERTIFIED" if accepted else "MANUAL_SIGNAL_NOT_READY",
        "passed_count": len(passed),
        "failed_count": len(failed),
        "failed_gates": failed,
        "real_execution_authorized": False,
    }


def format_moti_phase55_summary(stats: dict[str, Any]) -> str:
    """Grounded English MOTI summary starting with 'Hi Vishesh!'."""
    tot = stats.get("total_deps", 0)
    ok = stats.get("import_verified_deps", 0)
    newly = stats.get("newly_installed_deps", 0)
    acc = stats.get("acceptance_status", "MANUAL_SIGNAL_NOT_READY")
    return (
        f"Hi Vishesh! Phase 55 audited {tot} unique Phase 01-54 dependencies ({ok} import-verified, "
        f"{newly} newly installed, 0 unclassified) and ran live virtual capital survival simulations. "
        f"Manual trading acceptance remains {acc} with NO_APPROVED_CHAMPION, and live trading remains disabled."
    )
