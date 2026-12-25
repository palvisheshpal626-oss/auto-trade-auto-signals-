"""QuantResearchEngine: Edge Discovery, Purged CV, Portfolio Opt, Risk-of-Ruin & Drift."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import numpy as np
from loguru import logger

from app.fund_manager.performance import _extract_closed_trades, wilson_ci_95
from app.quant_research.models import (
    AdaptiveSizingRequest,
    AdaptiveSizingResult,
    DriftMonitoringReport,
    EdgeCandidateRecord,
    EdgeDiscoveryReport,
    EdgeDiscoveryRequest,
    ExecutionIntelligenceReport,
    PortfolioAllocationWeight,
    PortfolioOptimizationReport,
    PurgedCVFoldResult,
    PurgedCVRequest,
    PurgedCVValidationReport,
    RiskOfRuinReport,
    RiskOfRuinRequest,
    ShadowTournamentEntry,
    ShadowTournamentReport,
    StrategyCorrelationEntry,
    StrategyDriftItem,
    TradeAttributionItem,
)
from app.research.backtester import PerformanceCalculator, VectorizedBacktestRunner
from app.research.models import BacktestConfig, TransactionCostConfig


def _session_from_dt(dt: datetime | None) -> str:
    if dt is None:
        return "UNKNOWN"
    h = dt.astimezone(UTC).hour
    if 12 <= h < 16:
        return "LONDON_NY_OVERLAP"
    if 7 <= h < 16:
        return "LONDON"
    if 13 <= h < 21:
        return "NEW_YORK"
    return "ASIAN"


class QuantResearchEngine:
    """Quantitative research engine connected to M01-M24 & AutonomousFundManager."""

    def __init__(self, services: Any) -> None:
        self.services = services
        self.runner = VectorizedBacktestRunner()
        self.perf_calc = PerformanceCalculator()
        self.suspended_strategies: dict[str, str] = {}
        self.edge_records: list[EdgeCandidateRecord] = []
        self.cv_records: list[PurgedCVValidationReport] = []
        self.tournaments: list[ShadowTournamentReport] = []

    async def start(self) -> None:
        self._ensure_tables()
        self._restore_records()
        logger.info(
            "QuantResearchEngine initialized (suspended={}).", len(self.suspended_strategies)
        )

    async def shutdown(self) -> None:
        return None

    def _ensure_tables(self) -> None:
        sqlite = getattr(self.services, "sqlite", None)
        if sqlite is None:
            return
        try:
            with sqlite.transaction() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS quant_edge_discoveries (
                        edge_id TEXT PRIMARY KEY,
                        payload_json TEXT NOT NULL,
                        discovered_at_utc TEXT NOT NULL
                    );
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS quant_cv_validations (
                        validation_id TEXT PRIMARY KEY,
                        payload_json TEXT NOT NULL,
                        created_at_utc TEXT NOT NULL
                    );
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS quant_suspended_strategies (
                        strategy_id TEXT PRIMARY KEY,
                        reason TEXT NOT NULL,
                        suspended_at_utc TEXT NOT NULL
                    );
                    """
                )
        except Exception as exc:
            logger.warning("QuantResearch table setup skipped: {}", exc)

    def _restore_records(self) -> None:
        sqlite = getattr(self.services, "sqlite", None)
        if sqlite is None:
            return
        try:
            with sqlite.transaction() as conn:
                try:
                    e_rows = conn.execute(
                        "SELECT payload_json FROM quant_edge_discoveries "
                        "ORDER BY discovered_at_utc DESC LIMIT 60"
                    ).fetchall()
                    self.edge_records = [
                        EdgeCandidateRecord.model_validate_json(r["payload_json"]) for r in e_rows
                    ]
                except Exception:
                    pass
                try:
                    c_rows = conn.execute(
                        "SELECT payload_json FROM quant_cv_validations "
                        "ORDER BY created_at_utc DESC LIMIT 30"
                    ).fetchall()
                    self.cv_records = [
                        PurgedCVValidationReport.model_validate_json(r["payload_json"]) for r in c_rows
                    ]
                except Exception:
                    pass
                try:
                    s_rows = conn.execute(
                        "SELECT strategy_id, reason FROM quant_suspended_strategies"
                    ).fetchall()
                    self.suspended_strategies = {r["strategy_id"]: r["reason"] for r in s_rows}
                except Exception:
                    pass
        except Exception:
            pass

    def _get_historical_bars(self, symbol: str, timeframe: str, count: int) -> list[dict[str, Any]]:
        bars = self.services.chart_ta.get_candles(symbol, timeframe, count=count)
        out: list[dict[str, Any]] = []
        for b in bars:
            if hasattr(b, "model_dump"):
                d = b.model_dump()
            elif isinstance(b, dict):
                d = dict(b)
            else:
                d = {
                    "timestamp_utc": getattr(b, "timestamp_utc", ""),
                    "open": float(getattr(b, "open", 0.0)),
                    "high": float(getattr(b, "high", 0.0)),
                    "low": float(getattr(b, "low", 0.0)),
                    "close": float(getattr(b, "close", 0.0)),
                    "tick_volume": float(getattr(b, "tick_volume", 0.0)),
                }
            ts = d.get("timestamp_utc")
            if isinstance(ts, datetime):
                d["timestamp_utc"] = ts.isoformat()
            out.append(d)
        return out

    # --- 1. AI Edge Discovery Engine ---

    def run_edge_discovery(self, req: EdgeDiscoveryRequest) -> EdgeDiscoveryReport:
        reg = self.services.strategies.registry
        candidates: list[EdgeCandidateRecord] = []
        unavailable: list[str] = []

        for sym in req.symbols[:10]:
            for tf in req.timeframes[:4]:
                bars = self._get_historical_bars(sym, tf, req.bars_count)
                if len(bars) < 120:
                    unavailable.append(f"{sym}:{tf} ({len(bars)} bars < 120)")
                    continue
                for sid in req.strategy_ids[:15]:
                    strat = reg.get(sid)
                    if strat is None:
                        continue
                    cfg = BacktestConfig(
                        strategy_id=sid,
                        symbol=sym,
                        timeframe=tf,
                        initial_capital=10000.0,
                    )
                    base_cost = TransactionCostConfig(spread_points=12.0, slippage_points=2.0)
                    stress_cost = TransactionCostConfig(
                        spread_points=12.0 * req.spread_stress_mult,
                        slippage_points=2.0 * req.spread_stress_mult,
                    )
                    try:
                        res_b = self.runner.run_slice(strat, bars, cfg, base_cost)
                        trades_b = res_b["trades"]
                        m_b = res_b.get("metrics") or self.perf_calc.compute(
                            trades_b, res_b["equity_curve"], cfg.initial_capital
                        )
                        res_s = self.runner.run_slice(strat, bars, cfg, stress_cost)
                        m_s = res_s.get("metrics") or self.perf_calc.compute(
                            res_s["trades"], res_s["equity_curve"], cfg.initial_capital
                        )
                    except Exception as exc:
                        candidates.append(
                            EdgeCandidateRecord(
                                edge_id=f"edge_{uuid.uuid4().hex[:10]}",
                                symbol=sym,
                                timeframe=tf,
                                strategy_id=sid,
                                total_trades=0,
                                win_rate_pct=0.0,
                                win_rate_ci_95=(0.0, 0.0),
                                net_expectancy=0.0,
                                profit_factor=0.0,
                                max_drawdown_pct=0.0,
                                stressed_net_expectancy=0.0,
                                cost_sensitivity_pct=100.0,
                                validation_status="REJECTED_ERROR",
                                rejection_reason=str(exc)[:100],
                            )
                        )
                        continue

                    n_tr = int(m_b.total_trades)
                    wins = sum(1 for t in trades_b if t.net_pnl > 0)
                    ci_95 = wilson_ci_95(wins, n_tr)
                    cost_sens = (
                        round(
                            ((m_b.expectancy - m_s.expectancy) / max(abs(m_b.expectancy), 1e-6))
                            * 100.0,
                            1,
                        )
                        if n_tr > 0
                        else 100.0
                    )

                    status = "CANDIDATE_VALIDATED"
                    rej = ""
                    if n_tr < req.min_sample_size:
                        status = "REJECTED_LOW_SAMPLE"
                        rej = f"Sample {n_tr} < min {req.min_sample_size}"
                    elif m_b.expectancy <= 0 or m_b.profit_factor < req.min_profit_factor:
                        status = "REJECTED_NEGATIVE_EDGE"
                        rej = (
                            f"Exp={m_b.expectancy:.2f}, "
                            f"PF={m_b.profit_factor:.2f} < {req.min_profit_factor}"
                        )
                    elif m_s.expectancy <= 0:
                        status = "REJECTED_COST_SENSITIVE"
                        rej = (
                            f"Stressed exp ({m_s.expectancy:.2f}) <= 0 "
                            f"at {req.spread_stress_mult}x spread"
                        )

                    rec = EdgeCandidateRecord(
                        edge_id=f"edge_{uuid.uuid4().hex[:10]}",
                        symbol=sym,
                        timeframe=tf,
                        strategy_id=sid,
                        total_trades=n_tr,
                        win_rate_pct=round(m_b.win_rate, 2),
                        win_rate_ci_95=ci_95,
                        net_expectancy=round(m_b.expectancy, 2),
                        profit_factor=round(m_b.profit_factor, 2),
                        max_drawdown_pct=round(m_b.max_drawdown_pct, 2),
                        stressed_net_expectancy=round(m_s.expectancy, 2),
                        cost_sensitivity_pct=cost_sens,
                        validation_status=status,
                        rejection_reason=rej,
                    )
                    candidates.append(rec)
                    self._persist_edge(rec)

        candidates.sort(
            key=lambda c: (c.validation_status == "CANDIDATE_VALIDATED", c.net_expectancy),
            reverse=True,
        )
        self.edge_records = (candidates + self.edge_records)[:60]
        val_n = sum(1 for c in candidates if c.validation_status == "CANDIDATE_VALIDATED")
        return EdgeDiscoveryReport(
            total_tested=len(candidates),
            validated_count=val_n,
            rejected_count=len(candidates) - val_n,
            candidates=candidates,
            unavailable_datasets=unavailable,
        )

    def _persist_edge(self, rec: EdgeCandidateRecord) -> None:
        sqlite = getattr(self.services, "sqlite", None)
        if sqlite is None:
            return
        try:
            with sqlite.transaction() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO quant_edge_discoveries "
                    "(edge_id, payload_json, discovered_at_utc) VALUES (?, ?, ?);",
                    (rec.edge_id, rec.model_dump_json(), rec.discovered_at_utc),
                )
        except Exception:
            pass

    # --- 2. Advanced Purged Walk-Forward Validation Lab ---

    def run_purged_cv(self, req: PurgedCVRequest) -> PurgedCVValidationReport:
        strat = self.services.strategies.registry.get(req.strategy_id)
        bars = self._get_historical_bars(req.symbol, req.timeframe, req.bars_count)
        rej: list[str] = []
        if strat is None:
            return PurgedCVValidationReport(
                validation_id=f"pcv_{uuid.uuid4().hex[:10]}",
                symbol=req.symbol,
                timeframe=req.timeframe,
                strategy_id=req.strategy_id,
                passed_validation=False,
                rejection_reasons=[f"Strategy {req.strategy_id} not found"],
            )
        if len(bars) < 150:
            return PurgedCVValidationReport(
                validation_id=f"pcv_{uuid.uuid4().hex[:10]}",
                symbol=req.symbol,
                timeframe=req.timeframe,
                strategy_id=req.strategy_id,
                passed_validation=False,
                rejection_reasons=[f"Insufficient bars ({len(bars)} < 150) for Purged CV"],
            )

        n = len(bars)
        fold_size = n // (req.folds + 1)
        folds_out: list[PurgedCVFoldResult] = []
        oos_pnls: list[float] = []
        sym_u = req.symbol.upper()
        if "XAU" in sym_u or "GOLD" in sym_u:
            pip_sz, pt_sz, cs_sz = 0.1, 0.01, 100.0
        elif "JPY" in sym_u:
            pip_sz, pt_sz, cs_sz = 0.01, 0.001, 100_000.0
        elif any(c in sym_u for c in ("BTC", "ETH", "SOL")):
            pip_sz, pt_sz, cs_sz = 1.0, 0.01, 1.0
        else:
            pip_sz, pt_sz, cs_sz = 0.0001, 0.00001, 100_000.0
        try:
            bt_eng = getattr(self.services, "backtesting", None)
            if bt_eng is not None and getattr(bt_eng, "data_manager", None) is not None:
                sp = bt_eng.data_manager.get_symbol_spec(req.symbol)
                pip_sz = float(sp.get("pip_size", pip_sz) or pip_sz)
                pt_sz = float(sp.get("point_size", pt_sz) or pt_sz)
                cs_sz = float(sp.get("contract_size", cs_sz) or cs_sz)
        except Exception:
            pass
        base_cost = TransactionCostConfig(
            spread_points=12.0,
            slippage_points=2.0,
            pip_size=pip_sz,
            point_size=pt_sz,
            contract_size=cs_sz,
        )
        cfg = BacktestConfig(
            strategy_id=req.strategy_id,
            symbol=req.symbol,
            timeframe=req.timeframe,
            initial_capital=10000.0,
        )

        for k in range(req.folds):
            train_end = max(80, (k + 1) * fold_size - req.embargo_bars)
            test_start = min(n - 30, train_end + req.embargo_bars)
            test_end = min(n, test_start + fold_size)
            if test_end - test_start < 20:
                continue
            test_bars = bars[test_start:test_end]
            res_f = self.runner.run_slice(strat, test_bars, cfg, base_cost)
            tr = res_f["trades"]
            m = res_f.get("metrics") or self.perf_calc.compute(
                tr, res_f["equity_curve"], cfg.initial_capital
            )
            oos_pnls.extend([t.net_pnl for t in tr])
            folds_out.append(
                PurgedCVFoldResult(
                    fold=k + 1,
                    train_bars=train_end,
                    embargo_bars=req.embargo_bars,
                    test_bars=len(test_bars),
                    oos_trades=int(m.total_trades),
                    oos_win_rate_pct=round(m.win_rate, 2),
                    oos_net_pnl=round(m.net_profit, 2),
                    oos_profit_factor=round(m.profit_factor, 2),
                    oos_max_dd_pct=round(m.max_drawdown_pct, 2),
                )
            )

        # Cost stress test (1x, 1.5x, 2x) on final 35% OOS slice
        oos_slice = bars[int(n * 0.65) :]
        cost_stress: list[dict[str, Any]] = []
        for mult in (1.0, 1.5, 2.0):
            c_cfg = TransactionCostConfig(
                spread_points=12.0 * mult,
                slippage_points=2.0 * mult,
                pip_size=pip_sz,
                point_size=pt_sz,
                contract_size=cs_sz,
            )
            res_cs = self.runner.run_slice(strat, oos_slice, cfg, c_cfg)
            m = res_cs.get("metrics") or self.perf_calc.compute(
                res_cs["trades"], res_cs["equity_curve"], cfg.initial_capital
            )
            cost_stress.append(
                {
                    "cost_multiplier": mult,
                    "trades": int(m.total_trades),
                    "net_profit": round(m.net_profit, 2),
                    "profit_factor": round(m.profit_factor, 2),
                    "expectancy": round(m.expectancy, 2),
                }
            )

        total_oos = len(oos_pnls)
        gp = sum(x for x in oos_pnls if x > 0)
        gl = abs(sum(x for x in oos_pnls if x < 0))
        oos_pf = round(gp / gl, 2) if gl > 0 else (round(gp, 2) if gp > 0 else 0.0)
        oos_exp = round(sum(oos_pnls) / total_oos, 2) if total_oos > 0 else 0.0

        if total_oos < 10:
            rej.append(f"Insufficient OOS trades ({total_oos} < 10)")
        if oos_exp <= 0:
            rej.append(f"Negative/zero OOS expectancy ({oos_exp})")
        if oos_pf < 1.1:
            rej.append(f"OOS Profit Factor {oos_pf} < 1.10")

        rep = PurgedCVValidationReport(
            validation_id=f"pcv_{uuid.uuid4().hex[:10]}",
            symbol=req.symbol,
            timeframe=req.timeframe,
            strategy_id=req.strategy_id,
            strategy_version=str(strat.get_metadata().strategy_version),
            folds=folds_out,
            cost_stress_results=cost_stress,
            overall_oos_trades=total_oos,
            overall_oos_expectancy=oos_exp,
            overall_oos_pf=oos_pf,
            passed_validation=len(rej) == 0,
            rejection_reasons=rej,
        )
        self.cv_records.insert(0, rep)
        self.cv_records = self.cv_records[:30]
        sqlite = getattr(self.services, "sqlite", None)
        if sqlite is not None:
            try:
                with sqlite.transaction() as conn:
                    conn.execute(
                        "INSERT OR REPLACE INTO quant_cv_validations "
                        "(validation_id, payload_json, created_at_utc) VALUES (?, ?, ?);",
                        (rep.validation_id, rep.model_dump_json(), rep.created_at_utc),
                    )
            except Exception:
                pass
        return rep

    # --- 3. Multi-Strategy Portfolio Optimizer ---

    def optimize_portfolio(
        self, allocation_method: str = "CAPPED_EQUAL_RISK"
    ) -> PortfolioOptimizationReport:
        bt_runs = getattr(getattr(self.services, "backtest_lab", None), "cached_runs", [])
        strat_series: dict[str, list[float]] = {}
        strat_stats: dict[str, dict[str, float]] = {}

        for run in bt_runs[:150]:
            sid = getattr(run, "strategy_id", None)
            m = getattr(run, "metrics", None)
            if not sid or not m:
                continue
            eq = getattr(run, "equity_curve", []) or []
            pnls = [float(getattr(p, "equity", 0.0)) for p in eq[-40:]]
            if len(pnls) >= 5:
                rets = np.diff(np.asarray(pnls, dtype=float))
                strat_series[sid] = rets.tolist()
            if sid not in strat_stats:
                strat_stats[sid] = {
                    "expectancy": float(getattr(m, "expectancy", 0.0) or 0.0),
                    "max_dd": max(1.0, float(getattr(m, "max_drawdown_pct", 5.0) or 5.0)),
                }

        sids = list(strat_stats.keys())[:15]
        corr_pairs: list[StrategyCorrelationEntry] = []
        avg_corr_map: dict[str, float] = {s: 0.0 for s in sids}
        warnings: list[str] = []

        for i in range(len(sids)):
            for j in range(i + 1, len(sids)):
                sa, sb = sids[i], sids[j]
                xa, xb = strat_series.get(sa, []), strat_series.get(sb, [])
                n_min = min(len(xa), len(xb))
                corr = 0.0
                if n_min >= 5 and np.std(xa[:n_min]) > 0 and np.std(xb[:n_min]) > 0:
                    corr = float(np.corrcoef(xa[:n_min], xb[:n_min])[0, 1])
                corr = round(corr, 3)
                corr_pairs.append(
                    StrategyCorrelationEntry(strategy_a=sa, strategy_b=sb, correlation=corr)
                )
                avg_corr_map[sa] += abs(corr)
                avg_corr_map[sb] += abs(corr)
                if corr >= 0.75:
                    warnings.append(f"High correlation ({corr}) between {sa} and {sb}")

        raw_weights: dict[str, float] = {}
        for s in sids:
            st = strat_stats[s]
            inv_dd = 1.0 / max(st["max_dd"], 1.0)
            corr_pen = 1.0 / (1.0 + (avg_corr_map[s] / max(len(sids) - 1, 1)))
            raw_weights[s] = max(0.01, inv_dd * corr_pen)

        tot_raw = sum(raw_weights.values()) or 1.0
        cap_max = 0.25 if len(sids) >= 4 else 0.50
        weights_out: list[PortfolioAllocationWeight] = []
        for s in sids:
            rw = raw_weights[s] / tot_raw
            cw = min(cap_max, rw)
            weights_out.append(
                PortfolioAllocationWeight(
                    strategy_id=s,
                    allocation_method=allocation_method,
                    raw_weight=round(rw, 4),
                    capped_weight=round(cw, 4),
                    risk_contribution_pct=round(cw * 100.0, 2),
                    expectancy=round(strat_stats[s]["expectancy"], 2),
                    max_drawdown_pct=round(strat_stats[s]["max_dd"], 2),
                    avg_correlation=round(avg_corr_map[s] / max(len(sids) - 1, 1), 3),
                )
            )
        # Re-normalize capped weights to sum <= 1.0
        tot_c = sum(w.capped_weight for w in weights_out) or 1.0
        if tot_c > 1.0:
            for w in weights_out:
                w.capped_weight = round(w.capped_weight / tot_c, 4)
                w.risk_contribution_pct = round(w.capped_weight * 100.0, 2)

        return PortfolioOptimizationReport(
            allocation_method=allocation_method,
            strategies_evaluated=len(sids),
            weights=weights_out,
            correlation_pairs=corr_pairs[:40],
            concentration_warnings=warnings[:10],
        )

    # --- 5. Execution Intelligence & Pre-Trade Cost Gate ---

    def build_execution_intelligence(
        self, account_mode: str = "MT5_DEMO"
    ) -> ExecutionIntelligenceReport:
        exe = getattr(self.services, "execution", None)
        orders = list(getattr(exe, "orders", {}).values()) if exe else []
        slips = [abs(float(getattr(o, "slippage_signed", 0.0) or 0.0)) for o in orders]
        rejs = sum(1 for o in orders if "REJECT" in str(getattr(o, "status", "")).upper())
        partials = sum(1 for o in orders if "PARTIAL" in str(getattr(o, "status", "")).upper())

        by_sym: dict[str, list[Any]] = {}
        fill_dist: dict[str, int] = {}
        for o in orders:
            sym = str(getattr(o, "symbol", "UNKNOWN"))
            by_sym.setdefault(sym, []).append(o)
            fm = str(getattr(o, "filling_mode_used", "IOC") or "IOC")
            fill_dist[fm] = fill_dist.get(fm, 0) + 1

        sym_stats = [
            {
                "symbol": sym,
                "orders": len(olist),
                "avg_slippage": round(
                    float(
                        np.mean(
                            [abs(float(getattr(x, "slippage_signed", 0.0) or 0.0)) for x in olist]
                        )
                    ),
                    4,
                ),
                "rejections": sum(
                    1 for x in olist if "REJECT" in str(getattr(x, "status", "")).upper()
                ),
            }
            for sym, olist in by_sym.items()
        ]
        return ExecutionIntelligenceReport(
            account_mode=account_mode,
            total_orders_analyzed=len(orders),
            avg_slippage_points=round(float(np.mean(slips)), 4) if slips else 0.0,
            max_slippage_points=round(float(np.max(slips)), 4) if slips else 0.0,
            rejection_rate_pct=round((rejs / len(orders)) * 100.0, 2) if orders else 0.0,
            partial_fill_count=partials,
            symbol_stats=sym_stats,
            filling_mode_distribution=fill_dist,
        )

    def check_execution_cost_edge(
        self, symbol: str, spread_points: float | None, expected_reward_usd: float, risk_usd: float
    ) -> tuple[bool, str]:
        """Reject trades whose expected edge is consumed by spread/slippage costs."""
        if risk_usd <= 0:
            return False, "Monetary risk <= 0 (blocked by cost-edge gate)"
        sp = float(spread_points or 0.0)
        if sp > 45.0:
            return False, f"Spread {sp:.1f} pts exceeds quant execution limit (45.0 pts)"
        if expected_reward_usd <= risk_usd * 0.5:
            return (
                False,
                f"Expected reward {expected_reward_usd:.2f} too small vs risk {risk_usd:.2f}",
            )
        return True, "COST_EDGE_OK"

    # --- 6. Advanced Risk-of-Ruin Engine ---

    def run_risk_of_ruin(self, req: RiskOfRuinRequest) -> RiskOfRuinReport:
        rows, _, _, _ = _extract_closed_trades(self.services, req.account_mode)
        use_hist = len(rows) >= 20
        rng = np.random.default_rng(req.seed)

        hist_r = (
            np.array(
                [r["net_pnl"] / max(r["risk_amount"], 100.0) for r in rows],
                dtype=float,
            )
            if use_hist
            else None
        )

        dd5 = dd10 = dd20 = dd30 = s_dd20 = 0
        max_streaks: list[int] = []
        rec_trades: list[int] = []

        for _ in range(req.simulations):
            cap = req.initial_capital
            peak = cap
            max_dd = 0.0
            cur_streak = 0
            best_streak = 0
            underwater_bars = 0
            max_underwater = 0

            for _ in range(req.trades_horizon):
                risk_amt = cap * (req.risk_per_trade_pct / 100.0)
                r_mult = (
                    float(rng.choice(hist_r))
                    if hist_r is not None
                    else (1.5 if rng.random() < 0.48 else -1.0)
                )
                cap = max(0.0, cap + risk_amt * r_mult)
                if r_mult < 0:
                    cur_streak += 1
                    best_streak = max(best_streak, cur_streak)
                else:
                    cur_streak = 0
                if cap >= peak:
                    peak = cap
                    max_underwater = max(max_underwater, underwater_bars)
                    underwater_bars = 0
                else:
                    underwater_bars += 1
                    dd = ((peak - cap) / peak) * 100.0 if peak > 0 else 0.0
                    max_dd = max(max_dd, dd)

            max_streaks.append(best_streak)
            rec_trades.append(max_underwater)
            if max_dd >= 5.0:
                dd5 += 1
            if max_dd >= 10.0:
                dd10 += 1
            if max_dd >= 20.0:
                dd20 += 1
            if max_dd >= 30.0:
                dd30 += 1
            if max_dd * req.correlation_shock_mult >= 20.0:
                s_dd20 += 1

        n = float(req.simulations)
        return RiskOfRuinReport(
            seed=req.seed,
            simulations=req.simulations,
            trades_horizon=req.trades_horizon,
            data_basis=f"HISTORICAL_{len(rows)}_TRADES"
            if use_hist
            else "HYPOTHETICAL_R_DISTRIBUTION",
            prob_dd_5pct=round((dd5 / n) * 100.0, 2),
            prob_dd_10pct=round((dd10 / n) * 100.0, 2),
            prob_dd_20pct=round((dd20 / n) * 100.0, 2),
            prob_ruin_30pct=round((dd30 / n) * 100.0, 2),
            expected_max_losing_streak=round(float(np.mean(max_streaks)), 1),
            median_recovery_trades=round(float(np.median(rec_trades)), 1),
            shocked_prob_dd_20pct=round((s_dd20 / n) * 100.0, 2),
            limitations=[
                "Reproducible seeded Monte Carlo simulation; assumes i.i.d. trade R-multiples.",
                "Correlation shock scales drawdown linearly as a conservative stress test.",
            ],
        )

    # --- 7. Model & Strategy Drift Detection ---

    def evaluate_drift(self, account_mode: str = "MT5_DEMO") -> DriftMonitoringReport:
        rows, _, _, _ = _extract_closed_trades(self.services, account_mode)
        by_s: dict[str, list[float]] = {}
        for r in rows:
            by_s.setdefault(r["strategy_id"], []).append(r["net_pnl"])

        items: list[StrategyDriftItem] = []
        for sid, pnls in by_s.items():
            base_exp = float(np.mean(pnls)) if pnls else 0.0
            rec_slice = pnls[-10:]
            rec_exp = float(np.mean(rec_slice)) if rec_slice else 0.0
            streak = 0
            for p in reversed(pnls):
                if p < 0:
                    streak += 1
                else:
                    break
            susp = sid in self.suspended_strategies
            status = "SUSPENDED" if susp else "HEALTHY"
            reason = self.suspended_strategies.get(sid, "")
            if not susp and len(pnls) >= 12 and (rec_exp < -25.0 or streak >= 6):
                status = "SUSPENDED"
                reason = f"Auto-suspended: recent_exp={rec_exp:.2f}, losing_streak={streak}"
                self.suspend_strategy(sid, reason)
                susp = True
            elif not susp and len(pnls) >= 6 and rec_exp < 0 and streak >= 3:
                status = "WARNING"
                reason = f"Expectancy deteriorating (streak={streak})"

            items.append(
                StrategyDriftItem(
                    strategy_id=sid,
                    sample_size=len(pnls),
                    recent_expectancy=round(rec_exp, 2),
                    baseline_expectancy=round(base_exp, 2),
                    recent_losing_streak=streak,
                    drift_status=status,
                    suspended=susp,
                    reason=reason,
                )
            )
        return DriftMonitoringReport(
            monitored_count=len(items),
            suspended_strategies=list(self.suspended_strategies.keys()),
            items=items,
        )

    def suspend_strategy(self, strategy_id: str, reason: str) -> None:
        self.suspended_strategies[strategy_id] = reason
        sqlite = getattr(self.services, "sqlite", None)
        if sqlite is not None:
            try:
                with sqlite.transaction() as conn:
                    conn.execute(
                        "INSERT OR REPLACE INTO quant_suspended_strategies "
                        "(strategy_id, reason, suspended_at_utc) VALUES (?, ?, ?);",
                        (strategy_id, reason, datetime.now(UTC).isoformat()),
                    )
            except Exception:
                pass

    def revalidate_strategy(self, strategy_id: str) -> bool:
        if strategy_id in self.suspended_strategies:
            del self.suspended_strategies[strategy_id]
            sqlite = getattr(self.services, "sqlite", None)
            if sqlite is not None:
                try:
                    with sqlite.transaction() as conn:
                        conn.execute(
                            "DELETE FROM quant_suspended_strategies WHERE strategy_id = ?;",
                            (strategy_id,),
                        )
                except Exception:
                    pass
            return True
        return False

    def is_strategy_suspended(self, strategy_id: str) -> tuple[bool, str]:
        if strategy_id in self.suspended_strategies:
            return True, self.suspended_strategies[strategy_id]
        return False, ""

    # --- 8. Shadow Trading & Strategy Tournament ---

    def run_shadow_tournament(
        self, symbol: str = "EURUSD", timeframe: str = "M15", strategy_ids: list[str] | None = None
    ) -> ShadowTournamentReport:
        sids = strategy_ids or ["TF_01", "TF_02", "MR_01", "BR_01", "RV_01", "HY_01"]
        bars = self._get_historical_bars(symbol, timeframe, 300)
        cfg_cost = TransactionCostConfig(spread_points=12.0, slippage_points=2.0)
        entries: list[ShadowTournamentEntry] = []

        for sid in sids[:15]:
            strat = self.services.strategies.registry.get(sid)
            if strat is None or len(bars) < 120:
                continue
            cfg = BacktestConfig(
                strategy_id=sid, symbol=symbol, timeframe=timeframe, initial_capital=10000.0
            )
            try:
                res_tr = self.runner.run_slice(strat, bars, cfg, cfg_cost)
                m = res_tr.get("metrics") or self.perf_calc.compute(
                    res_tr["trades"], res_tr["equity_curve"], cfg.initial_capital
                )
                eligible = m.total_trades >= 10 and m.profit_factor >= 1.15 and m.expectancy > 0
                reason = (
                    "ELIGIBLE_FOR_DEMO"
                    if eligible
                    else f"T={m.total_trades}, PF={m.profit_factor:.2f}, Exp={m.expectancy:.2f}"
                )
                entries.append(
                    ShadowTournamentEntry(
                        rank=0,
                        strategy_id=sid,
                        symbol=symbol,
                        timeframe=timeframe,
                        trades=int(m.total_trades),
                        win_rate_pct=round(m.win_rate, 2),
                        net_expectancy=round(m.expectancy, 2),
                        profit_factor=round(m.profit_factor, 2),
                        max_drawdown_pct=round(m.max_drawdown_pct, 2),
                        cost_sensitivity_pct=0.0,
                        eligible_for_demo_promotion=eligible,
                        reason=reason,
                    )
                )
            except Exception as exc:
                entries.append(
                    ShadowTournamentEntry(
                        rank=0,
                        strategy_id=sid,
                        symbol=symbol,
                        timeframe=timeframe,
                        trades=0,
                        win_rate_pct=0.0,
                        net_expectancy=0.0,
                        profit_factor=0.0,
                        max_drawdown_pct=0.0,
                        cost_sensitivity_pct=100.0,
                        eligible_for_demo_promotion=False,
                        reason=str(exc)[:80],
                    )
                )

        entries.sort(key=lambda e: (e.eligible_for_demo_promotion, e.net_expectancy), reverse=True)
        for idx, e in enumerate(entries, start=1):
            e.rank = idx

        rep = ShadowTournamentReport(
            tournament_id=f"trn_{uuid.uuid4().hex[:10]}",
            symbol=symbol,
            timeframe=timeframe,
            bars_used=len(bars),
            cost_model="Spread=12pts, Slippage=2pts",
            entries=entries,
        )
        self.tournaments.insert(0, rep)
        self.tournaments = self.tournaments[:10]
        return rep

    # --- 9. Event & Session Intelligence ---

    def build_session_intelligence(self, account_mode: str = "MT5_DEMO") -> dict[str, Any]:
        rows, _, _, _ = _extract_closed_trades(self.services, account_mode)
        by_sess: dict[str, list[float]] = {}
        by_dow: dict[str, list[float]] = {}
        for r in rows:
            dt = r["closed_at"]
            sess = _session_from_dt(dt)
            dow = dt.strftime("%A") if dt else "UNKNOWN"
            by_sess.setdefault(sess, []).append(r["net_pnl"])
            by_dow.setdefault(dow, []).append(r["net_pnl"])

        return {
            "account_mode": account_mode,
            "sessions": [
                {
                    "session": k,
                    "trades": len(v),
                    "net_pnl": round(sum(v), 2),
                    "win_rate_pct": round((sum(1 for x in v if x > 0) / len(v)) * 100, 1),
                }
                for k, v in by_sess.items()
            ],
            "day_of_week": [
                {"day": k, "trades": len(v), "net_pnl": round(sum(v), 2)} for k, v in by_dow.items()
            ],
        }

    # --- 10. Adaptive Position Sizing (Bounded Fractional Kelly <= 0.25x) ---

    def compute_adaptive_size(self, req: AdaptiveSizingRequest) -> AdaptiveSizingResult:
        sl_dist = abs(req.entry_price - req.stop_loss)
        if sl_dist <= 0:
            return AdaptiveSizingResult(
                approved=False, symbol=req.symbol, reason="SL distance is zero"
            )
        mt5_svc = getattr(self.services, "mt5", None) or getattr(
            getattr(self.services, "execution", None), "mt5", None
        )
        acct = (mt5_svc.get_account_info() if mt5_svc else None) or {}
        equity = float(acct.get("equity", 0.0) or 0.0)
        if equity <= 0:
            return AdaptiveSizingResult(
                approved=False, symbol=req.symbol, reason="Account equity unavailable"
            )

        sym_info = mt5_svc.symbol_info(req.symbol) if mt5_svc else None
        if not sym_info:
            return AdaptiveSizingResult(
                approved=False, symbol=req.symbol, reason="Broker symbol specs unavailable"
            )

        def _sget(key: str, default: float) -> float:
            val = sym_info.get(key) if isinstance(sym_info, dict) else getattr(sym_info, key, None)
            return float(val if val is not None else default)

        tick_size = _sget("trade_tick_size", _sget("point", 0.00001)) or 0.00001
        tick_val = _sget("trade_tick_value", 1.0) or 1.0
        vol_min = _sget("volume_min", 0.01) or 0.01
        vol_max = _sget("volume_max", 100.0) or 100.0
        vol_step = _sget("volume_step", 0.01) or 0.01

        # Conservative 0.25x Fractional Kelly, capped at req.max_risk_pct
        p = req.win_rate_estimate
        b = req.reward_risk_ratio
        full_kelly = max(0.0, (p * b - (1.0 - p)) / b)
        frac_kelly_pct = min(req.max_risk_pct, full_kelly * 0.25 * 100.0)
        uncertainty_scalar = max(0.35, 1.0 - req.model_uncertainty * 0.65)
        eff_risk_pct = max(0.1, min(req.max_risk_pct, frac_kelly_pct * uncertainty_scalar))

        risk_budget = equity * (eff_risk_pct / 100.0)
        loss_per_lot = (sl_dist / max(tick_size, 1e-9)) * max(tick_val, 1e-9)
        if loss_per_lot <= 0:
            return AdaptiveSizingResult(
                approved=False, symbol=req.symbol, reason="Cannot compute loss per lot"
            )

        raw_lots = risk_budget / loss_per_lot
        steps = max(1, int(raw_lots / max(vol_step, 0.001)))
        lots = round(min(vol_max, max(vol_min, steps * vol_step)), 2)
        actual_risk = round(lots * loss_per_lot, 2)

        return AdaptiveSizingResult(
            approved=True,
            symbol=req.symbol,
            recommended_lots=lots,
            monetary_risk_usd=actual_risk,
            effective_risk_pct=round((actual_risk / equity) * 100.0, 3),
            fractional_kelly_pct=round(frac_kelly_pct, 3),
            uncertainty_scalar=round(uncertainty_scalar, 3),
            reason="BOUNDED_FRACTIONAL_KELLY_OK",
        )

    # --- 11. Trade Attribution Engine ---

    def build_trade_attribution(self, account_mode: str = "MT5_DEMO") -> list[TradeAttributionItem]:
        rows, _, _, _ = _extract_closed_trades(self.services, account_mode)
        out: list[TradeAttributionItem] = []
        for r in rows[-30:][::-1]:
            cost = round(r["commission"] + r["swap"] + r["spread_cost"] + r["slippage_cost"], 2)
            sess = _session_from_dt(r["closed_at"])
            out.append(
                TradeAttributionItem(
                    trade_id=str(r["trade_id"]),
                    symbol=r["symbol"],
                    strategy_id=r["strategy_id"],
                    direction="UNKNOWN",
                    regime=r["regime"],
                    session=sess,
                    net_pnl=round(r["net_pnl"], 2),
                    execution_cost_total=cost,
                    timing_efficiency_pct=100.0 if r["net_pnl"] > 0 else 0.0,
                    attribution_summary=(
                        f"Strat={r['strategy_id']}, Regime={r['regime']}, "
                        f"Session={sess}, Cost=${cost}"
                    ),
                )
            )
        return out

    # --- 12. Unified Profitability Research Dashboard (Strict Separation) ---

    def build_dashboard_summary(self) -> dict[str, Any]:
        demo_rows, _, _, _ = _extract_closed_trades(self.services, "MT5_DEMO")
        paper_rows, _, _, _ = _extract_closed_trades(self.services, "PAPER")
        bt_runs = getattr(getattr(self.services, "backtest_lab", None), "cached_runs", [])
        return {
            "strict_separation": {
                "BACKTEST": {"runs_count": len(bt_runs)},
                "SHADOW": {"tournaments_count": len(self.tournaments)},
                "PAPER": {
                    "closed_trades": len(paper_rows),
                    "net_pnl": round(sum(r["net_pnl"] for r in paper_rows), 2),
                },
                "MT5_DEMO": {
                    "closed_trades": len(demo_rows),
                    "net_pnl": round(sum(r["net_pnl"] for r in demo_rows), 2),
                },
            },
            "edge_discoveries": [e.model_dump(mode="json") for e in self.edge_records[:25]],
            "cv_validations": [c.model_dump(mode="json") for c in self.cv_records[:15]],
            "portfolio_optimization": self.optimize_portfolio().model_dump(mode="json"),
            "execution_intelligence": self.build_execution_intelligence().model_dump(mode="json"),
            "drift_monitoring": self.evaluate_drift().model_dump(mode="json"),
            "shadow_tournaments": [t.model_dump(mode="json") for t in self.tournaments[:5]],
            "session_intelligence": self.build_session_intelligence(),
            "trade_attribution": [
                a.model_dump(mode="json") for a in self.build_trade_attribution()
            ],
        }

    # --- 13. Master Quant Pipeline: Data Quality, Regime, Meta-Labeling, Calibration & Ablation ---

    def _fetch_ohlc_df(self, symbol: str, timeframe: str = "M15", count: int = 300):
        import pandas as pd

        md = getattr(self.services, "market_data", None)
        if md is None:
            return pd.DataFrame()
        res = md.fetch_candles(broker_symbol=symbol, timeframe=timeframe, count=count)
        bars = (res.get("valid_candles") or res.get("candles") or []) if isinstance(res, dict) else res
        if not bars:
            return pd.DataFrame()
        return pd.DataFrame([b.model_dump() if hasattr(b, "model_dump") else dict(b) for b in bars])

    def audit_market_data(self, symbol: str = "EURUSD", timeframe: str = "M15", count: int = 300) -> dict[str, Any]:
        from app.quant_research.data_foundation import PointInTimeFeatureEngine, QuantDataFoundation

        df = self._fetch_ohlc_df(symbol, timeframe, count)
        dq = QuantDataFoundation().validate_bars(df, symbol=symbol, timeframe=timeframe)
        leak_safe = PointInTimeFeatureEngine().verify_no_feature_leakage(df) if dq.is_valid else False
        res = dq.to_dict()
        res["feature_leakage_test_passed"] = leak_safe
        return res

    def classify_market_regime(self, symbol: str = "EURUSD", timeframe: str = "M15", count: int = 300) -> dict[str, Any]:
        from app.quant_research.data_foundation import PointInTimeFeatureEngine, QuantDataFoundation
        from app.quant_research.regime_classifier import MarketRegimeEngine

        df = self._fetch_ohlc_df(symbol, timeframe, count)
        dq = QuantDataFoundation().validate_bars(df, symbol=symbol, timeframe=timeframe)
        if not dq.is_valid:
            return {
                "symbol": symbol,
                "timeframe": timeframe,
                "regime": "UNCERTAIN",
                "confidence": 0.0,
                "data_valid": False,
                "issues": dq.issues,
            }
        feats = PointInTimeFeatureEngine().build_features(df)
        rep = MarketRegimeEngine().evaluate_with_challenger(symbol, timeframe, feats).to_dict()
        rep["data_valid"] = True
        return rep

    def evaluate_meta_label_and_calibration(
        self, symbol: str = "EURUSD", timeframe: str = "M15", strategy_id: str = "TF_01", count: int = 400
    ) -> dict[str, Any]:
        import pandas as pd
        from app.quant_research.data_foundation import PointInTimeFeatureEngine, QuantDataFoundation
        from app.quant_research.meta_labeling import MetaLabelingEngine, build_triple_barrier_labels

        df = self._fetch_ohlc_df(symbol, timeframe, count)
        dq = QuantDataFoundation().validate_bars(df, symbol=symbol, timeframe=timeframe, min_bars=120)
        if not dq.is_valid:
            return {"status": "INSUFFICIENT DATA", "data_quality": dq.to_dict(), "prediction": None, "calibration": {}}

        feats = PointInTimeFeatureEngine().build_features(df)
        # Generate causal primary strategy signals from EMA + RSI baseline when strategy signals unavailable
        c = pd.to_numeric(df["close"], errors="coerce")
        ema9 = c.ewm(span=9, adjust=False).mean()
        ema21 = c.ewm(span=21, adjust=False).mean()
        signals = pd.Series("WAIT", index=df.index)
        signals[(ema9 > ema21) & (feats["rsi_14"] < 70)] = "BUY"
        signals[(ema9 < ema21) & (feats["rsi_14"] > 30)] = "SELL"

        labeled = build_triple_barrier_labels(df, signals)
        if len(labeled) < 35:
            return {
                "status": "INSUFFICIENT DATA",
                "data_quality": dq.to_dict(),
                "labeled_count": len(labeled),
                "prediction": None,
                "calibration": {},
            }

        engine = MetaLabelingEngine(model_family="logistic")
        try:
            engine.select_best_model_family(feats, labeled)
            cal_reports = engine.fit_and_calibrate(feats, labeled)
        except Exception as exc:
            return {"status": "INSUFFICIENT DATA", "reason": str(exc), "data_quality": dq.to_dict()}

        pred = engine.predict_signal(strategy_id, str(signals.iloc[-1]), feats.iloc[-1])
        return {
            "status": "READY",
            "symbol": symbol,
            "timeframe": timeframe,
            "strategy_id": strategy_id,
            "labeled_count": len(labeled),
            "training_audit": engine.training_audit,
            "model_comparison": engine.model_comparison,
            "prediction": pred.to_dict(),
            "calibration": {k: v.to_dict() for k, v in cal_reports.items()},
        }

    def run_ablation_study(self, symbol: str = "EURUSD", timeframe: str = "M15", count: int = 350) -> dict[str, Any]:
        import pandas as pd
        from app.quant_research.ablation_tournament import run_entry_filter_ablation
        from app.quant_research.data_foundation import PointInTimeFeatureEngine, QuantDataFoundation

        df = self._fetch_ohlc_df(symbol, timeframe, count)
        dq = QuantDataFoundation().validate_bars(df, symbol=symbol, timeframe=timeframe, min_bars=100)
        if not dq.is_valid:
            return {"symbol": symbol, "timeframe": timeframe, "status": "INSUFFICIENT DATA", "results": []}

        feats = PointInTimeFeatureEngine().build_features(df)
        c = pd.to_numeric(df["close"], errors="coerce")
        ema9 = c.ewm(span=9, adjust=False).mean()
        ema21 = c.ewm(span=21, adjust=False).mean()
        signals = pd.Series("WAIT", index=df.index)
        signals[ema9 > ema21] = "BUY"
        signals[ema9 < ema21] = "SELL"
        results = run_entry_filter_ablation(df, feats, signals)
        return {
            "symbol": symbol,
            "timeframe": timeframe,
            "status": "COMPLETED",
            "results": [r.to_dict() for r in results],
        }

    def get_library_manifest(self) -> dict[str, Any]:
        from app.quant_research.library_adapters import LibraryHealthRegistry

        return LibraryHealthRegistry().build_manifest()

    def run_indicator_parity(self, symbol: str = "EURUSD", timeframe: str = "M15", count: int = 300) -> dict[str, Any]:
        from app.quant_research.library_adapters import IndicatorParityAdapter

        df = self._fetch_ohlc_df(symbol, timeframe, count)
        res = IndicatorParityAdapter().evaluate_parity(df)
        res["symbol"] = symbol
        res["timeframe"] = timeframe
        return res

    def run_quantstats_analytics(self, account_mode: str = "MT5_DEMO") -> dict[str, Any]:
        import pandas as pd
        from app.quant_research.library_adapters import QuantStatsAnalyticsAdapter

        rows, _, _, _ = _extract_closed_trades(self.services, account_mode)
        if not rows:
            return {"account_mode": account_mode, "status": "INSUFFICIENT DATA", "periods": 0}
        # Build per-trade return series on $100k notional baseline (or actual equity when available)
        eq = 100000.0
        ra = getattr(self.services, "risk_authority", None)
        if ra is not None and ra.ledger is not None and ra.ledger.current_equity > 0:
            eq = float(ra.ledger.current_equity)
        rets = pd.Series([float(r["net_pnl"]) / max(1.0, eq) for r in rows])
        return QuantStatsAnalyticsAdapter().analyze_returns(rets, account_mode=account_mode)

    def run_vectorbt_research(self, symbol: str = "EURUSD", timeframe: str = "M15", count: int = 300) -> dict[str, Any]:
        from app.quant_research.library_adapters import VectorBTResearchAdapter

        df = self._fetch_ohlc_df(symbol, timeframe, count)
        res = VectorBTResearchAdapter().run_ema_crossover_research(df)
        res["symbol"] = symbol
        res["timeframe"] = timeframe
        return res

    def evaluate_candidate_quant(
        self,
        symbol: str,
        timeframe: str,
        strategy_id: str,
        primary_direction: str,
        count: int = 300,
    ) -> dict[str, Any]:
        """Unified Quant Intelligence evaluation for GlobalOpportunityEngine & FundManager."""
        import time as _t
        import pandas as pd
        from app.quant_research.data_foundation import PointInTimeFeatureEngine, QuantDataFoundation
        from app.quant_research.library_adapters import IndicatorParityAdapter
        from app.quant_research.meta_labeling import MetaLabelingEngine, build_triple_barrier_labels
        from app.quant_research.regime_classifier import MarketRegimeEngine

        t0 = _t.perf_counter()
        df = self._fetch_ohlc_df(symbol, timeframe, count)
        last_bar_ts = str(df["timestamp_utc"].iloc[-1]) if (df is not None and not df.empty and "timestamp_utc" in df.columns) else "none"
        eval_id = f"qeval_{uuid.uuid4().hex[:12]}"
        dq = QuantDataFoundation().validate_bars(df, symbol=symbol, timeframe=timeframe, min_bars=80)
        if not dq.is_valid:
            return {
                "evaluation_id": eval_id,
                "data_window_end_utc": last_bar_ts,
                "availability_status": "DATA_UNAVAILABLE",
                "data_valid": False,
                "issues": dq.issues,
                "regime": "UNCERTAIN",
                "regime_compatible": False,
                "meta_decision": "ABSTAIN",
                "calibrated_probability": None,
                "expected_net_value": None,
                "talib_parity_status": "DATA_UNAVAILABLE",
                "processing_ms": round((_t.perf_counter() - t0) * 1000, 1),
            }

        fe = PointInTimeFeatureEngine()
        feats = fe.build_features(df)
        parity = IndicatorParityAdapter().evaluate_parity(df)
        reg_rep = MarketRegimeEngine().evaluate_with_challenger(symbol, timeframe, feats)
        regime_val = reg_rep.regime.value

        # Strategy-regime suitability check
        sid = strategy_id.upper()
        regime_compatible = True
        regime_note = "Regime compatible"
        if regime_val == "UNCERTAIN":
            regime_compatible = False
            regime_note = "Market regime is UNCERTAIN; WAIT/ABSTAIN preferred"
        elif sid.startswith("TF_") and regime_val == "SIDEWAYS":
            regime_compatible = False
            regime_note = "Trend-following strategy unsuitable in SIDEWAYS regime"
        elif sid.startswith("MR_") and regime_val in ("STRONG_UPTREND", "STRONG_DOWNTREND", "BREAKOUT"):
            regime_compatible = False
            regime_note = f"Mean-reversion strategy unsuitable in {regime_val} regime"

        # Stage B Meta-Labeling (Scikit-learn + Calibration)
        c = pd.to_numeric(df["close"], errors="coerce")
        ema9 = c.ewm(span=9, adjust=False).mean()
        ema21 = c.ewm(span=21, adjust=False).mean()
        signals = pd.Series("WAIT", index=df.index)
        signals[(ema9 > ema21) & (feats["rsi_14"] < 70)] = "BUY"
        signals[(ema9 < ema21) & (feats["rsi_14"] > 30)] = "SELL"
        labeled = build_triple_barrier_labels(df, signals)

        meta_decision = "ABSTAIN"
        raw_prob = None
        cal_prob = None
        cal_status = "INSUFFICIENT_DATA"
        cal_version = "none"
        env_r = None
        cal_ece = None
        model_ver = "untrained"
        meta_reason = "INSUFFICIENT DATA"
        training_audit: dict[str, Any] = {}
        model_comparison: list[dict[str, Any]] = []

        if len(labeled) >= 35:
            eng = MetaLabelingEngine(model_family="logistic")
            try:
                eng.select_best_model_family(feats, labeled)
                eng.fit_and_calibrate(feats, labeled)
                pred = eng.predict_signal(strategy_id, primary_direction, feats.iloc[-1])
                raw_prob = round(pred.raw_probability, 4)
                cal_status = pred.calibration_status
                cal_version = pred.calibration_version
                cal_prob = (
                    round(pred.calibrated_probability, 4)
                    if pred.calibrated_probability is not None and cal_status == "CALIBRATED"
                    else None
                )
                env_r = round(pred.expected_net_value, 4)
                cal_ece = round(pred.calibration_ece, 4)
                model_ver = pred.model_version
                meta_reason = pred.reason
                training_audit = eng.training_audit
                model_comparison = eng.model_comparison
                if pred.decision == "TAKE":
                    meta_decision = "APPROVE_CANDIDATE"
                elif env_r is not None and env_r < -0.15:
                    meta_decision = "REJECT"
                else:
                    meta_decision = "ABSTAIN"
            except Exception as exc:
                meta_reason = f"Meta-label skipped: {exc}"

        return {
            "evaluation_id": eval_id,
            "data_window_end_utc": last_bar_ts,
            "availability_status": "SUCCESS",
            "data_valid": True,
            "bars": len(df),
            "regime": regime_val,
            "regime_confidence": round(reg_rep.confidence, 4),
            "regime_challenger": reg_rep.challenger_model,
            "regime_challenger_promoted": reg_rep.challenger_promoted,
            "regime_compatible": regime_compatible,
            "regime_note": regime_note,
            "talib_parity_status": parity.get("status", "UNKNOWN"),
            "talib_snapshot": parity.get("talib_snapshot", {}),
            "meta_decision": meta_decision,
            "raw_probability": raw_prob,
            "calibrated_probability": cal_prob,
            "calibration_status": cal_status,
            "calibration_version": cal_version,
            "calibration_ece": cal_ece,
            "expected_net_value_r": env_r,
            "model_version": model_ver,
            "meta_reason": meta_reason,
            "training_audit": training_audit,
            "model_comparison": model_comparison,
            "processing_ms": round((_t.perf_counter() - t0) * 1000, 1),
        }

    def run_strategy_discovery_matrix(
        self,
        symbols: list[str] | None = None,
        timeframes: list[str] | None = None,
        count: int = 600,
    ) -> dict[str, Any]:
        from app.quant_research.discovery_engine import StrategyDiscoveryEngine

        syms = symbols or ["EURUSD", "GBPUSD", "USDJPY", "AUDJPY", "NZDJPY"]
        tfs = timeframes or ["M15", "H1"]
        datasets: dict[tuple[str, str], Any] = {}
        for s in syms:
            for tf in tfs:
                df = self._fetch_ohlc_df(s, tf, count)
                if df is not None and not df.empty:
                    datasets[(s, tf)] = df
        return StrategyDiscoveryEngine().run_research_matrix(datasets)

    def audit_tf01_loss_causes(self, symbol: str = "EURUSD", timeframe: str = "M15", count: int = 600) -> dict[str, Any]:
        from app.quant_research.discovery_engine import StrategyDiscoveryEngine

        df = self._fetch_ohlc_df(symbol, timeframe, count)
        return StrategyDiscoveryEngine().audit_tf01_losses(symbol, timeframe, df)

    def run_exit_policy_research(
        self, symbol: str = "EURUSD", timeframe: str = "M15", strategy_id: str = "TF_01", count: int = 600
    ) -> dict[str, Any]:
        from app.quant_research.data_foundation import PointInTimeFeatureEngine
        from app.quant_research.discovery_engine import StrategyDiscoveryEngine, generate_strategy_signals

        df = self._fetch_ohlc_df(symbol, timeframe, count)
        if df is None or len(df) < 100:
            return {"symbol": symbol, "timeframe": timeframe, "strategy_id": strategy_id, "policies": []}
        feats = PointInTimeFeatureEngine().build_features(df)
        sigs = generate_strategy_signals(strategy_id, df, feats, min_spacing=10)
        return {
            "symbol": symbol,
            "timeframe": timeframe,
            "strategy_id": strategy_id,
            "policies": StrategyDiscoveryEngine().evaluate_exit_policies(strategy_id, df, feats, sigs),
        }
