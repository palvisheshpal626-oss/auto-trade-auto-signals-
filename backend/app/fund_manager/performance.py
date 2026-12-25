"""Module 4 & 5: Performance Intelligence & Profit Projection Engine."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np

from app.fund_manager.models import (
    MonteCarloSummary,
    PerformanceFilter,
    PerformanceIntelligenceReport,
    ProjectionHorizonPoint,
    ProjectionRequest,
    ProjectionResponse,
    ProjectionScenario,
    StrategyPerformanceRow,
    StrategyStatusClass,
)


def wilson_ci_95(wins: int, total: int) -> tuple[float, float]:
    """95% Wilson score confidence interval (returned in percentages 0-100)."""
    if total <= 0:
        return (0.0, 0.0)
    z = 1.96
    p = wins / total
    denom = 1.0 + (z * z) / total
    center = p + (z * z) / (2.0 * total)
    margin = z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)
    low = max(0.0, (center - margin) / denom) * 100.0
    high = min(1.0, (center + margin) / denom) * 100.0
    return (round(low, 2), round(high, 2))


def _parse_dt(val: Any) -> datetime | None:
    if isinstance(val, datetime):
        return val if val.tzinfo else val.replace(tzinfo=UTC)
    if not val:
        return None
    try:
        dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except Exception:
        return None


def _extract_closed_trades(
    services: Any, account_mode: str
) -> tuple[list[dict[str, Any]], float, float, str]:
    """Extract strictly reconciled closed trades + current balance & unrealized PnL."""
    mode = account_mode.upper()
    rows: list[dict[str, Any]] = []
    unrealized = 0.0
    initial_balance = 10000.0
    currency = "USD"

    if mode == "PAPER" and getattr(services, "paper_trading", None) is not None:
        acc = services.paper_trading.broker.recalculate_account()
        initial_balance = float(acc.initial_balance or 10000.0)
        currency = str(acc.currency or "USD")
        unrealized = float(getattr(acc, "unrealized_pnl", 0.0) or 0.0)
        for t in services.paper_trading.broker.trades:
            if str(getattr(t, "mode", "")) == "HISTORICAL_REPLAY":
                continue
            rows.append(
                {
                    "trade_id": t.trade_id,
                    "symbol": t.symbol,
                    "category": str(getattr(t, "asset_class", "FOREX")),
                    "strategy_id": str(getattr(t, "strategy_id", "PAPER") or "PAPER"),
                    "timeframe": str(getattr(t, "timeframe", "M15") or "M15"),
                    "regime": str(getattr(t, "regime", "UNKNOWN") or "UNKNOWN"),
                    "session": str(getattr(t, "session", "OPEN") or "OPEN"),
                    "net_pnl": float(t.net_pnl),
                    "gross_pnl": float(getattr(t, "gross_pnl", t.net_pnl)),
                    "commission": float(getattr(t, "commission", 0.0) or 0.0),
                    "swap": float(getattr(t, "swap", 0.0) or 0.0),
                    "spread_cost": float(getattr(t, "spread_cost", 0.0) or 0.0),
                    "slippage_cost": float(getattr(t, "slippage_cost", 0.0) or 0.0),
                    "risk_amount": float(getattr(t, "risk_amount", 0.0) or 0.0),
                    "holding_seconds": float(getattr(t, "holding_seconds", 0.0) or 0.0),
                    "closed_at": _parse_dt(getattr(t, "closed_at_utc", None)),
                }
            )
        return rows, initial_balance, unrealized, currency

    exe = getattr(services, "execution", None)
    if exe is not None:
        acct = exe.mt5.get_account_info() if getattr(exe, "mt5", None) else None
        if isinstance(acct, dict):
            currency = str(acct.get("currency", "USD") or "USD")
            bal = float(acct.get("balance", 100000.0) or 100000.0)
            eq = float(acct.get("equity", bal) or bal)
            unrealized = round(eq - bal, 2)
            initial_balance = bal
        for p in getattr(exe, "positions", {}).values():
            if getattr(p, "status", "") == "OPEN" and acct is None:
                unrealized += float(getattr(p, "floating_pnl", 0.0) or 0.0)
        for mt in getattr(exe, "trades", []):
            pnl = float(getattr(mt, "realized_pnl", 0.0) or 0.0)
            rows.append(
                {
                    "trade_id": getattr(mt, "trade_id", ""),
                    "symbol": getattr(mt, "symbol", "UNKNOWN"),
                    "category": str(getattr(mt, "asset_class", "FOREX") or "FOREX"),
                    "strategy_id": str(getattr(mt, "strategy_id", "MT5_DEMO") or "MT5_DEMO"),
                    "timeframe": str(getattr(mt, "timeframe", "M15") or "M15"),
                    "regime": str(getattr(mt, "regime", "UNKNOWN") or "UNKNOWN"),
                    "session": str(getattr(mt, "session", "OPEN") or "OPEN"),
                    "net_pnl": pnl,
                    "gross_pnl": pnl,
                    "commission": float(getattr(mt, "commission", 0.0) or 0.0),
                    "swap": float(getattr(mt, "swap", 0.0) or 0.0),
                    "spread_cost": float(getattr(mt, "spread_cost", 0.0) or 0.0),
                    "slippage_cost": float(getattr(mt, "slippage_cost", 0.0) or 0.0),
                    "risk_amount": float(getattr(mt, "risk_amount", 0.0) or 0.0),
                    "holding_seconds": float(getattr(mt, "holding_seconds", 0.0) or 0.0),
                    "closed_at": _parse_dt(
                        getattr(mt, "closed_at_utc", None) or getattr(mt, "opened_at_utc", None)
                    ),
                }
            )
    return rows, initial_balance, round(unrealized, 2), currency


def _apply_filters(rows: list[dict[str, Any]], flt: PerformanceFilter) -> list[dict[str, Any]]:
    now = datetime.now(UTC)
    cutoff: datetime | None = None
    if flt.period == "today":
        cutoff = now.replace(hour=0, minute=0, second=0, microsecond=0)
    elif flt.period == "7d":
        cutoff = now - timedelta(days=7)
    elif flt.period == "30d":
        cutoff = now - timedelta(days=30)
    elif flt.period == "90d":
        cutoff = now - timedelta(days=90)

    start_dt = _parse_dt(flt.start_date) if flt.period == "custom" else cutoff
    end_dt = _parse_dt(flt.end_date) if flt.period == "custom" else None

    out: list[dict[str, Any]] = []
    for r in rows:
        dt = r["closed_at"]
        if start_dt and dt and dt < start_dt:
            continue
        if end_dt and dt and dt > end_dt:
            continue
        if flt.category and r["category"].upper() != flt.category.upper():
            continue
        if flt.symbol and r["symbol"].upper() != flt.symbol.upper():
            continue
        if flt.timeframe and r["timeframe"].upper() != flt.timeframe.upper():
            continue
        if flt.strategy and r["strategy_id"].upper() != flt.strategy.upper():
            continue
        if flt.regime and r["regime"].upper() != flt.regime.upper():
            continue
        out.append(r)
    return out


def classify_strategy_status(
    total_trades: int,
    profit_factor: float,
    expectancy: float,
    enabled: bool = True,
) -> StrategyStatusClass:
    if not enabled:
        return StrategyStatusClass.DISABLED
    if total_trades < 10:
        return StrategyStatusClass.INSUFFICIENT_EVIDENCE
    if total_trades >= 30 and profit_factor >= 1.25 and expectancy > 0:
        return StrategyStatusClass.STRONG_VALIDATED
    if profit_factor >= 1.05 and expectancy > 0:
        return StrategyStatusClass.POTENTIAL
    return StrategyStatusClass.UNDERPERFORMING


def build_performance_report(
    services: Any,
    flt: PerformanceFilter | None = None,
) -> PerformanceIntelligenceReport:
    flt = flt or PerformanceFilter()
    raw_rows, base_bal, unrealized, currency = _extract_closed_trades(services, flt.account_mode)
    rows = _apply_filters(raw_rows, flt)
    rows.sort(key=lambda x: x["closed_at"] or datetime.min.replace(tzinfo=UTC))

    total = len(rows)
    wins = [r for r in rows if r["net_pnl"] > 0]
    losses = [r for r in rows if r["net_pnl"] < 0]
    breakevens = [r for r in rows if r["net_pnl"] == 0]

    gross_profit = sum(r["net_pnl"] for r in wins)
    gross_loss = abs(sum(r["net_pnl"] for r in losses))
    net_profit = sum(r["net_pnl"] for r in rows)
    pf = (
        round(gross_profit / gross_loss, 3)
        if gross_loss > 0
        else (round(gross_profit, 3) if gross_profit > 0 else 0.0)
    )
    win_rate = round((len(wins) / total) * 100.0, 2) if total > 0 else 0.0
    loss_rate = round((len(losses) / total) * 100.0, 2) if total > 0 else 0.0
    expectancy = round(net_profit / total, 2) if total > 0 else 0.0
    avg_win = round(gross_profit / len(wins), 2) if wins else 0.0
    avg_loss = round(gross_loss / len(losses), 2) if losses else 0.0

    r_multiples: list[float] = []
    for r in rows:
        risk_u = r["risk_amount"] if r["risk_amount"] > 0 else (avg_loss if avg_loss > 0 else 100.0)
        r_multiples.append(r["net_pnl"] / risk_u)
    avg_r = round(float(np.mean(r_multiples)), 3) if r_multiples else 0.0

    # Equity & Drawdown curve
    eq = (
        max(base_bal - net_profit, 100.0)
        if flt.account_mode.upper() != "PAPER"
        else base_bal - net_profit
    )
    if eq <= 0:
        eq = 10000.0
    peak = eq
    max_dd = 0.0
    cur_dd = 0.0
    eq_curve: list[dict[str, Any]] = []
    daily_map: dict[str, float] = {}
    max_cw = 0
    max_cl = 0
    cw = 0
    cl = 0

    for idx, r in enumerate(rows, start=1):
        pnl = r["net_pnl"]
        eq += pnl
        if eq > peak:
            peak = eq
        dd = ((peak - eq) / peak) * 100.0 if peak > 0 else 0.0
        max_dd = max(max_dd, dd)
        cur_dd = dd
        dt = r["closed_at"]
        d_key = dt.date().isoformat() if dt else f"trade-{idx}"
        daily_map[d_key] = round(daily_map.get(d_key, 0.0) + pnl, 2)
        eq_curve.append(
            {
                "index": idx,
                "timestamp": dt.isoformat() if dt else d_key,
                "equity": round(eq, 2),
                "drawdown_pct": round(dd, 2),
                "net_pnl": round(pnl, 2),
            }
        )
        if pnl > 0:
            cw += 1
            cl = 0
            max_cw = max(max_cw, cw)
        elif pnl < 0:
            cl += 1
            cw = 0
            max_cl = max(max_cl, cl)

    pnls = (
        np.array([r["net_pnl"] for r in rows], dtype=float) if rows else np.array([], dtype=float)
    )
    sharpe = 0.0
    sortino = 0.0
    if len(pnls) >= 2:
        sd = float(np.std(pnls, ddof=1))
        if sd > 0:
            sharpe = round(float(np.mean(pnls) / sd) * math.sqrt(len(pnls)), 3)
        neg = pnls[pnls < 0]
        if len(neg) >= 2:
            dsd = float(np.std(neg, ddof=1))
            if dsd > 0:
                sortino = round(float(np.mean(pnls) / dsd) * math.sqrt(len(pnls)), 3)

    recovery_factor = (
        round(net_profit / (peak * max_dd / 100.0), 3) if max_dd > 0 and peak > 0 else 0.0
    )
    net_ret_pct = round((net_profit / max(base_bal - net_profit, 1.0)) * 100.0, 2) if rows else 0.0

    # Strategy Comparison Table
    by_strat: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_strat.setdefault(r["strategy_id"], []).append(r)

    strat_rows: list[StrategyPerformanceRow] = []
    for sid, s_trades in sorted(
        by_strat.items(), key=lambda kv: sum(t["net_pnl"] for t in kv[1]), reverse=True
    ):
        s_tot = len(s_trades)
        s_wins = [t for t in s_trades if t["net_pnl"] > 0]
        s_losses = [t for t in s_trades if t["net_pnl"] < 0]
        s_gp = sum(t["net_pnl"] for t in s_wins)
        s_gl = abs(sum(t["net_pnl"] for t in s_losses))
        s_net = sum(t["net_pnl"] for t in s_trades)
        s_pf = round(s_gp / s_gl, 3) if s_gl > 0 else (round(s_gp, 3) if s_gp > 0 else 0.0)
        s_exp = round(s_net / s_tot, 2) if s_tot > 0 else 0.0
        s_wr = round((len(s_wins) / s_tot) * 100.0, 2) if s_tot > 0 else 0.0
        ci_l, ci_h = wilson_ci_95(len(s_wins), s_tot)
        s_pnls = np.array([t["net_pnl"] for t in s_trades], dtype=float)
        s_sharpe = 0.0
        if len(s_pnls) >= 2 and float(np.std(s_pnls, ddof=1)) > 0:
            s_sharpe = round(
                float(np.mean(s_pnls) / np.std(s_pnls, ddof=1)) * math.sqrt(len(s_pnls)), 3
            )
        s_avg_r = round(
            float(np.mean([t["net_pnl"] / max(t["risk_amount"], 100.0) for t in s_trades])), 3
        )
        # Strategy DD
        s_eq = 10000.0
        s_peak = s_eq
        s_mdd = 0.0
        for t in s_trades:
            s_eq += t["net_pnl"]
            s_peak = max(s_peak, s_eq)
            s_mdd = max(s_mdd, ((s_peak - s_eq) / s_peak) * 100.0 if s_peak > 0 else 0.0)
        strat_rows.append(
            StrategyPerformanceRow(
                strategy_id=sid,
                total_trades=s_tot,
                win_rate_pct=s_wr,
                win_rate_ci_low_pct=ci_l,
                win_rate_ci_high_pct=ci_h,
                net_profit=round(s_net, 2),
                profit_factor=s_pf,
                expectancy=s_exp,
                max_drawdown_pct=round(s_mdd, 2),
                avg_r_multiple=s_avg_r,
                sharpe_ratio=s_sharpe,
                status_class=classify_strategy_status(s_tot, s_pf, s_exp, enabled=True),
                sample_size=s_tot,
            )
        )

    # Regime & Session breakdown
    regime_map: dict[str, list[float]] = {}
    session_map: dict[str, list[float]] = {}
    for r in rows:
        regime_map.setdefault(r["regime"], []).append(r["net_pnl"])
        session_map.setdefault(r["session"], []).append(r["net_pnl"])

    return PerformanceIntelligenceReport(
        account_mode=flt.account_mode.upper(),
        currency=currency,
        filters=flt.model_dump(),
        total_trades=total,
        winning_trades=len(wins),
        losing_trades=len(losses),
        breakeven_trades=len(breakevens),
        win_rate_pct=win_rate,
        win_rate_ci_95=wilson_ci_95(len(wins), total),
        loss_rate_pct=loss_rate,
        gross_profit=round(gross_profit, 2),
        gross_loss=round(gross_loss, 2),
        net_profit=round(net_profit, 2),
        net_return_pct=net_ret_pct,
        unrealized_pnl=unrealized,
        profit_factor=pf,
        expectancy=expectancy,
        average_win=avg_win,
        average_loss=avg_loss,
        average_r_multiple=avg_r,
        max_drawdown_pct=round(max_dd, 2),
        current_drawdown_pct=round(cur_dd, 2),
        recovery_factor=recovery_factor,
        sharpe_ratio=sharpe,
        sortino_ratio=sortino,
        consecutive_wins=max_cw,
        consecutive_losses=max_cl,
        avg_holding_minutes=round(
            (sum(r["holding_seconds"] for r in rows) / total / 60.0) if total > 0 else 0.0, 1
        ),
        largest_win=round(max((r["net_pnl"] for r in wins), default=0.0), 2),
        largest_loss=round(min((r["net_pnl"] for r in losses), default=0.0), 2),
        total_commission=round(sum(r["commission"] for r in rows), 2),
        total_swap=round(sum(r["swap"] for r in rows), 2),
        total_spread_cost=round(sum(r["spread_cost"] for r in rows), 2),
        total_slippage_cost=round(sum(r["slippage_cost"] for r in rows), 2),
        sample_reliable=total >= 30,
        strategy_comparison=strat_rows,
        equity_curve=eq_curve[-120:],
        daily_pnl=[{"date": k, "pnl": v} for k, v in list(daily_map.items())[-60:]],
        regime_breakdown=[
            {"regime": k, "trades": len(v), "net_pnl": round(sum(v), 2)}
            for k, v in regime_map.items()
        ],
        session_breakdown=[
            {"session": k, "trades": len(v), "net_pnl": round(sum(v), 2)}
            for k, v in session_map.items()
        ],
    )


def run_profit_projection(services: Any, req: ProjectionRequest) -> ProjectionResponse:
    """Module 5: Conservative/Base/Optimistic projections + 500-path Monte Carlo."""
    raw_rows, _, _, _ = _extract_closed_trades(services, req.account_mode)
    use_hist = req.use_historical_if_sufficient and len(raw_rows) >= 30

    if use_hist:
        hist_pnls = np.array([r["net_pnl"] for r in raw_rows], dtype=float)
        win_rate = float(np.mean(hist_pnls > 0))
        wins = hist_pnls[hist_pnls > 0]
        losses = np.abs(hist_pnls[hist_pnls < 0])
        avg_win = float(np.mean(wins)) if len(wins) > 0 else req.average_win_amount
        avg_loss = float(np.mean(losses)) if len(losses) > 0 else req.average_loss_amount
        basis_note = f"CALIBRATED_FROM_{len(raw_rows)}_HISTORICAL_TRADES (still non-predictive)"
    else:
        win_rate = req.expected_win_rate_pct / 100.0
        avg_win = req.average_win_amount
        avg_loss = req.average_loss_amount
        basis_note = (
            f"HYPOTHETICAL_ASSUMPTIONS ({len(raw_rows)} closed trades; need >=30 for calibration)"
        )

    horizons_m = [1, 3, 6, 12, 24]
    exp_per_trade_base = win_rate * avg_win - (1.0 - win_rate) * avg_loss - req.cost_per_trade

    scenario_defs = [
        ("Conservative", 0.5, 1.35, "0.5x expectancy, 1.35x drawdown sensitivity"),
        ("Base", 1.0, 1.0, "1.0x expectancy from inputs/history, 1.0x drawdown"),
        ("Optimistic", 1.35, 0.8, "1.35x expectancy, 0.8x drawdown sensitivity"),
    ]
    scenarios: list[ProjectionScenario] = []
    for s_name, mult, dd_mult, desc in scenario_defs:
        pts: list[ProjectionHorizonPoint] = []
        for m in horizons_m:
            cap = req.initial_capital
            gross_total = 0.0
            cost_total = 0.0
            for _ in range(m):
                scale = (cap / req.initial_capital) if req.compounding else 1.0
                month_costs = req.expected_trades_per_month * req.cost_per_trade * scale
                month_net = req.expected_trades_per_month * exp_per_trade_base * mult * scale
                month_gross = month_net + month_costs
                gross_total += month_gross
                cost_total += month_costs
                cap = max(0.0, cap + month_net)
            pts.append(
                ProjectionHorizonPoint(
                    months=m,
                    starting_capital=round(req.initial_capital, 2),
                    estimated_gross_profit=round(gross_total, 2),
                    estimated_costs=round(cost_total, 2),
                    estimated_net_profit=round(cap - req.initial_capital, 2),
                    estimated_ending_capital=round(cap, 2),
                    drawdown_sensitivity_pct=round(
                        min(95.0, req.max_drawdown_assumption_pct * dd_mult), 2
                    ),
                )
            )
        scenarios.append(ProjectionScenario(name=s_name, assumptions=desc, horizons=pts))

    # 500-path 12-month Monte Carlo simulation
    rng = np.random.default_rng(42)
    n_sims = 500
    n_trades_12m = req.expected_trades_per_month * 12
    ending_caps: list[float] = []
    hit_5 = 0
    hit_10 = 0
    hit_20 = 0
    hist_pool = np.array([r["net_pnl"] for r in raw_rows], dtype=float) if use_hist else None

    for _ in range(n_sims):
        cap = req.initial_capital
        peak = cap
        max_dd = 0.0
        for _ in range(n_trades_12m):
            scale = (cap / req.initial_capital) if req.compounding else 1.0
            if hist_pool is not None:
                pnl = float(rng.choice(hist_pool)) * scale
            else:
                is_win = rng.random() < win_rate
                pnl = ((avg_win if is_win else -avg_loss) - req.cost_per_trade) * scale
            cap = max(0.0, cap + pnl)
            if cap > peak:
                peak = cap
            dd = ((peak - cap) / peak) * 100.0 if peak > 0 else 0.0
            max_dd = max(max_dd, dd)
        ending_caps.append(cap)
        if max_dd >= 5.0:
            hit_5 += 1
        if max_dd >= 10.0:
            hit_10 += 1
        if max_dd >= 20.0:
            hit_20 += 1

    arr = np.array(ending_caps, dtype=float)
    mc = MonteCarloSummary(
        simulations=n_sims,
        horizon_months=12,
        data_basis="HISTORICAL_BOOTSTRAP" if use_hist else "HYPOTHETICAL_ASSUMPTIONS",
        median_ending_capital=round(float(np.median(arr)), 2),
        p10_ending_capital=round(float(np.percentile(arr, 10)), 2),
        p90_ending_capital=round(float(np.percentile(arr, 90)), 2),
        prob_dd_5pct=round((hit_5 / n_sims) * 100.0, 1),
        prob_dd_10pct=round((hit_10 / n_sims) * 100.0, 1),
        prob_dd_20pct=round((hit_20 / n_sims) * 100.0, 1),
        limitations=[
            "Assumes stationary trade distribution across 12 months.",
            "Does not model broker gap risk or sudden regime black swans.",
            "Use for drawdown stress-testing, not profit guarantees.",
        ],
    )
    return ProjectionResponse(
        is_hypothetical=not use_hist,
        data_basis_note=basis_note,
        currency=req.account_currency,
        scenarios=scenarios,
        monte_carlo=mc,
    )
