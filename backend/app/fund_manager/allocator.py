"""Module 3: Strategy Portfolio Manager & Correlation-Aware Capital Allocator."""

from __future__ import annotations

from typing import Any

from app.fund_manager.models import (
    RiskProfileConfig,
    StrategyAllocationItem,
    StrategyStatusClass,
)
from app.fund_manager.performance import classify_strategy_status, wilson_ci_95


def _currency_legs(symbol: str) -> set[str]:
    s = symbol.upper().replace(".", "").replace("_", "")
    if len(s) >= 6 and s[:6].isalpha():
        return {s[:3], s[3:6]}
    return {s[:3]}


class StrategyAllocator:
    """Evaluates strategy reliability, regime fit, and correlation-safe capital allocation."""

    def __init__(self) -> None:
        self.disabled_overrides: set[str] = set()

    def toggle_strategy(self, strategy_id: str, enabled: bool) -> None:
        if enabled:
            self.disabled_overrides.discard(strategy_id)
        else:
            self.disabled_overrides.add(strategy_id)

    def evaluate_portfolio(
        self,
        services: Any,
        current_regime: str = "UNKNOWN",
        account_mode: str = "MT5_DEMO",
        limit: int = 60,
    ) -> list[StrategyAllocationItem]:
        perf_by_strat: dict[str, list[float]] = {}
        exe = getattr(services, "execution", None)
        if exe is not None:
            for mt in getattr(exe, "trades", []):
                sid = str(getattr(mt, "strategy_id", "MT5_DEMO") or "MT5_DEMO")
                perf_by_strat.setdefault(sid, []).append(
                    float(getattr(mt, "realized_pnl", 0.0) or 0.0)
                )

        # Include M15 backtest runs as supplementary evidence when live DEMO sample is small
        bt_by_strat: dict[str, dict[str, float]] = {}
        bt_lab = getattr(services, "backtest_lab", None)
        if bt_lab is not None:
            for run in getattr(bt_lab, "cached_runs", [])[:200]:
                sid = getattr(run, "strategy_id", None)
                m = getattr(run, "metrics", None)
                if sid and m and sid not in bt_by_strat:
                    bt_by_strat[sid] = {
                        "trades": float(getattr(m, "total_trades", 0) or 0),
                        "pf": float(getattr(m, "profit_factor", 0.0) or 0.0),
                        "exp": float(getattr(m, "expectancy", 0.0) or 0.0),
                        "wr": float(getattr(m, "win_rate", 0.0) or 0.0),
                        "dd": float(getattr(m, "max_drawdown_pct", 0.0) or 0.0),
                        "sharpe": float(getattr(m, "sharpe_ratio", 0.0) or 0.0),
                    }

        items: list[StrategyAllocationItem] = []
        reg = getattr(getattr(services, "strategies", None), "registry", None)
        if reg is None:
            return items

        for strat in reg.list_strategies(enabled_only=False)[:limit]:
            meta = strat.get_metadata()
            sid = meta.strategy_id
            enabled = meta.enabled and (sid not in self.disabled_overrides)
            live_pnls = perf_by_strat.get(sid, [])
            n = len(live_pnls)
            if n > 0:
                wins = sum(1 for x in live_pnls if x > 0)
                gp = sum(x for x in live_pnls if x > 0)
                gl = abs(sum(x for x in live_pnls if x < 0))
                pf = round(gp / gl, 2) if gl > 0 else round(gp, 2)
                exp = round(sum(live_pnls) / n, 2)
                wr = round((wins / n) * 100.0, 1)
                ci_l, ci_h = wilson_ci_95(wins, n)
                status = classify_strategy_status(n, pf, exp, enabled=enabled)
                net_p = round(sum(live_pnls), 2)
                bt_dd = 0.0
                bt_sharpe = 0.0
            elif sid in bt_by_strat:
                bt = bt_by_strat[sid]
                n = int(bt["trades"])
                pf = round(bt["pf"], 2)
                exp = round(bt["exp"], 2)
                wr = round(bt["wr"], 1)
                ci_l, ci_h = wilson_ci_95(int(round(n * wr / 100.0)), n)
                status = (
                    StrategyStatusClass.DISABLED
                    if not enabled
                    else (
                        StrategyStatusClass.POTENTIAL
                        if n >= 20 and pf >= 1.1 and exp > 0
                        else StrategyStatusClass.INSUFFICIENT_EVIDENCE
                    )
                )
                net_p = 0.0
                bt_dd = round(bt["dd"], 2)
                bt_sharpe = round(bt["sharpe"], 2)
            else:
                pf = 0.0
                exp = 0.0
                wr = 0.0
                ci_l, ci_h = (0.0, 0.0)
                status = (
                    StrategyStatusClass.DISABLED
                    if not enabled
                    else StrategyStatusClass.INSUFFICIENT_EVIDENCE
                )
                net_p = 0.0
                bt_dd = 0.0
                bt_sharpe = 0.0

            weight = 0.0
            if enabled:
                if status == StrategyStatusClass.STRONG_VALIDATED:
                    weight = 1.0
                elif status == StrategyStatusClass.POTENTIAL:
                    weight = 0.75
                elif status == StrategyStatusClass.INSUFFICIENT_EVIDENCE:
                    weight = 0.45
                else:
                    weight = 0.2

            items.append(
                StrategyAllocationItem(
                    strategy_id=sid,
                    name=str(getattr(meta, "strategy_name", None) or getattr(meta, "name", sid)),
                    category=str(
                        meta.category.value if hasattr(meta.category, "value") else meta.category
                    ),
                    enabled=enabled,
                    status_class=status,
                    allocation_weight=weight,
                    sample_size=n,
                    win_rate_pct=wr,
                    win_rate_ci_low_pct=ci_l,
                    win_rate_ci_high_pct=ci_h,
                    profit_factor=pf,
                    expectancy=exp,
                    net_profit=net_p,
                    max_drawdown_pct=bt_dd,
                    sharpe_ratio=bt_sharpe,
                    regime_suitability=current_regime,
                )
            )
        return items

    def check_correlation_and_budget(
        self,
        symbol: str,
        open_positions: list[Any],
        equity: float,
        free_margin: float,
        profile: RiskProfileConfig,
        proposed_risk_usd: float,
    ) -> tuple[bool, str]:
        """Prevent duplicate/correlated concentration and over-allocation."""
        if equity <= 0 or free_margin <= 0:
            return False, "Insufficient equity or free margin"
        if proposed_risk_usd <= 0:
            return False, "Monetary risk could not be calculated (>0 required)"
        max_trade_risk = equity * (profile.risk_per_trade_pct / 100.0) * 1.25
        if proposed_risk_usd > max_trade_risk:
            return (
                False,
                f"Per-trade risk {proposed_risk_usd:.2f} exceeds profile cap {max_trade_risk:.2f}",
            )
        sym_up = symbol.upper()
        legs = _currency_legs(sym_up)
        same_sym = 0
        corr_hits = 0
        for p in open_positions:
            if getattr(p, "status", "") != "OPEN":
                continue
            p_sym = str(getattr(p, "symbol", "")).upper()
            if p_sym == sym_up:
                same_sym += 1
            if _currency_legs(p_sym) & legs:
                corr_hits += 1
        if same_sym >= 1:
            return False, f"Duplicate position guard: {sym_up} already has an open position"
        if corr_hits >= profile.max_correlation_cluster:
            return (
                False,
                f"Correlation cluster guard: {corr_hits} open positions share legs {sorted(legs)}",
            )
        if (
            len([p for p in open_positions if getattr(p, "status", "") == "OPEN"])
            >= profile.max_open_positions
        ):
            return False, f"Max open positions ({profile.max_open_positions}) reached"
        return True, "ALLOCATION_APPROVED"
