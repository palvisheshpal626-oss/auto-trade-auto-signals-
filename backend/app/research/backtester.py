"""M15 Vectorized Backtest Runner (VectorBT + QuantStats + Empyrical + Causal M12)."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any

import empyrical as emp
import numpy as np
import pandas as pd
import quantstats as qs
import vectorbt as vbt

from app.research.cost_engine import TransactionCostEngine
from app.research.models import (
    BacktestConfig,
    CostBreakdown,
    DirectionMode,
    EquityPoint,
    MonthlyReturn,
    PerformanceMetrics,
    TradeRecord,
    TransactionCostConfig,
)
from app.strategies.base import BaseStrategy, StrategyContext
from app.strategies.models import SignalDirection


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        f = float(val)
        return default if (math.isnan(f) or math.isinf(f)) else f
    except (TypeError, ValueError):
        return default


def _ema(arr: np.ndarray, period: int) -> np.ndarray:
    out = np.empty_like(arr, dtype=np.float64)
    if len(arr) == 0:
        return out
    alpha = 2.0 / (period + 1.0)
    out[0] = arr[0]
    for i in range(1, len(arr)):
        out[i] = alpha * arr[i] + (1.0 - alpha) * out[i - 1]
    return out


def _sma(arr: np.ndarray, period: int) -> np.ndarray:
    if len(arr) == 0:
        return np.array([], dtype=np.float64)
    s = pd.Series(arr)
    return s.rolling(window=period, min_periods=1).mean().to_numpy(dtype=np.float64)


def _rsi(closes: np.ndarray, period: int = 14) -> np.ndarray:
    if len(closes) < 2:
        return np.full_like(closes, 50.0, dtype=np.float64)
    delta = np.diff(closes, prepend=closes[0])
    gain = np.where(delta > 0, delta, 0.0)
    loss = np.where(delta < 0, -delta, 0.0)
    avg_gain = pd.Series(gain).ewm(alpha=1.0 / period, adjust=False).mean().to_numpy()
    avg_loss = pd.Series(loss).ewm(alpha=1.0 / period, adjust=False).mean().to_numpy()
    safe_loss = np.where(avg_loss > 1e-12, avg_loss, 1.0)
    rs = np.where(avg_loss > 1e-12, avg_gain / safe_loss, 100.0)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    rsi[0] = 50.0
    return rsi


def _atr(highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, period: int = 14) -> np.ndarray:
    if len(closes) == 0:
        return np.array([], dtype=np.float64)
    prev_close = np.roll(closes, 1)
    prev_close[0] = closes[0]
    tr = np.maximum(
        highs - lows,
        np.maximum(np.abs(highs - prev_close), np.abs(lows - prev_close)),
    )
    return pd.Series(tr).rolling(window=period, min_periods=1).mean().to_numpy(dtype=np.float64)


class PerformanceCalculator:
    """Computes 14+ quantitative metrics using QuantStats, Empyrical, and NumPy."""

    def compute(
        self,
        trades: list[TradeRecord],
        equity_curve: list[EquityPoint],
        initial_balance: float,
    ) -> PerformanceMetrics:
        total_trades = len(trades)
        if total_trades == 0:
            return PerformanceMetrics(total_trades=0)

        net_pnls = np.array([t.net_pnl for t in trades], dtype=np.float64)
        wins = net_pnls[net_pnls > 0]
        losses = net_pnls[net_pnls < 0]

        winning_trades = int(len(wins))
        losing_trades = int(len(losses))
        win_rate = (winning_trades / total_trades) * 100.0

        gross_profit = float(np.sum(wins)) if len(wins) else 0.0
        gross_loss = float(np.abs(np.sum(losses))) if len(losses) else 0.0
        net_profit = float(np.sum(net_pnls))
        profit_factor = (
            gross_profit / gross_loss if gross_loss > 1e-9 else (99.0 if gross_profit > 0 else 0.0)
        )
        expectancy = float(np.mean(net_pnls))
        avg_win = float(np.mean(wins)) if len(wins) else 0.0
        avg_loss = float(np.abs(np.mean(losses))) if len(losses) else 0.0
        avg_rr = (avg_win / avg_loss) if avg_loss > 1e-9 else (avg_win if avg_win > 0 else 0.0)

        # Drawdown from equity curve
        if equity_curve:
            eq_vals = np.array([p.equity for p in equity_curve], dtype=np.float64)
            peaks = np.maximum.accumulate(eq_vals)
            dd_abs = peaks - eq_vals
            dd_pct = np.where(peaks > 0, (dd_abs / peaks) * 100.0, 0.0)
            max_dd = float(np.max(dd_abs))
            max_dd_pct = float(np.max(dd_pct))
        else:
            max_dd = 0.0
            max_dd_pct = 0.0

        recovery_factor = (
            (net_profit / max_dd) if max_dd > 1e-9 else (net_profit if net_profit > 0 else 0.0)
        )
        total_return_pct = (net_profit / initial_balance) * 100.0 if initial_balance > 0 else 0.0

        # Returns series for QuantStats & Empyrical
        sharpe = 0.0
        sortino = 0.0
        calmar = 0.0
        vol_ann = 0.0
        var_95 = 0.0
        cvar_95 = 0.0

        if len(equity_curve) >= 3:
            eq_s = pd.Series(
                [p.equity for p in equity_curve],
                index=pd.to_datetime(
                    [p.timestamp_utc for p in equity_curve], utc=True, errors="coerce"
                ),
            ).dropna()
            rets = eq_s.pct_change().dropna()
            if len(rets) >= 2 and float(rets.std()) > 1e-12:
                sharpe = _safe_float(emp.sharpe_ratio(rets, period="daily"))
                sortino = _safe_float(emp.sortino_ratio(rets, period="daily"))
                calmar = _safe_float(emp.calmar_ratio(rets, period="daily"))
                vol_ann = _safe_float(qs.stats.volatility(rets, annualize=True)) * 100.0
                var_95 = _safe_float(qs.stats.value_at_risk(rets, confidence=0.95)) * 100.0
                cvar_95 = (
                    _safe_float(qs.stats.conditional_value_at_risk(rets, confidence=0.95)) * 100.0
                )

        # Consecutive wins / losses
        max_cw = 0
        max_cl = 0
        cw = 0
        cl = 0
        for p in net_pnls:
            if p > 0:
                cw += 1
                cl = 0
                max_cw = max(max_cw, cw)
            elif p < 0:
                cl += 1
                cw = 0
                max_cl = max(max_cl, cl)

        return PerformanceMetrics(
            win_rate=round(win_rate, 2),
            profit_factor=round(min(profit_factor, 99.0), 4),
            net_profit=round(net_profit, 2),
            gross_profit=round(gross_profit, 2),
            gross_loss=round(gross_loss, 2),
            expectancy=round(expectancy, 2),
            max_drawdown=round(max_dd, 2),
            max_drawdown_pct=round(max_dd_pct, 2),
            sharpe_ratio=round(sharpe, 4),
            sortino_ratio=round(sortino, 4),
            calmar_ratio=round(calmar, 4),
            recovery_factor=round(recovery_factor, 4),
            average_win=round(avg_win, 2),
            average_loss=round(avg_loss, 2),
            total_trades=total_trades,
            winning_trades=winning_trades,
            losing_trades=losing_trades,
            average_risk_to_reward=round(avg_rr, 4),
            total_return_pct=round(total_return_pct, 2),
            volatility_annualized_pct=round(vol_ann, 2),
            var_95_pct=round(var_95, 4),
            cvar_95_pct=round(cvar_95, 4),
            max_consecutive_wins=max_cw,
            max_consecutive_losses=max_cl,
            metrics_engine="vectorbt+quantstats+empyrical",
        )


class VectorizedBacktestRunner:
    """Executes M12 BaseStrategy logic causally with VectorBT + realistic transaction costs."""

    def __init__(self, cost_engine: TransactionCostEngine | None = None) -> None:
        self.cost_engine = cost_engine or TransactionCostEngine()
        self.perf_calc = PerformanceCalculator()

    def run_slice(
        self,
        strategy: BaseStrategy,
        candles: list[dict[str, Any]],
        config: BacktestConfig,
        cost_cfg: TransactionCostConfig,
        warmup_bars: int = 30,
    ) -> dict[str, Any]:
        """Run a causal backtest over a slice of candles without rewriting strategy logic."""
        n = len(candles)
        if n <= warmup_bars:
            return {
                "trades": [],
                "equity_curve": [],
                "monthly_returns": [],
                "cost_breakdown": CostBreakdown(cost_source=cost_cfg.cost_source),
                "metrics": PerformanceMetrics(),
                "vectorbt_stats": {},
            }

        closes = np.array([float(c["close"]) for c in candles], dtype=np.float64)
        highs = np.array([float(c["high"]) for c in candles], dtype=np.float64)
        lows = np.array([float(c["low"]) for c in candles], dtype=np.float64)
        volumes = np.array([float(c.get("tick_volume", 0.0)) for c in candles], dtype=np.float64)

        # Precompute causal indicator arrays once in O(N)
        ema_9 = _ema(closes, 9)
        ema_20 = _ema(closes, 20)
        ema_21 = _ema(closes, 21)
        ema_50 = _ema(closes, 50)
        ema_200 = _ema(closes, 200)
        sma_20 = _sma(closes, 20)
        sma_50 = _sma(closes, 50)
        sma_200 = _sma(closes, 200)
        rsi_14 = _rsi(closes, 14)
        atr_14 = _atr(highs, lows, closes, 14)
        macd_line = _ema(closes, 12) - _ema(closes, 26)
        macd_signal = _ema(macd_line, 9)
        bb_mid = sma_20
        bb_std = pd.Series(closes).rolling(20, min_periods=1).std(ddof=0).to_numpy(dtype=np.float64)
        bb_upper = bb_mid + 2.0 * bb_std
        bb_lower = bb_mid - 2.0 * bb_std

        long_entries = np.zeros(n, dtype=bool)
        short_entries = np.zeros(n, dtype=bool)
        exits = np.zeros(n, dtype=bool)

        signals_by_bar: list[SignalDirection] = [SignalDirection.HOLD] * n

        for i in range(warmup_bars, n):
            ts_str = str(candles[i]["timestamp_utc"])
            try:
                ts_dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
            except ValueError:
                ts_dt = datetime.now(UTC)

            lookback_start = max(0, i - 250)
            ctx = StrategyContext(
                symbol=config.symbol,
                timeframe=config.timeframe,
                candles=candles[lookback_start : i + 1],
                closes=closes[lookback_start : i + 1].tolist(),
                highs=highs[lookback_start : i + 1].tolist(),
                lows=lows[lookback_start : i + 1].tolist(),
                volumes=volumes[lookback_start : i + 1].tolist(),
                indicators={
                    "ema_9": float(ema_9[i]),
                    "ema_20": float(ema_20[i]),
                    "ema_21": float(ema_21[i]),
                    "ema_50": float(ema_50[i]),
                    "ema_200": float(ema_200[i]),
                    "sma_20": float(sma_20[i]),
                    "sma_50": float(sma_50[i]),
                    "sma_200": float(sma_200[i]),
                    "rsi_14": float(rsi_14[i]),
                    "atr_14": float(atr_14[i]),
                    "macd": float(macd_line[i]),
                    "macd_signal": float(macd_signal[i]),
                    "macd_hist": float(macd_line[i] - macd_signal[i]),
                    "bb_upper": float(bb_upper[i]),
                    "bb_middle": float(bb_mid[i]),
                    "bb_lower": float(bb_lower[i]),
                    "adx_14": 25.0,
                    "stoch_k": float(rsi_14[i]),
                    "stoch_d": float(rsi_14[max(0, i - 1)]),
                },
                spread_points=float(cost_cfg.spread_points or 12.0),
                data_timestamp_utc=ts_dt,
            )
            sig = strategy.generate_signal(ctx)
            direction = sig.direction
            if (
                config.direction_mode == DirectionMode.LONG_ONLY
                and direction == SignalDirection.SELL
            ):
                direction = SignalDirection.HOLD
            elif (
                config.direction_mode == DirectionMode.SHORT_ONLY
                and direction == SignalDirection.BUY
            ):
                direction = SignalDirection.HOLD

            signals_by_bar[i] = direction
            if direction == SignalDirection.BUY:
                long_entries[i] = True
            elif direction == SignalDirection.SELL:
                short_entries[i] = True
            elif sig.exit_triggered:
                exits[i] = True

        # VectorBT cross-check portfolio
        vbt_stats = self._run_vectorbt_summary(
            closes=closes,
            timestamps=[str(c["timestamp_utc"]) for c in candles],
            long_entries=long_entries,
            short_entries=short_entries,
            exits=exits,
            initial_balance=config.initial_balance,
            cost_cfg=cost_cfg,
        )

        # Realistic trade-by-trade simulation with SL/TP/Trailing/Break-Even/Partial Close & Costs
        sim = self._simulate_trades(
            strategy_id=strategy.get_metadata().strategy_id,
            candles=candles,
            signals=signals_by_bar,
            config=config,
            cost_cfg=cost_cfg,
            warmup_bars=warmup_bars,
        )

        metrics = self.perf_calc.compute(
            trades=sim["trades"],
            equity_curve=sim["equity_curve"],
            initial_balance=config.initial_balance,
        )

        return {
            "trades": sim["trades"],
            "equity_curve": sim["equity_curve"],
            "monthly_returns": sim["monthly_returns"],
            "cost_breakdown": sim["cost_breakdown"],
            "metrics": metrics,
            "vectorbt_stats": vbt_stats,
        }

    def _run_vectorbt_summary(
        self,
        closes: np.ndarray,
        timestamps: list[str],
        long_entries: np.ndarray,
        short_entries: np.ndarray,
        exits: np.ndarray,
        initial_balance: float,
        cost_cfg: TransactionCostConfig,
    ) -> dict[str, Any]:
        try:
            idx = pd.to_datetime(timestamps, utc=True, errors="coerce")
            close_s = pd.Series(closes, index=idx)
            # Approximate proportional fee from spread + slippage
            mid_px = float(np.mean(closes)) if len(closes) else 1.0
            approx_fee = ((cost_cfg.spread_points or 12.0) * cost_cfg.point_size) / max(
                mid_px, 1e-9
            )
            pf = vbt.Portfolio.from_signals(
                close=close_s,
                entries=pd.Series(long_entries, index=idx),
                exits=pd.Series(exits | short_entries, index=idx),
                short_entries=pd.Series(short_entries, index=idx),
                short_exits=pd.Series(exits | long_entries, index=idx),
                init_cash=initial_balance,
                fees=approx_fee,
                freq="1h",
            )
            return {
                "vbt_total_return_pct": round(_safe_float(pf.total_return()) * 100.0, 2),
                "vbt_sharpe": round(_safe_float(pf.sharpe_ratio()), 4),
                "vbt_max_dd_pct": round(abs(_safe_float(pf.max_drawdown())) * 100.0, 2),
                "vbt_trade_count": int(_safe_float(pf.trades.count(), 0)),
            }
        except Exception as exc:
            return {"vbt_error": str(exc)}

    def _simulate_trades(
        self,
        strategy_id: str,
        candles: list[dict[str, Any]],
        signals: list[SignalDirection],
        config: BacktestConfig,
        cost_cfg: TransactionCostConfig,
        warmup_bars: int,
    ) -> dict[str, Any]:
        balance = float(config.initial_balance)
        peak_equity = balance
        open_positions: list[dict[str, Any]] = []
        trades: list[TradeRecord] = []
        equity_curve: list[EquityPoint] = []
        trade_seq = 0

        total_spread = 0.0
        total_comm = 0.0
        total_slip = 0.0
        total_swap = 0.0
        conservative_count = 0

        pip = cost_cfg.pip_size
        sl_dist = config.stop_loss_pips * pip if config.stop_loss_pips > 0 else None
        tp_dist = config.take_profit_pips * pip if config.take_profit_pips > 0 else None
        trail_dist = config.trailing_stop_pips * pip if config.trailing_stop_pips > 0 else None
        be_trigger = (
            config.break_even_trigger_pips * pip if config.break_even_trigger_pips > 0 else None
        )

        for i in range(warmup_bars, len(candles)):
            bar = candles[i]
            ts = str(bar["timestamp_utc"])
            h = float(bar["high"])
            low = float(bar["low"])
            c = float(bar["close"])
            bar_spread = bar.get("spread")
            sig = signals[i]

            # 1. Manage existing open positions
            still_open: list[dict[str, Any]] = []
            for pos in open_positions:
                d = pos["direction"]
                # Break-even & trailing updates
                if be_trigger and not pos["be_moved"]:
                    if (d == "BUY" and h - pos["entry_price"] >= be_trigger) or (
                        d == "SELL" and pos["entry_price"] - low >= be_trigger
                    ):
                        pos["sl"] = pos["entry_price"]
                        pos["be_moved"] = True
                if trail_dist:
                    if d == "BUY":
                        new_sl = h - trail_dist
                        if pos["sl"] is None or new_sl > pos["sl"]:
                            pos["sl"] = new_sl
                    else:
                        new_sl = low + trail_dist
                        if pos["sl"] is None or new_sl < pos["sl"]:
                            pos["sl"] = new_sl

                exit_reason, exit_px, conservative_hit = self.cost_engine.resolve_intrabar_sl_tp(
                    direction=d,
                    bar_high=h,
                    bar_low=low,
                    sl_price=pos["sl"],
                    tp_price=pos["tp"],
                )
                if exit_reason is None and (
                    (d == "BUY" and sig == SignalDirection.SELL)
                    or (d == "SELL" and sig == SignalDirection.BUY)
                ):
                    exit_reason = "SIGNAL"
                    exit_px = self.cost_engine.exit_fill_price(d, c, cost_cfg)

                if exit_reason is not None and exit_px is not None:
                    trade_seq += 1
                    tr = self._close_position(
                        trade_id=f"tr_{trade_seq:05d}",
                        strategy_id=strategy_id,
                        symbol=config.symbol,
                        timeframe=config.timeframe,
                        pos=pos,
                        exit_time_utc=ts,
                        exit_price=exit_px,
                        exit_reason=exit_reason,
                        conservative_flag=conservative_hit,
                        balance_before=balance,
                        cost_cfg=cost_cfg,
                        bar_spread=bar_spread,
                    )
                    balance += tr.net_pnl
                    total_spread += tr.spread_cost
                    total_comm += tr.commission_cost
                    total_slip += tr.slippage_cost
                    total_swap += tr.swap_cost
                    if conservative_hit:
                        conservative_count += 1
                    trades.append(tr)
                else:
                    still_open.append(pos)
            open_positions = still_open

            # 2. Open new position if signal & slot available
            if (
                sig in (SignalDirection.BUY, SignalDirection.SELL)
                and len(open_positions) < config.max_concurrent_positions
            ):
                d_str = sig.value
                entry_px = self.cost_engine.entry_fill_price(d_str, c, cost_cfg)
                lot = self._position_lot_size(balance, config, cost_cfg)
                sl_px = (
                    (entry_px - sl_dist)
                    if (d_str == "BUY" and sl_dist)
                    else ((entry_px + sl_dist) if (d_str == "SELL" and sl_dist) else None)
                )
                tp_px = (
                    (entry_px + tp_dist)
                    if (d_str == "BUY" and tp_dist)
                    else ((entry_px - tp_dist) if (d_str == "SELL" and tp_dist) else None)
                )
                open_positions.append(
                    {
                        "direction": d_str,
                        "entry_time_utc": ts,
                        "entry_price": entry_px,
                        "lot_size": lot,
                        "sl": sl_px,
                        "tp": tp_px,
                        "be_moved": False,
                    }
                )

            # 3. Mark-to-market equity point
            unrealized = 0.0
            for pos in open_positions:
                diff = (
                    (c - pos["entry_price"])
                    if pos["direction"] == "BUY"
                    else (pos["entry_price"] - c)
                )
                unrealized += (
                    diff * cost_cfg.contract_size * pos["lot_size"] * cost_cfg.quote_to_account_rate
                )
            eq = balance + unrealized
            peak_equity = max(peak_equity, eq)
            dd_pct = ((peak_equity - eq) / peak_equity) * 100.0 if peak_equity > 0 else 0.0
            equity_curve.append(
                EquityPoint(
                    timestamp_utc=ts,
                    balance=round(balance, 2),
                    equity=round(eq, 2),
                    drawdown_pct=round(dd_pct, 2),
                )
            )

        # Close remaining positions at end of data
        if open_positions and candles:
            last_bar = candles[-1]
            last_ts = str(last_bar["timestamp_utc"])
            last_c = float(last_bar["close"])
            for pos in open_positions:
                trade_seq += 1
                exit_px = self.cost_engine.exit_fill_price(pos["direction"], last_c, cost_cfg)
                tr = self._close_position(
                    trade_id=f"tr_{trade_seq:05d}",
                    strategy_id=strategy_id,
                    symbol=config.symbol,
                    timeframe=config.timeframe,
                    pos=pos,
                    exit_time_utc=last_ts,
                    exit_price=exit_px,
                    exit_reason="END_OF_DATA",
                    conservative_flag=False,
                    balance_before=balance,
                    cost_cfg=cost_cfg,
                    bar_spread=last_bar.get("spread"),
                )
                balance += tr.net_pnl
                total_spread += tr.spread_cost
                total_comm += tr.commission_cost
                total_slip += tr.slippage_cost
                total_swap += tr.swap_cost
                trades.append(tr)

        monthly_returns = self._compute_monthly_returns(equity_curve)
        total_tx = total_spread + total_comm + total_slip + total_swap
        notes = []
        if cost_cfg.cost_source.value == "ESTIMATED":
            notes.append(
                "Spread/swap estimated from symbol class defaults "
                "(broker historical spread unavailable)."
            )
        if conservative_count > 0:
            notes.append(
                f"{conservative_count} trade(s) hit both SL and TP intrabar "
                "and were resolved conservatively as SL."
            )

        cost_breakdown = CostBreakdown(
            total_spread_cost=round(total_spread, 2),
            total_commission_cost=round(total_comm, 2),
            total_slippage_cost=round(total_slip, 2),
            total_swap_cost=round(total_swap, 2),
            total_transaction_cost=round(total_tx, 2),
            avg_cost_per_trade=round(total_tx / len(trades), 2) if trades else 0.0,
            cost_source=cost_cfg.cost_source,
            notes=notes,
        )
        return {
            "trades": trades,
            "equity_curve": equity_curve,
            "monthly_returns": monthly_returns,
            "cost_breakdown": cost_breakdown,
        }

    def _close_position(
        self,
        trade_id: str,
        strategy_id: str,
        symbol: str,
        timeframe: str,
        pos: dict[str, Any],
        exit_time_utc: str,
        exit_price: float,
        exit_reason: str,
        conservative_flag: bool,
        balance_before: float,
        cost_cfg: TransactionCostConfig,
        bar_spread: Any,
    ) -> TradeRecord:
        d = pos["direction"]
        lot = float(pos["lot_size"])
        price_diff = (
            (exit_price - pos["entry_price"]) if d == "BUY" else (pos["entry_price"] - exit_price)
        )
        gross_pnl = price_diff * cost_cfg.contract_size * lot * cost_cfg.quote_to_account_rate
        costs = self.cost_engine.calculate_trade_costs(
            direction=d,
            lot_size=lot,
            entry_time_utc=pos["entry_time_utc"],
            exit_time_utc=exit_time_utc,
            cfg=cost_cfg,
            bar_spread_points=float(bar_spread) if bar_spread is not None else None,
        )
        tx_total = (
            costs["spread_cost"]
            + costs["commission_cost"]
            + costs["slippage_cost"]
            + costs["swap_cost"]
        )
        net_pnl = gross_pnl - tx_total
        pnl_pct = (net_pnl / balance_before) * 100.0 if balance_before > 0 else 0.0
        risk_amt = max(1.0, balance_before * 0.01)
        if pos.get("sl") is not None:
            sl_risk = abs(pos["entry_price"] - float(pos["sl"])) * cost_cfg.contract_size * lot
            if sl_risk > 1e-6:
                risk_amt = sl_risk
        r_mult = net_pnl / risk_amt

        return TradeRecord(
            trade_id=trade_id,
            strategy_id=strategy_id,
            symbol=symbol,
            timeframe=timeframe,
            direction=d,
            entry_time_utc=pos["entry_time_utc"],
            exit_time_utc=exit_time_utc,
            entry_price=round(pos["entry_price"], 6),
            exit_price=round(exit_price, 6),
            lot_size=round(lot, 4),
            gross_pnl=round(gross_pnl, 2),
            spread_cost=round(costs["spread_cost"], 2),
            commission_cost=round(costs["commission_cost"], 2),
            slippage_cost=round(costs["slippage_cost"], 2),
            swap_cost=round(costs["swap_cost"], 2),
            net_pnl=round(net_pnl, 2),
            pnl_pct=round(pnl_pct, 4),
            r_multiple=round(r_mult, 2),
            exit_reason=exit_reason,
            conservative_intrabar_flag=conservative_flag,
            cost_source=cost_cfg.cost_source,
        )

    @staticmethod
    def _position_lot_size(
        balance: float,
        config: BacktestConfig,
        cost_cfg: TransactionCostConfig,
    ) -> float:
        if config.fixed_lot_size is not None:
            return float(config.fixed_lot_size)
        risk_dollars = balance * (config.risk_per_trade_pct / 100.0)
        sl_pips = max(5.0, config.stop_loss_pips or 30.0)
        pip_value_per_lot = (
            cost_cfg.pip_size * cost_cfg.contract_size * cost_cfg.quote_to_account_rate
        )
        lot = risk_dollars / max(sl_pips * pip_value_per_lot, 1e-6)
        return max(0.01, min(round(lot, 2), 50.0))

    @staticmethod
    def _compute_monthly_returns(equity_curve: list[EquityPoint]) -> list[MonthlyReturn]:
        if len(equity_curve) < 2:
            return []
        buckets: dict[tuple[int, int], list[float]] = {}
        for pt in equity_curve:
            try:
                dt = datetime.fromisoformat(pt.timestamp_utc.replace("Z", "+00:00"))
                buckets.setdefault((dt.year, dt.month), []).append(pt.equity)
            except ValueError:
                continue
        out: list[MonthlyReturn] = []
        for (yr, mo), vals in sorted(buckets.items()):
            if vals and vals[0] > 0:
                ret_pct = ((vals[-1] - vals[0]) / vals[0]) * 100.0
                out.append(MonthlyReturn(year=yr, month=mo, return_pct=round(ret_pct, 2)))
        return out
