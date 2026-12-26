"""Complete Isolated Live Paper-Trading Lifecycle Engine (Section 04).

Lifecycle states:
    PREDICTION -> RESEARCH_QUALIFICATION -> ENTRY_PENDING -> ENTRY_FILLED ->
    POSITION_OPEN -> EXIT_TRIGGERED -> POSITION_CLOSED ->
    ECONOMIC_SETTLEMENT -> LEARNING_RECONCILIATION

Terminal non-trade states: INVALIDATED, NOT_TRIGGERED, EXPIRED, UNRESOLVED.
Never submits real or DEMO orders. Always enforces broker_pnl_delta == 0.0.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

VALID_TRANSITIONS: dict[str, set[str]] = {
    "PREDICTION": {"RESEARCH_QUALIFICATION", "INVALIDATED"},
    "RESEARCH_QUALIFICATION": {"ENTRY_PENDING", "INVALIDATED", "NOT_TRIGGERED"},
    "ENTRY_PENDING": {"ENTRY_FILLED", "EXPIRED", "NOT_TRIGGERED", "INVALIDATED"},
    "ENTRY_FILLED": {"POSITION_OPEN"},
    "POSITION_OPEN": {"EXIT_TRIGGERED", "UNRESOLVED"},
    "EXIT_TRIGGERED": {"POSITION_CLOSED"},
    "POSITION_CLOSED": {"ECONOMIC_SETTLEMENT"},
    "ECONOMIC_SETTLEMENT": {"LEARNING_RECONCILIATION"},
    "LEARNING_RECONCILIATION": set(),
    "INVALIDATED": set(),
    "NOT_TRIGGERED": set(),
    "EXPIRED": set(),
    "UNRESOLVED": set(),
}


@dataclass
class PaperPositionLifecycle:
    """Deterministic virtual position state machine isolated from broker P&L."""

    position_id: str
    campaign_id: str
    symbol: str
    direction: str
    quantity: float
    entry_price: float | None = None
    exit_price: float | None = None
    fees_usdt: float = 0.0
    funding_usdt: float = 0.0
    slippage_usdt: float = 0.0
    initial_risk_usdt: float = 1.0
    exit_reason: str | None = None
    state: str = "PREDICTION"
    history: list[str] = field(default_factory=lambda: ["PREDICTION"])
    broker_pnl_delta: float = 0.0
    learning_processed: bool = False

    def transition(self, next_state: str) -> dict[str, Any]:
        allowed = VALID_TRANSITIONS.get(self.state, set())
        if next_state not in allowed:
            return {"ok": False, "from": self.state, "to": next_state, "reason": "INVALID_STATE_TRANSITION"}
        self.state = next_state
        self.history.append(next_state)
        return {"ok": True, "state": self.state}

    def settle(self) -> dict[str, Any]:
        if self.entry_price is None or self.exit_price is None or self.quantity <= 0:
            return {"settled": False, "economic_outcome": "UNRESOLVED", "broker_pnl_delta": 0.0}
        sign = 1.0 if self.direction.upper() == "LONG" else -1.0
        gross_pnl = sign * (self.exit_price - self.entry_price) * self.quantity
        total_costs = self.fees_usdt + self.funding_usdt + self.slippage_usdt
        net_pnl = gross_pnl - total_costs
        net_r = net_pnl / self.initial_risk_usdt if self.initial_risk_usdt > 0 else 0.0
        outcome = "WIN" if net_pnl > 0 else ("LOSS" if net_pnl < 0 else "BREAK_EVEN")
        return {
            "settled": True,
            "gross_pnl_usdt": round(gross_pnl, 6),
            "total_costs_usdt": round(total_costs, 6),
            "net_pnl_usdt": round(net_pnl, 6),
            "net_r": round(net_r, 4),
            "economic_outcome": outcome,
            "broker_pnl_delta": 0.0,
        }

    def reconcile_learning_once(self) -> dict[str, Any]:
        if self.state != "ECONOMIC_SETTLEMENT":
            return {"processed": False, "reason": "NOT_YET_SETTLED"}
        if self.learning_processed:
            return {"processed": False, "reason": "DUPLICATE_LEARNING_PREVENTED"}
        self.learning_processed = True
        self.transition("LEARNING_RECONCILIATION")
        return {"processed": True, "state": self.state}
