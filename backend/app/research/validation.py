"""M15 Walk-Forward Validator, Monte Carlo Engine, MT5 Tester Bridge & Validation Manager."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from app.config import get_settings
from app.research.backtester import PerformanceCalculator, VectorizedBacktestRunner
from app.research.models import (
    BacktestConfig,
    MonteCarloResult,
    MT5TesterStatus,
    PerformanceMetrics,
    StrategyValidationSummary,
    TradeRecord,
    TransactionCostConfig,
    ValidationVerdict,
    WalkForwardFold,
    WalkForwardResult,
)
from app.strategies.base import BaseStrategy
from app.strategies.models import StrategyValidationStatus
from app.strategies.registry import StrategyRegistry


class WalkForwardValidator:
    """Strict chronological Walk-Forward Validator (rolling or anchored) with zero lookahead."""

    def __init__(self, runner: VectorizedBacktestRunner) -> None:
        self.runner = runner
        self.perf_calc = PerformanceCalculator()

    def validate(
        self,
        strategy: BaseStrategy,
        candles: list[dict[str, Any]],
        config: BacktestConfig,
        cost_cfg: TransactionCostConfig,
    ) -> WalkForwardResult:
        n = len(candles)
        folds_count = max(2, config.wf_folds)
        method = "ANCHORED" if config.wf_anchored else "ROLLING"

        # Minimum bars needed per fold
        if n < 120:
            return WalkForwardResult(
                method=method,
                overfitting_detected=True,
                overfitting_reasons=[
                    "Insufficient bars (<120) for chronological walk-forward splits."
                ],
            )

        step = max(25, n // (folds_count + 1))
        folds: list[WalkForwardFold] = []
        is_trades_all: list[TradeRecord] = []
        oos_trades_all: list[TradeRecord] = []
        is_eq_all = []
        oos_eq_all = []

        for k in range(folds_count):
            test_end_idx = min(n, (k + 2) * step) if k < folds_count - 1 else n
            test_start_idx = max(60, test_end_idx - step)
            train_end_idx = test_start_idx
            train_start_idx = 0 if config.wf_anchored else max(0, train_end_idx - int(step * 2.5))

            if train_end_idx - train_start_idx < 50 or test_end_idx - test_start_idx < 15:
                continue

            # Strict chronological boundary check: train strictly precedes test
            assert train_end_idx <= test_start_idx

            train_slice = candles[train_start_idx:train_end_idx]
            # Include only causal warmup from end of train_slice for indicator continuity,
            # but warmup_bars = 30 means only test_slice bars are traded!
            warmup = min(30, len(train_slice))
            test_with_warmup = train_slice[-warmup:] + candles[test_start_idx:test_end_idx]

            is_res = self.runner.run_slice(
                strategy=strategy,
                candles=train_slice,
                config=config,
                cost_cfg=cost_cfg,
                warmup_bars=min(25, max(5, len(train_slice) // 4)),
            )
            oos_res = self.runner.run_slice(
                strategy=strategy,
                candles=test_with_warmup,
                config=config,
                cost_cfg=cost_cfg,
                warmup_bars=warmup,
            )

            is_m: PerformanceMetrics = is_res["metrics"]
            oos_m: PerformanceMetrics = oos_res["metrics"]
            is_trades_all.extend(is_res["trades"])
            oos_trades_all.extend(oos_res["trades"])
            is_eq_all.extend(is_res["equity_curve"])
            oos_eq_all.extend(oos_res["equity_curve"])

            deg = (
                (oos_m.expectancy / is_m.expectancy)
                if abs(is_m.expectancy) > 1e-6
                else (1.0 if oos_m.expectancy >= 0 else 0.0)
            )
            folds.append(
                WalkForwardFold(
                    fold_index=k + 1,
                    train_start_utc=str(train_slice[0]["timestamp_utc"]),
                    train_end_utc=str(train_slice[-1]["timestamp_utc"]),
                    test_start_utc=str(candles[test_start_idx]["timestamp_utc"]),
                    test_end_utc=str(candles[test_end_idx - 1]["timestamp_utc"]),
                    train_bars=len(train_slice),
                    test_bars=test_end_idx - test_start_idx,
                    in_sample_metrics=is_m,
                    out_of_sample_metrics=oos_m,
                    degradation_ratio=round(max(-5.0, min(deg, 5.0)), 4),
                )
            )

        agg_is = self.perf_calc.compute(is_trades_all, is_eq_all, config.initial_balance)
        agg_oos = self.perf_calc.compute(oos_trades_all, oos_eq_all, config.initial_balance)

        profitable_folds = sum(1 for f in folds if f.out_of_sample_metrics.net_profit > 0)
        consistency = (profitable_folds / len(folds)) * 100.0 if folds else 0.0

        # Composite OOS robustness score [0..100]
        pf_score = min(35.0, max(0.0, (agg_oos.profit_factor - 0.8) * 25.0))
        sharpe_score = min(25.0, max(0.0, agg_oos.sharpe_ratio * 10.0))
        dd_penalty = min(25.0, agg_oos.max_drawdown_pct * 0.8)
        cons_score = consistency * 0.40
        oos_score = round(
            max(0.0, min(100.0, pf_score + sharpe_score + cons_score - dd_penalty)), 2
        )

        overfit_reasons: list[str] = []
        if agg_is.net_profit > 0 and agg_oos.net_profit < 0:
            overfit_reasons.append("In-sample profitable but out-of-sample net profit is negative.")
        if agg_is.profit_factor > 1.5 and agg_oos.profit_factor < 1.0:
            overfit_reasons.append("Severe Profit Factor decay between IS and OOS.")
        if consistency < 40.0 and len(folds) >= 2:
            overfit_reasons.append(f"Low OOS fold consistency ({consistency:.1f}% < 40%).")

        return WalkForwardResult(
            method=method,
            folds=folds,
            aggregate_is_metrics=agg_is,
            aggregate_oos_metrics=agg_oos,
            oos_score=oos_score,
            oos_consistency_pct=round(consistency, 2),
            overfitting_detected=len(overfit_reasons) > 0,
            overfitting_reasons=overfit_reasons,
        )


class MonteCarloEngine:
    """Deterministic Monte Carlo robustness & drawdown simulator."""

    def simulate(
        self,
        trades: list[TradeRecord],
        initial_balance: float,
        simulations: int = 300,
        seed: int = 42,
    ) -> MonteCarloResult:
        if not trades:
            return MonteCarloResult(
                simulations=simulations,
                seed=seed,
                median_net_profit=0.0,
                p5_net_profit=0.0,
                p95_net_profit=0.0,
                median_max_dd_pct=0.0,
                p95_max_dd_pct=0.0,
                p99_max_dd_pct=0.0,
                probability_of_ruin_pct=0.0,
                probability_of_profit_pct=0.0,
                equity_percentile_bands={"p5": [], "p25": [], "p50": [], "p75": [], "p95": []},
                cost_stress_net_profit=0.0,
            )

        rng = np.random.default_rng(seed)
        pnls = np.array([t.net_pnl for t in trades], dtype=np.float64)
        costs = np.array(
            [t.spread_cost + t.commission_cost + t.slippage_cost + t.swap_cost for t in trades],
            dtype=np.float64,
        )
        n_trades = len(pnls)

        # Bootstrap + trade-order randomization matrix: (simulations, n_trades)
        idx = rng.integers(0, n_trades, size=(simulations, n_trades))
        sampled_pnls = pnls[idx]
        cum_equity = initial_balance + np.cumsum(sampled_pnls, axis=1)
        equity_paths = np.concatenate(
            [np.full((simulations, 1), initial_balance, dtype=np.float64), cum_equity],
            axis=1,
        )

        peaks = np.maximum.accumulate(equity_paths, axis=1)
        dd_pct = np.where(peaks > 0, ((peaks - equity_paths) / peaks) * 100.0, 100.0)
        max_dds = np.max(dd_pct, axis=1)
        final_profits = equity_paths[:, -1] - initial_balance
        ruin_count = np.sum(np.min(equity_paths, axis=1) <= initial_balance * 0.5)

        # Downsample percentile bands to at most 40 points for clean chart rendering
        steps = equity_paths.shape[1]
        sample_idx = np.linspace(0, steps - 1, min(steps, 40), dtype=int)
        sampled_paths = equity_paths[:, sample_idx]

        bands = {
            "p5": [round(float(x), 2) for x in np.percentile(sampled_paths, 5, axis=0)],
            "p25": [round(float(x), 2) for x in np.percentile(sampled_paths, 25, axis=0)],
            "p50": [round(float(x), 2) for x in np.percentile(sampled_paths, 50, axis=0)],
            "p75": [round(float(x), 2) for x in np.percentile(sampled_paths, 75, axis=0)],
            "p95": [round(float(x), 2) for x in np.percentile(sampled_paths, 95, axis=0)],
        }

        # Cost stress test: +50% extra transaction cost
        cost_stress_profit = float(np.sum(pnls - 0.5 * costs))

        return MonteCarloResult(
            simulations=simulations,
            seed=seed,
            median_net_profit=round(float(np.median(final_profits)), 2),
            p5_net_profit=round(float(np.percentile(final_profits, 5)), 2),
            p95_net_profit=round(float(np.percentile(final_profits, 95)), 2),
            median_max_dd_pct=round(float(np.median(max_dds)), 2),
            p95_max_dd_pct=round(float(np.percentile(max_dds, 95)), 2),
            p99_max_dd_pct=round(float(np.percentile(max_dds, 99)), 2),
            probability_of_ruin_pct=round(float((ruin_count / simulations) * 100.0), 2),
            probability_of_profit_pct=round(float(np.mean(final_profits > 0) * 100.0), 2),
            equity_percentile_bands=bands,
            cost_stress_net_profit=round(cost_stress_profit, 2),
        )


class MT5TesterBridge:
    """Inspects local MT5 terminal and prepares Strategy Tester configs honestly."""

    def get_status(
        self,
        symbol: str = "EURUSD",
        timeframe: str = "H1",
        deposit: float = 10_000.0,
    ) -> MT5TesterStatus:
        settings = get_settings()
        candidates = [
            Path(settings.MT5_TERMINAL_PATH) if settings.MT5_TERMINAL_PATH else None,
            Path(r"C:\Program Files\MetaTrader 5\terminal64.exe"),
            Path(r"C:\Program Files (x86)\MetaTrader 5\terminal64.exe"),
        ]
        found_path: str | None = None
        for p in candidates:
            if p and p.exists():
                found_path = str(p)
                break

        ini_preview = (
            "[Tester]\n"
            f"Symbol={symbol}\n"
            f"Period={timeframe}\n"
            f"Deposit={int(deposit)}\n"
            "Model=1 ; 1-minute OHLC / Every tick based on real ticks\n"
            "Optimization=0\n"
            "Visual=0\n"
            "ReplaceReport=1\n"
            "ShutdownTerminal=0\n"
        )

        notes = [
            "MetaTrader5 Python API does not expose direct headless Strategy Tester RPC execution.",
            "VectorBT + M15 Python engine is the primary automated research validator.",
            "MT5 Strategy Tester uses broker tick history inside terminal64.exe; "
            "use the generated .ini config when validating an MQL5 EA directly inside MT5.",
        ]
        manual_steps = [
            "Open MetaTrader 5 terminal -> View -> Strategy Tester (Ctrl+R).",
            f"Select Expert Advisor, Symbol={symbol}, Timeframe={timeframe}, "
            f"Deposit={int(deposit)}.",
            "Choose 'Every tick based on real ticks' for highest broker-accurate fidelity.",
        ]

        return MT5TesterStatus(
            terminal_installed=found_path is not None,
            terminal_path=found_path,
            bridge_mode="CONFIG_AND_STATUS_BRIDGE",
            automated_execution_supported=False,
            manual_steps=manual_steps,
            generated_ini_preview=ini_preview,
            notes=notes,
        )


class StrategyValidationManager:
    """Updates M12 StrategyRegistry validation status based on strict OOS criteria."""

    def __init__(self, registry: StrategyRegistry) -> None:
        self.registry = registry

    def evaluate_and_update(
        self,
        strategy_id: str,
        symbol: str,
        timeframe: str,
        wf: WalkForwardResult | None,
        mc: MonteCarloResult | None,
        overall_metrics: PerformanceMetrics,
    ) -> StrategyValidationSummary:
        reasons: list[str] = []
        if wf is None or not wf.folds:
            verdict = ValidationVerdict.INCOMPLETE
            reasons.append("Walk-forward validation did not produce valid OOS folds.")
            oos_m = overall_metrics
            oos_score = 0.0
        else:
            oos_m = wf.aggregate_oos_metrics
            oos_score = wf.oos_score
            passed = True
            if oos_m.total_trades < 5:
                passed = False
                reasons.append(f"OOS trade count too low ({oos_m.total_trades} < 5).")
            if oos_m.profit_factor < 1.05:
                passed = False
                reasons.append(f"OOS Profit Factor {oos_m.profit_factor:.2f} < 1.05 threshold.")
            if oos_m.expectancy <= 0:
                passed = False
                reasons.append(f"OOS Expectancy {oos_m.expectancy:.2f} <= 0.")
            if oos_m.max_drawdown_pct > 25.0:
                passed = False
                reasons.append(f"OOS Max Drawdown {oos_m.max_drawdown_pct:.2f}% > 25% limit.")
            if wf.overfitting_detected:
                passed = False
                reasons.extend(wf.overfitting_reasons)
            if mc and mc.p95_max_dd_pct > 30.0:
                passed = False
                reasons.append(f"Monte Carlo P95 Max DD {mc.p95_max_dd_pct:.2f}% > 30% limit.")

            verdict = ValidationVerdict.PASS if passed else ValidationVerdict.FAIL
            if passed:
                reasons.append("Passed strict chronological OOS & Monte Carlo thresholds.")

        # Update M12 registry without ever auto-promoting to LIVE_APPROVED
        strat = self.registry.get(strategy_id)
        if strat is not None:
            meta = strat.get_metadata()
            if verdict == ValidationVerdict.PASS:
                meta.validation_status = StrategyValidationStatus.OUT_OF_SAMPLE_VALIDATED
                meta.backtest_status = "PASSED"
            elif verdict == ValidationVerdict.FAIL:
                meta.validation_status = StrategyValidationStatus.BACKTESTED
                meta.backtest_status = "FAILED_OOS"
            else:
                meta.backtest_status = "INCOMPLETE"

            meta.live_eligible = False  # Never bypass M17 paper trading & M18 risk engine
            meta.metrics.update(
                {
                    "win_rate": oos_m.win_rate,
                    "profit_factor": oos_m.profit_factor,
                    "sharpe": oos_m.sharpe_ratio,
                    "expectancy": oos_m.expectancy,
                    "max_dd": oos_m.max_drawdown_pct,
                    "oos_score": oos_score,
                }
            )

        return StrategyValidationSummary(
            strategy_id=strategy_id,
            symbol=symbol,
            timeframe=timeframe,
            validation_status=verdict,
            oos_score=oos_score,
            oos_win_rate=oos_m.win_rate,
            oos_profit_factor=oos_m.profit_factor,
            oos_sharpe=oos_m.sharpe_ratio,
            oos_max_dd_pct=oos_m.max_drawdown_pct,
            oos_trades=oos_m.total_trades,
            monte_carlo_p95_dd_pct=mc.p95_max_dd_pct if mc else 0.0,
            eligibility_note="RESEARCH_VALIDATED_NOT_LIVE_APPROVED"
            if verdict == ValidationVerdict.PASS
            else "NOT_ELIGIBLE",
            reasons=reasons,
        )
