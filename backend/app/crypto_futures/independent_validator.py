"""Phase 17 Independent Backtesting & Advanced Stress Testing Engine.

Version: cf-independent-validator-v17.0.0

Provides an independent, reproducible, strictly causal quantitative validation
framework that does NOT reuse `fast_backtester.simulate_slice_fast` loop logic.

Safety invariants (locked):
- shadow_mode = True
- live_trading_enabled = False
- real_trading_authorized = False
- adapter_capability = "DATA_ONLY"
- min_reward_risk = 1.80
- real_account_verdict = "NOT_READY_FOR_LIVE"
- target_status = "TARGET_NOT_ACHIEVED"
"""

from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

from app.crypto_futures.models import FuturesCandle, TF_SECONDS_MAP
from app.crypto_futures.probability_engine import wilson_ci_95

VALIDATOR_VERSION = "cf-independent-validator-v17.0.0"

SAFETY_LOCK: dict[str, Any] = {
    "shadow_mode": True,
    "live_trading_enabled": False,
    "real_trading_authorized": False,
    "adapter_capability": "DATA_ONLY",
    "auto_promotion_applied": False,
    "execution_allowed": False,
    "min_reward_risk": 1.80,
    "real_account_verdict": "NOT_READY_FOR_LIVE",
    "target_status": "TARGET_NOT_ACHIEVED",
}

# Dataset inspection statuses
STATUS_PREVIOUSLY_INSPECTED = "PREVIOUSLY_INSPECTED"
STATUS_UNINSPECTED_PROSPECTIVE = "UNINSPECTED_PROSPECTIVE"
STATUS_CONTAMINATED = "CONTAMINATED"

# Challenger classifications (never LIVE_READY)
CLS_REJECTED_NEGATIVE_EXP = "REJECTED_NEGATIVE_EXPECTANCY"
CLS_REJECTED_COST_FRAGILITY = "REJECTED_COST_FRAGILITY"
CLS_REJECTED_DRAWDOWN_RISK = "REJECTED_DRAWDOWN_RISK"
CLS_INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
CLS_FROZEN_PROSPECTIVE_CHALLENGER = "FROZEN_PROSPECTIVE_CHALLENGER"


@dataclass(frozen=True)
class CostModel:
    """Explicit Binance USD-M VIP0-style transaction cost model."""

    name: str = "binance-usdm-vip0-base"
    fee_bps_rt: float = 10.0          # 5 bps taker entry + 5 bps taker exit
    slippage_bps_rt: float = 4.0      # 2 bps entry + 2 bps exit
    funding_bps_8h: float = 1.0       # 1 bp per 8h held
    spread_bps_extra: float = 0.0     # extra half-spread stress
    multiplier: float = 1.0

    def scaled(self, multiplier: float, *, name: str | None = None) -> "CostModel":
        m = float(multiplier)
        return CostModel(
            name=name or f"{self.name}_{m:.1f}x",
            fee_bps_rt=self.fee_bps_rt * m,
            slippage_bps_rt=self.slippage_bps_rt * m,
            funding_bps_8h=self.funding_bps_8h * m,
            spread_bps_extra=self.spread_bps_extra * m,
            multiplier=m,
        )

    @property
    def base_rt_bps(self) -> float:
        return self.fee_bps_rt + self.slippage_bps_rt + self.spread_bps_extra


@dataclass
class DatasetInspectionRecord:
    dataset_id: str
    symbol: str
    timeframe: str
    row_count: int
    first_ts_utc: str
    last_ts_utc: str
    sha256: str
    inspection_status: str = STATUS_PREVIOUSLY_INSPECTED
    prior_phases: list[str] = field(default_factory=list)


def hash_candles_sha256(candles: list[FuturesCandle]) -> str:
    """Deterministic SHA-256 fingerprint of candle OHLCV + timestamp sequence."""
    h = hashlib.sha256()
    for c in candles:
        h.update(
            f"{c.symbol}|{c.timeframe}|{c.timestamp_utc}|{c.open:.10g}|{c.high:.10g}|"
            f"{c.low:.10g}|{c.close:.10g}|{c.volume:.10g}\n".encode("utf-8")
        )
    return h.hexdigest()


