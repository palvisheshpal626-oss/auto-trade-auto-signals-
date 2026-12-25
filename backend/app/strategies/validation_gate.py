"""Strategy Validation & Promotion Gate (Phases 4, 5 & 12)."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from loguru import logger
from pydantic import BaseModel, Field


class StrategyValidationStatus(StrEnum):
    NOT_TESTED = "NOT TESTED"
    IN_TESTING = "IN TESTING"
    INSUFFICIENT_DATA = "INSUFFICIENT DATA"
    NEGATIVE_EXPECTANCY = "NEGATIVE EXPECTANCY"
    UNSTABLE = "UNSTABLE"
    SHADOW_ONLY = "SHADOW ONLY"
    VALIDATED_FOR_DEMO = "VALIDATED FOR DEMO"
    DEGRADED = "DEGRADED"
    DISABLED = "DISABLED"


class StrategyValidationRecord(BaseModel):
    strategy_id: str
    strategy_name: str = ""
    category: str = ""
    symbol: str = "EURUSD"
    timeframe: str = "M15"
    status: StrategyValidationStatus = StrategyValidationStatus.NOT_TESTED
    trade_count: int = 0
    oos_trade_count: int = 0
    win_rate_pct: float = 0.0
    win_rate_ci_95: list[float] = Field(default_factory=lambda: [0.0, 0.0])
    gross_profit: float = 0.0
    gross_loss: float = 0.0
    net_profit: float = 0.0
    profit_factor: float = 0.0
    expectancy: float = 0.0
    oos_expectancy: float = 0.0
    oos_profit_factor: float = 0.0
    average_win: float = 0.0
    average_loss: float = 0.0
    max_drawdown_pct: float = 0.0
    average_rr: float = 0.0
    commission_cost: float = 0.0
    swap_cost: float = 0.0
    slippage_cost: float = 0.0
    stability_score: float = 0.0
    meets_80pct_target: bool = False
    demo_eligible: bool = False
    reason: str = "Not yet evaluated"
    updated_at_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


def _wilson_ci(wins: int, total: int, z: float = 1.96) -> list[float]:
    if total <= 0:
        return [0.0, 0.0]
    p = wins / total
    denom = 1.0 + z * z / total
    center = (p + z * z / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * total)) / total)) / denom
    return [
        round(max(0.0, (center - half) * 100.0), 2),
        round(min(100.0, (center + half) * 100.0), 2),
    ]


class StrategyValidationGate:
    """Evaluates M12 strategies out-of-sample with realistic costs & gates DEMO promotion."""

    MIN_TOTAL_TRADES = 20
    MIN_OOS_TRADES = 8
    MAX_ACCEPTABLE_DD_PCT = 8.0

    def __init__(self, sqlite: Any | None = None) -> None:
        self.sqlite = sqlite
        self.records: dict[str, StrategyValidationRecord] = {}
        self._ensure_table()
        self._load()

    def _ensure_table(self) -> None:
        if self.sqlite is None:
            return
        try:
            with self.sqlite.transaction() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS strategy_validation_gate (
                        strategy_id TEXT PRIMARY KEY,
                        status TEXT NOT NULL,
                        demo_eligible INTEGER NOT NULL,
                        payload_json TEXT NOT NULL,
                        updated_at_utc TEXT NOT NULL
                    );
                    """
                )
        except Exception as exc:
            logger.warning("StrategyValidationGate table setup skipped: {}", exc)

    def _load(self) -> None:
        if self.sqlite is None:
            return
        try:
            with self.sqlite.transaction() as conn:
                rows = conn.execute("SELECT payload_json FROM strategy_validation_gate").fetchall()
                for r in rows:
                    rec = StrategyValidationRecord.model_validate_json(r["payload_json"])
                    self.records[rec.strategy_id] = rec
        except Exception:
            pass

    def _persist(self, rec: StrategyValidationRecord) -> None:
        if self.sqlite is None:
            return
        try:
            with self.sqlite.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO strategy_validation_gate
                        (strategy_id, status, demo_eligible, payload_json, updated_at_utc)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(strategy_id) DO UPDATE SET
                        status = excluded.status,
                        demo_eligible = excluded.demo_eligible,
                        payload_json = excluded.payload_json,
                        updated_at_utc = excluded.updated_at_utc;
                    """,
                    (
                        rec.strategy_id,
                        rec.status.value,
                        1 if rec.demo_eligible else 0,
                        rec.model_dump_json(),
                        rec.updated_at_utc,
                    ),
                )
        except Exception:
            pass

    def is_demo_eligible(self, strategy_id: str) -> tuple[bool, str]:
        rec = self.records.get(strategy_id)
        if rec is None:
            return False, f"Strategy {strategy_id} status is NOT TESTED (observation/shadow only)."
        if rec.status == StrategyValidationStatus.VALIDATED_FOR_DEMO and rec.demo_eligible:
            return True, "VALIDATED FOR DEMO"
        return False, f"Strategy {strategy_id} status is {rec.status.value}: {rec.reason}"

    def validated_strategy_ids(self) -> set[str]:
        return {
            sid
            for sid, rec in self.records.items()
            if rec.status == StrategyValidationStatus.VALIDATED_FOR_DEMO and rec.demo_eligible
        }

    def evaluate_all_strategies(
        self,
        services: Any,
        symbol: str = "EURUSD",
        timeframe: str = "M15",
        bars_count: int = 1200,
        multi_symbol: bool = True,
    ) -> dict[str, Any]:
        """Run walk-forward OOS validation with realistic costs on all M12 strategies."""
        reg = getattr(getattr(services, "strategies", None), "registry", None)
        qr = getattr(services, "quant_research", None)
        chart_ta = getattr(services, "chart_ta", None)
        if reg is None or chart_ta is None:
            return {"error": "StrategyRegistry or ChartTA unavailable", "tested": 0}

        universe = (
            [symbol, "GBPUSD", "USDJPY", "AUDUSD", "USDCAD"]
            if multi_symbol and symbol == "EURUSD"
            else [symbol]
        )
        symbol_candles: dict[str, list[Any]] = {}
        for sym in universe:
            c_list = chart_ta.get_candles(sym, timeframe, count=bars_count)
            if len(c_list) >= 220:
                symbol_candles[sym] = c_list

        if not symbol_candles:
            return {
                "error": f"Insufficient MT5 historical bars (< 220) for {universe} {timeframe}",
                "tested": 0,
            }

        # Realistic cost assumptions (spread + slippage + commission in USD)
        spread_cost_per_trade = 1.40
        slippage_cost_per_trade = 0.40
        commission_per_trade = 0.70
        total_cost_per_trade = (
            spread_cost_per_trade + slippage_cost_per_trade + commission_per_trade
        )

        strategies = reg.list_strategies(enabled_only=False)
        summary_counts: dict[str, int] = {s.value: 0 for s in StrategyValidationStatus}

        for strat in strategies:
            sid = strat.strategy_id
            spec = reg.get_spec(sid) if hasattr(reg, "get_spec") else None
            sname = str(getattr(spec, "name", getattr(strat, "name", sid)))
            cat_obj = getattr(spec, "category", getattr(strat, "category", None))
            cat_val = str(getattr(cat_obj, "value", cat_obj or "UNKNOWN"))
            is_enabled = getattr(spec, "enabled", getattr(strat, "enabled", True))
            if not is_enabled:
                rec = StrategyValidationRecord(
                    strategy_id=sid,
                    strategy_name=sname,
                    category=cat_val,
                    symbol=",".join(symbol_candles.keys()),
                    timeframe=timeframe,
                    status=StrategyValidationStatus.DISABLED,
                    demo_eligible=False,
                    reason="Disabled in StrategyRegistry",
                )
                self.records[sid] = rec
                self._persist(rec)
                summary_counts[rec.status.value] += 1
                continue

            is_pnls: list[float] = []
            oos_pnls: list[float] = []
            if qr is not None and hasattr(qr, "_simulate_strategy_on_bars"):
                for sym, c_list in symbol_candles.items():
                    split_idx = int(len(c_list) * 0.60)
                    is_pnls.extend(
                        qr._simulate_strategy_on_bars(strat, c_list[:split_idx], sym, timeframe)
                    )
                    oos_pnls.extend(
                        qr._simulate_strategy_on_bars(
                            strat, c_list[split_idx - 60 :], sym, timeframe
                        )
                    )

            wins = 0
            gross_p = 0.0
            gross_l = 0.0
            # Deduct explicit commission/slippage stress
            is_net = [p - commission_per_trade - slippage_cost_per_trade for p in is_pnls]
            oos_net = [p - commission_per_trade - slippage_cost_per_trade for p in oos_pnls]
            all_net = is_net + oos_net

            for p in all_net:
                if p > 0:
                    wins += 1
                    gross_p += p
                elif p < 0:
                    gross_l += abs(p)

            total_t = len(all_net)
            oos_t = len(oos_net)
            net_p = round(sum(all_net), 2)
            pf = (
                round(gross_p / max(gross_l, 1e-6), 3)
                if gross_l > 0
                else (99.0 if gross_p > 0 else 0.0)
            )
            exp = round(net_p / total_t, 2) if total_t > 0 else 0.0

            oos_gp = sum(p for p in oos_net if p > 0)
            oos_gl = sum(abs(p) for p in oos_net if p < 0)
            oos_exp = round(sum(oos_net) / oos_t, 2) if oos_t > 0 else 0.0
            oos_pf = (
                round(oos_gp / max(oos_gl, 1e-6), 3)
                if oos_gl > 0
                else (99.0 if oos_gp > 0 else 0.0)
            )

            win_arr = [p for p in all_net if p > 0]
            loss_arr = [abs(p) for p in all_net if p < 0]
            avg_w = round(sum(win_arr) / len(win_arr), 2) if win_arr else 0.0
            avg_l = round(sum(loss_arr) / len(loss_arr), 2) if loss_arr else 0.0
            avg_rr = round(avg_w / max(avg_l, 1e-6), 2) if avg_l > 0 else 0.0

            # Max drawdown on $10,000 normalized unit capital
            eq = 10000.0
            peak = 10000.0
            max_dd = 0.0
            for p in all_net:
                eq += p
                peak = max(peak, eq)
                max_dd = max(max_dd, (peak - eq) / peak * 100.0)

            stability = 0.0
            if total_t > 0 and oos_t > 0:
                is_exp = sum(is_net) / max(len(is_net), 1)
                if is_exp > 0 and oos_exp > 0:
                    stability = round(min(1.0, oos_exp / max(is_exp, 1e-6)), 3)

            # Classification rules
            if total_t < self.MIN_TOTAL_TRADES or oos_t < self.MIN_OOS_TRADES:
                status = StrategyValidationStatus.INSUFFICIENT_DATA
                eligible = False
                reason = (
                    f"Sample too small (total={total_t}/{self.MIN_TOTAL_TRADES}, "
                    f"OOS={oos_t}/{self.MIN_OOS_TRADES})"
                )
            elif oos_exp <= 0 or oos_pf <= 1.0:
                status = StrategyValidationStatus.NEGATIVE_EXPECTANCY
                eligible = False
                reason = f"OOS expectancy ${oos_exp:.2f} / PF {oos_pf:.2f} after costs"
            elif max_dd > self.MAX_ACCEPTABLE_DD_PCT:
                status = StrategyValidationStatus.UNSTABLE
                eligible = False
                reason = f"Max DD {max_dd:.2f}% > {self.MAX_ACCEPTABLE_DD_PCT:.2f}%"
            elif stability < 0.35:
                status = StrategyValidationStatus.SHADOW_ONLY
                eligible = False
                reason = f"IS/OOS stability {stability:.2f} < 0.35; kept in shadow testing"
            else:
                status = StrategyValidationStatus.VALIDATED_FOR_DEMO
                eligible = True
                reason = f"OOS Exp=${oos_exp:.2f}, PF={oos_pf:.2f}, T={total_t}, DD={max_dd:.2f}%"

            rec = StrategyValidationRecord(
                strategy_id=sid,
                strategy_name=sname,
                category=cat_val,
                symbol=",".join(symbol_candles.keys()),
                timeframe=timeframe,
                status=status,
                trade_count=total_t,
                oos_trade_count=oos_t,
                win_rate_pct=round((wins / total_t) * 100.0, 2) if total_t > 0 else 0.0,
                win_rate_ci_95=_wilson_ci(wins, total_t),
                gross_profit=round(gross_p, 2),
                gross_loss=round(gross_l, 2),
                net_profit=net_p,
                profit_factor=pf,
                expectancy=exp,
                oos_expectancy=oos_exp,
                oos_profit_factor=oos_pf,
                average_win=avg_w,
                average_loss=avg_l,
                max_drawdown_pct=round(max_dd, 2),
                average_rr=avg_rr,
                commission_cost=round(total_t * commission_per_trade, 2),
                swap_cost=0.0,
                slippage_cost=round(total_t * slippage_cost_per_trade, 2),
                stability_score=stability,
                meets_80pct_target=(
                    eligible
                    and (round((wins / total_t) * 100.0, 2) if total_t > 0 else 0.0) >= 80.0
                ),
                demo_eligible=eligible,
                reason=reason,
            )
            self.records[sid] = rec
            self._persist(rec)
            summary_counts[status.value] += 1

        return {
            "symbol": ",".join(symbol_candles.keys()),
            "timeframe": timeframe,
            "bars_used": sum(len(v) for v in symbol_candles.values()),
            "tested": len(strategies),
            "cost_per_trade_usd": round(total_cost_per_trade, 2),
            "summary": summary_counts,
            "validated_for_demo": sorted(self.validated_strategy_ids()),
            "meets_80pct_target": sorted(
                sid for sid, r in self.records.items() if r.meets_80pct_target
            ),
        }

    def list_records(self) -> list[dict[str, Any]]:
        return [r.model_dump(mode="json") for r in self.records.values()]