def build_inspection_record(
    candles: list[FuturesCandle],
    *,
    inspection_status: str = STATUS_PREVIOUSLY_INSPECTED,
    prior_phases: list[str] | None = None,
) -> DatasetInspectionRecord:
    if not candles:
        return DatasetInspectionRecord(
            dataset_id="EMPTY",
            symbol="",
            timeframe="",
            row_count=0,
            first_ts_utc="",
            last_ts_utc="",
            sha256=hashlib.sha256(b"").hexdigest(),
            inspection_status=inspection_status,
            prior_phases=list(prior_phases or []),
        )
    sym = candles[0].symbol
    tf = candles[0].timeframe
    digest = hash_candles_sha256(candles)
    return DatasetInspectionRecord(
        dataset_id=f"{sym}_{tf}_{digest[:12]}",
        symbol=sym,
        timeframe=tf,
        row_count=len(candles),
        first_ts_utc=candles[0].timestamp_utc,
        last_ts_utc=candles[-1].timestamp_utc,
        sha256=digest,
        inspection_status=inspection_status,
        prior_phases=list(prior_phases or []),
    )


def purged_walk_forward_splits(
    n_bars: int,
    *,
    n_folds: int = 5,
    min_train_bars: int = 500,
    purge_bars: int = 48,
    embargo_bars: int = 24,
    expanding: bool = True,
) -> list[dict[str, int]]:
    """Chronological purged walk-forward folds with explicit purge & embargo gaps."""
    if n_bars <= min_train_bars + purge_bars + embargo_bars + 100 or n_folds < 1:
        return []
    usable_test_total = n_bars - min_train_bars - purge_bars
    fold_len = max(1, usable_test_total // n_folds)
    splits: list[dict[str, int]] = []
    for k in range(n_folds):
        test_start = min_train_bars + purge_bars + k * fold_len
        test_end = n_bars - 1 if k == n_folds - 1 else min(n_bars - 1, test_start + fold_len - 1)
        if test_start >= test_end:
            break
        train_end = max(0, test_start - purge_bars - embargo_bars)
        train_start = 0 if expanding else max(0, train_end - min_train_bars)
        if train_end - train_start < 65:
            continue
        splits.append(
            {
                "fold": k + 1,
                "train_start": train_start,
                "train_end": train_end,
                "purge_start": train_end + 1,
                "purge_end": test_start - 1,
                "test_start": test_start,
                "test_end": test_end,
                "embargo_bars": embargo_bars,
            }
        )
    return splits


@dataclass
class SimConfig:
    cost_model: CostModel = field(default_factory=CostModel)
    max_hold_bars: int = 48
    entry_delay_bars: int = 0
    gap_through_sl: bool = False
    allow_liquidation_check: bool = False
    leverage: float = 1.0
    maintenance_margin_rate: float = 0.005  # 0.5% Binance-style MMR proxy
    warmup_bars: int = 65


class IndependentEventSimulator:
    """Independent bar-by-bar reference simulator.

    Deliberately implemented separately from `fast_backtester.simulate_slice_fast`
    to enable differential equivalence verification and realism stress tests.
    """

    def simulate(
        self,
        candles: list[FuturesCandle],
        signal_fn: Callable[[int], tuple[str | None, float, float]],
        *,
        start_idx: int = 0,
        end_idx: int | None = None,
        config: SimConfig | None = None,
    ) -> list[dict[str, Any]]:
        cfg = config or SimConfig()
        n = len(candles)
        if n < cfg.warmup_bars + 3:
            return []
        end_limit = min(n - 2, end_idx if end_idx is not None else n - 2)
        idx = max(cfg.warmup_bars, start_idx)
        tf_sec = TF_SECONDS_MAP.get(candles[0].timeframe.upper(), 3600)
        cm = cfg.cost_model

        trades: list[dict[str, Any]] = []
        while idx < end_limit:
            direction, risk_dist, tp_dist = signal_fn(idx)
            if direction not in ("LONG", "SHORT") or risk_dist <= 0.0 or tp_dist <= 0.0:
                idx += 1
                continue

            entry_bar = idx + 1 + max(0, int(cfg.entry_delay_bars))
            if entry_bar > end_limit:
                break

            entry_candle = candles[entry_bar]
            entry_px = float(entry_candle.open)
            if entry_px <= 0.0 or not math.isfinite(entry_px):
                idx += 1
                continue

            if direction == "LONG":
                sl_px = entry_px - risk_dist
                tp_px = entry_px + tp_dist
                liq_px = entry_px * (1.0 - max(0.0, (1.0 / max(cfg.leverage, 1.0)) - cfg.maintenance_margin_rate))
            else:
                sl_px = entry_px + risk_dist
                tp_px = entry_px - tp_dist
                liq_px = entry_px * (1.0 + max(0.0, (1.0 / max(cfg.leverage, 1.0)) - cfg.maintenance_margin_rate))

            horizon_end = min(entry_bar + max(1, int(cfg.max_hold_bars)), end_limit)
            outcome = "TIMEOUT"
            exit_bar = horizon_end
            exit_px = float(candles[horizon_end].close)

            for j in range(entry_bar, horizon_end + 1):
                bar = candles[j]
                if direction == "LONG":
                    if cfg.allow_liquidation_check and bar.low <= liq_px and cfg.leverage > 1.0:
                        outcome = "LIQUIDATED"
                        exit_px = float(bar.open) if (cfg.gap_through_sl and bar.open <= liq_px) else liq_px
                        exit_bar = j
                        break
                    if bar.low <= sl_px:
                        outcome = "SL"
                        exit_px = float(bar.open) if (cfg.gap_through_sl and bar.open <= sl_px) else sl_px
                        exit_bar = j
                        break
                    if bar.high >= tp_px:
                        outcome = "TP"
                        exit_px = tp_px
                        exit_bar = j
                        break
                else:
                    if cfg.allow_liquidation_check and bar.high >= liq_px and cfg.leverage > 1.0:
                        outcome = "LIQUIDATED"
                        exit_px = float(bar.open) if (cfg.gap_through_sl and bar.open >= liq_px) else liq_px
                        exit_bar = j
                        break
                    if bar.high >= sl_px:
                        outcome = "SL"
                        exit_px = float(bar.open) if (cfg.gap_through_sl and bar.open >= sl_px) else sl_px
                        exit_bar = j
                        break
                    if bar.low <= tp_px:
                        outcome = "TP"
                        exit_px = tp_px
                        exit_bar = j
                        break

            gross_move = (exit_px - entry_px) if direction == "LONG" else (entry_px - exit_px)
            gross_r = gross_move / risk_dist
            risk_bps = (risk_dist / entry_px) * 10000.0
            hold_hours = ((exit_bar - entry_bar + 1) * tf_sec) / 3600.0
            funding_bps = cm.funding_bps_8h * (hold_hours / 8.0)
            total_cost_bps = cm.base_rt_bps + funding_bps
            cost_r = total_cost_bps / max(risk_bps, 1.0)
            net_r = gross_r - cost_r

            trades.append(
                {
                    "entry_bar": entry_bar,
                    "exit_bar": exit_bar,
                    "entry_time": entry_candle.timestamp_utc,
                    "exit_time": candles[exit_bar].timestamp_utc,
                    "direction": direction,
                    "outcome": outcome,
                    "entry_px": round(entry_px, 8),
                    "exit_px": round(exit_px, 8),
                    "risk_bps": round(risk_bps, 2),
                    "gross_r": round(gross_r, 4),
                    "cost_r": round(cost_r, 4),
                    "net_r": round(net_r, 4),
                    "hold_hours": round(hold_hours, 2),
                    "funding_bps": round(funding_bps, 4),
                    "total_cost_bps": round(total_cost_bps, 4),
                }
            )
            idx = exit_bar + 1

        return trades


def verify_engine_equivalence(
    ref_trades: list[dict[str, Any]],
    fast_trades: list[dict[str, Any]],
    *,
    tol_net_r: float = 1e-3,
) -> dict[str, Any]:
    """Compare independent reference simulator output against fast_backtester."""
    n_ref = len(ref_trades)
    n_fast = len(fast_trades)
    common = min(n_ref, n_fast)
    dir_mismatches = 0
    bar_mismatches = 0
    outcome_mismatches = 0
    max_abs_diff = 0.0
    for k in range(common):
        r = ref_trades[k]
        f = fast_trades[k]
        if r.get("direction") != f.get("direction"):
            dir_mismatches += 1
        if r.get("entry_bar") != f.get("entry_bar") or r.get("exit_bar") != f.get("exit_bar"):
            bar_mismatches += 1
        if r.get("outcome") != f.get("outcome"):
            outcome_mismatches += 1
        diff = abs(float(r.get("net_r", 0.0)) - float(f.get("net_r", 0.0)))
        if diff > max_abs_diff:
            max_abs_diff = diff
    exact_match = (
        n_ref == n_fast
        and dir_mismatches == 0
        and bar_mismatches == 0
        and outcome_mismatches == 0
        and max_abs_diff <= tol_net_r
    )
    return {
        "exact_match": exact_match,
        "ref_trades": n_ref,
        "fast_trades": n_fast,
        "trade_count_diff": n_ref - n_fast,
        "direction_mismatches": dir_mismatches,
        "bar_mismatches": bar_mismatches,
        "outcome_mismatches": outcome_mismatches,
        "max_abs_net_r_diff": round(max_abs_diff, 6),
        "tolerance_net_r": tol_net_r,
    }


def compute_trade_metrics(trades: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute institutional-grade descriptive metrics from a list of trades."""
    n = len(trades)
    if n == 0:
        return {
            "trades": 0,
            "wins": 0,
            "losses": 0,
            "breakeven": 0,
            "win_rate_pct": None,
            "wilson_ci_95": {"low_pct": None, "high_pct": None},
            "expectancy_r": None,
            "gross_expectancy_r": None,
            "avg_cost_r": None,
            "profit_factor": None,
            "total_r": 0.0,
            "max_dd_r": 0.0,
            "calmar_r": None,
            "sharpe_per_trade": None,
            "sortino_per_trade": None,
            "max_losing_streak": 0,
            "avg_hold_h": None,
            "liquidations": 0,
        }
    rs = np.array([float(t["net_r"]) for t in trades], dtype=np.float64)
    grs = np.array([float(t.get("gross_r", t["net_r"])) for t in trades], dtype=np.float64)
    crs = np.array([float(t.get("cost_r", 0.0)) for t in trades], dtype=np.float64)
    wins = int(np.sum(rs > 0.0))
    losses = int(np.sum(rs < 0.0))
    be = n - wins - losses
    gp = float(np.sum(rs[rs > 0.0]))
    gl = float(abs(np.sum(rs[rs < 0.0])))
    pf = round(gp / gl, 3) if gl > 1e-12 else None

    eq = 0.0
    peak = 0.0
    max_dd = 0.0
    cur_streak = 0
    max_streak = 0
    for r in rs:
        eq += float(r)
        if eq > peak:
            peak = eq
        dd = peak - eq
        if dd > max_dd:
            max_dd = dd
        if r < 0.0:
            cur_streak += 1
            if cur_streak > max_streak:
                max_streak = cur_streak
        else:
            cur_streak = 0

    std = float(np.std(rs, ddof=1)) if n > 1 else 0.0
    downside = rs[rs < 0.0]
    down_std = float(np.sqrt(np.mean(downside**2))) if len(downside) > 0 else 0.0
    ci_lo, ci_hi = wilson_ci_95(wins, wins + losses)
    total_r = float(np.sum(rs))
    liqs = sum(1 for t in trades if t.get("outcome") == "LIQUIDATED")
    return {
        "trades": n,
        "wins": wins,
        "losses": losses,
        "breakeven": be,
        "win_rate_pct": round((wins / n) * 100.0, 2),
        "wilson_ci_95": {"low_pct": ci_lo, "high_pct": ci_hi},
        "expectancy_r": round(float(np.mean(rs)), 4),
        "gross_expectancy_r": round(float(np.mean(grs)), 4),
        "avg_cost_r": round(float(np.mean(crs)), 4),
        "profit_factor": pf,
        "total_r": round(total_r, 3),
        "max_dd_r": round(max_dd, 3),
        "calmar_r": round(total_r / max_dd, 3) if max_dd > 1e-9 else None,
        "sharpe_per_trade": round(float(np.mean(rs)) / std, 4) if std > 1e-12 else None,
        "sortino_per_trade": round(float(np.mean(rs)) / down_std, 4) if down_std > 1e-12 else None,
        "max_losing_streak": max_streak,
        "avg_hold_h": round(float(np.mean([float(t.get("hold_hours", 0.0)) for t in trades])), 2),
        "liquidations": liqs,
    }


def block_bootstrap_monte_carlo(
    net_rs: list[float],
    *,
    block_size: int = 5,
    iterations: int = 1000,
    seed: int = 42,
) -> dict[str, Any]:
    """Circular moving-block bootstrap preserving short-range autocorrelation."""
    n = len(net_rs)
    if n < 10:
        return {"status": "INSUFFICIENT_TRADES", "iterations": 0, "n_trades": n}
    bs = max(1, min(int(block_size), n))
    arr = np.asarray(net_rs, dtype=np.float64)
    rng = random.Random(seed)
    n_blocks = math.ceil(n / bs)
    finals = np.empty(iterations, dtype=np.float64)
    max_dds = np.empty(iterations, dtype=np.float64)
    worst_streaks = np.empty(iterations, dtype=np.int32)

    for s in range(iterations):
        sample = np.empty(n, dtype=np.float64)
        pos = 0
        for _ in range(n_blocks):
            start = rng.randrange(n)
            for b in range(bs):
                if pos >= n:
                    break
                sample[pos] = arr[(start + b) % n]
                pos += 1
        eq = np.cumsum(sample)
        peaks = np.maximum.accumulate(np.maximum(eq, 0.0))
        dd = np.max(peaks - eq)
        finals[s] = eq[-1]
        max_dds[s] = dd
        cur = mx = 0
        for r in sample:
            if r < 0.0:
                cur += 1
                if cur > mx:
                    mx = cur
            else:
                cur = 0
        worst_streaks[s] = mx

    return {
        "status": "COMPLETED",
        "method": "circular_moving_block_bootstrap",
        "n_trades": n,
        "block_size": bs,
        "iterations": iterations,
        "seed": seed,
        "final_r_p05": round(float(np.percentile(finals, 5)), 3),
        "final_r_p25": round(float(np.percentile(finals, 25)), 3),
        "final_r_p50": round(float(np.percentile(finals, 50)), 3),
        "final_r_p75": round(float(np.percentile(finals, 75)), 3),
        "final_r_p95": round(float(np.percentile(finals, 95)), 3),
        "max_dd_r_p50": round(float(np.percentile(max_dds, 50)), 3),
        "max_dd_r_p95": round(float(np.percentile(max_dds, 95)), 3),
        "max_dd_r_p99": round(float(np.percentile(max_dds, 99)), 3),
        "losing_streak_p95": int(np.percentile(worst_streaks, 95)),
        "losing_streak_max": int(np.max(worst_streaks)),
        "prob_positive_pct": round(float(np.mean(finals > 0.0) * 100.0), 2),
        "prob_dd_gt_20r_pct": round(float(np.mean(max_dds > 20.0) * 100.0), 2),
    }


def losing_streak_stress(
    max_losing_streak: int,
    *,
    risk_pct_levels: tuple[float, ...] = (0.5, 1.0, 2.0),
) -> dict[str, Any]:
    """Compound equity drawdown across consecutive losing-streak scenarios."""
    k_obs = max(0, int(max_losing_streak))
    scenarios: dict[str, Any] = {}
    for risk_pct in risk_pct_levels:
        f = risk_pct / 100.0
        scenarios[f"risk_{risk_pct:.1f}pct"] = {
            "observed_streak_dd_pct": round((1.0 - (1.0 - f) ** k_obs) * 100.0, 2),
            "streak_10_dd_pct": round((1.0 - (1.0 - f) ** 10) * 100.0, 2),
            "streak_15_dd_pct": round((1.0 - (1.0 - f) ** 15) * 100.0, 2),
            "streak_20_dd_pct": round((1.0 - (1.0 - f) ** 20) * 100.0, 2),
            "streak_30_dd_pct": round((1.0 - (1.0 - f) ** 30) * 100.0, 2),
        }
    return {"observed_max_losing_streak": k_obs, "scenarios": scenarios}


def synthetic_shock_stress(net_rs: list[float], *, shock_r: float = -2.5, shock_prob: float = 0.02, seed: int = 17) -> dict[str, Any]:
    """Stress a realized R-series with injected tail gap/flash-crash shocks."""
    if not net_rs:
        return {"status": "NO_TRADES"}
    rng = random.Random(seed)
    stressed = [
        (float(r) + shock_r if (r < 0 and rng.random() < shock_prob * 2.0) else float(r))
        for r in net_rs
    ]
    n_shocked = sum(1 for a, b in zip(net_rs, stressed) if a != b)
    eq = peak = dd = 0.0
    for r in stressed:
        eq += r
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    return {
        "status": "COMPLETED",
        "shock_r": shock_r,
        "shock_prob_param": shock_prob,
        "trades_shocked": n_shocked,
        "baseline_expectancy_r": round(float(np.mean(net_rs)), 4),
        "stressed_expectancy_r": round(float(np.mean(stressed)), 4),
        "stressed_total_r": round(float(np.sum(stressed)), 3),
        "stressed_max_dd_r": round(dd, 3),
    }


def benjamini_hochberg_fdr(p_values: list[float], q: float = 0.05) -> list[dict[str, Any]]:
    """Standard Benjamini-Hochberg FDR adjustment."""
    m = len(p_values)
    if m == 0:
        return []
    indexed = sorted(enumerate(p_values), key=lambda x: x[1])
    adj = [1.0] * m
    running_min = 1.0
    for rank_rev, (orig_i, pval) in enumerate(reversed(indexed)):
        rank = m - rank_rev
        val = min(running_min, max(0.0, min(1.0, pval * m / rank)))
        running_min = val
        adj[orig_i] = val
    return [
        {
            "index": i,
            "p_value": round(p_values[i], 6),
            "q_value": round(adj[i], 6),
            "significant": adj[i] <= q,
        }
        for i in range(m)
    ]


def compute_deflated_sharpe_penalty(
    sharpe_per_trade: float | None,
    n_trades: int,
    n_trials: int,
) -> dict[str, Any]:
    """Conservative multiple-testing Sharpe haircut (Lopez de Prado style proxy)."""
    if sharpe_per_trade is None or n_trades < 10 or n_trials < 1:
        return {"status": "INSUFFICIENT_DATA", "adjusted_sharpe": None, "expected_max_noise_sharpe": None}
    euler = 0.5772156649
    if n_trials == 1:
        z_max = 0.0
    else:
        z1 = math.sqrt(2.0 * math.log(max(n_trials, 2)))
        z_max = (1.0 - euler) * z1 + euler * math.sqrt(2.0 * math.log(max(n_trials, 2) / math.e + 1.0))
    noise_sr = z_max / math.sqrt(n_trades)
    adj_sr = sharpe_per_trade - noise_sr
    return {
        "status": "COMPLETED",
        "raw_sharpe_per_trade": round(sharpe_per_trade, 4),
        "n_trades": n_trades,
        "n_trials": n_trials,
        "expected_max_noise_sharpe": round(noise_sr, 4),
        "adjusted_sharpe_per_trade": round(adj_sr, 4),
        "survives_multiple_testing": adj_sr > 0.0,
    }


def classify_challenger(
    *,
    base_metrics: dict[str, Any],
    stress_15x_metrics: dict[str, Any],
    stress_20x_metrics: dict[str, Any],
    min_trades: int = 30,
    max_dd_r_cap: float = 35.0,
) -> dict[str, Any]:
    """Classify a strategy candidate without ever authorizing LIVE execution."""
    n = int(base_metrics.get("trades", 0))
    exp1 = base_metrics.get("expectancy_r")
    exp15 = stress_15x_metrics.get("expectancy_r")
    exp20 = stress_20x_metrics.get("expectancy_r")
    dd1 = float(base_metrics.get("max_dd_r", 0.0))

    if n < min_trades or exp1 is None:
        cls = CLS_INSUFFICIENT_EVIDENCE
        reason = f"Only {n} OOS trades (< {min_trades} minimum)"
    elif exp1 <= 0.0:
        cls = CLS_REJECTED_NEGATIVE_EXP
        reason = f"Base 1.0x expectancy {exp1:+.4f}R <= 0"
    elif (exp15 is None or exp15 <= 0.0) or (exp20 is None or exp20 <= 0.0):
        cls = CLS_REJECTED_COST_FRAGILITY
        reason = f"Positive at 1.0x ({exp1:+.4f}R) but fails cost stress (1.5x={exp15}, 2.0x={exp20})"
    elif dd1 > max_dd_r_cap:
        cls = CLS_REJECTED_DRAWDOWN_RISK
        reason = f"Max DD {dd1:.2f}R exceeds cap {max_dd_r_cap:.2f}R"
    else:
        cls = CLS_FROZEN_PROSPECTIVE_CHALLENGER
        reason = f"Survived 1.0x/1.5x/2.0x cost stress (n={n}, exp1={exp1:+.4f}R, dd={dd1:.2f}R); requires prospective SHADOW"

    return {
        "classification": cls,
        "reason": reason,
        "live_authorized": False,
        "real_account_verdict": "NOT_READY_FOR_LIVE",
        "target_status": "TARGET_NOT_ACHIEVED",
    }
