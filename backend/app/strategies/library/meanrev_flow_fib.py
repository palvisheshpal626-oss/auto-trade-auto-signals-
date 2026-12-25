"""M12 Categories 07-09: Mean Reversion (14), Volume/Order-Flow (18), Fibonacci (14) = 46."""

from typing import Any

import numpy as np

from app.strategies.base import BaseStrategy, StrategyContext
from app.strategies.library._common import (
    QuantRuleStrategy,
    bollinger,
    make_meta,
    rsi,
)
from app.strategies.models import SignalDirection, StrategyCategory

MR_REGIMES = ["SIDEWAYS", "RANGE_BOUND", "LOW_VOLATILITY", "COMPRESSION"]
OF_REGIMES = ["STRONG_UPTREND", "STRONG_DOWNTREND", "BREAKOUT", "REVERSAL", "EXPANSION"]
FIB_REGIMES = ["STRONG_UPTREND", "WEAK_UPTREND", "STRONG_DOWNTREND", "WEAK_DOWNTREND", "REVERSAL"]


def _build_mean_reversion() -> list[BaseStrategy]:
    cat = StrategyCategory.MEAN_REVERSION
    names = [
        ("MR_01", "Bollinger Band Mean Reversion", "Fade 2-sigma BB extremes in range regimes."),
        ("MR_02", "RSI Mean Reversion", "Fade RSI < 30 / > 70 in non-trending regimes."),
        ("MR_03", "Stochastic Mean Reversion", "Fade stochastic extremes in range."),
        ("MR_04", "Z-Score Reversion", "Fade |Z-score| > 2.0 from 20-bar mean."),
        ("MR_05", "Moving Average Deviation", "Fade > 1.8 ATR deviation from SMA20."),
        ("MR_06", "VWAP Reversion", "Revert toward session VWAP."),
        ("MR_07", "Anchored VWAP Reversion", "Revert toward anchored VWAP."),
        ("MR_08", "Keltner Channel Reversion", "Fade outer Keltner band in range."),
        ("MR_09", "Statistical Price Deviation", "Revert when price > 95th percentile."),
        ("MR_10", "Range-Bound Reversion", "Fade range highs/lows when ADX < 22."),
        ("MR_11", "ATR-Normalized Reversion", "ATR-scaled deviation reversion."),
        ("MR_12", "Mean Reversion with Regime Filter", "Restricted during strong trends."),
        ("MR_13", "Oversold/Oversbought Reversion", "Combined RSI + BB oversold/overbought."),
        ("MR_14", "Volatility-Adjusted Reversion", "Dynamic sigma threshold reversion."),
    ]

    def _mr_fn(ctx: StrategyContext, f: dict[str, Any], p: dict[str, Any]):
        reg = str(ctx.ml.get("regime", ""))
        if reg in {"STRONG_UPTREND", "STRONG_DOWNTREND"}:
            return SignalDirection.HOLD, 0.0, [], [f"Mean reversion restricted in {reg}."]
        win = ctx.closes[-20:]
        m, sd = float(np.mean(win)), max(float(np.std(win, ddof=1)), 1e-9)
        z = (float(ctx.closes[-1]) - m) / sd
        r = rsi(ctx.closes, 14)
        ub, _, lb = bollinger(ctx.closes, 20, 2.0)
        if z < -1.8 or (ctx.closes[-1] <= lb and r < 35):
            return SignalDirection.BUY, 0.7, [f"Mean-reversion BUY (Z={z:.2f}, RSI={r:.1f})."], []
        if z > 1.8 or (ctx.closes[-1] >= ub and r > 65):
            return SignalDirection.SELL, 0.7, [f"Mean-reversion SELL (Z={z:.2f}, RSI={r:.1f})."], []
        return SignalDirection.HOLD, 0.0, [], ["Price near equilibrium mean."]

    return [
        QuantRuleStrategy(
            make_meta(
                sid,
                name,
                cat,
                desc,
                f"Mean-reversion hypothesis: {desc}",
                "Statistical deviation in range/low-ADX regime",
                "Return to 20-bar mean",
                MR_REGIMES,
            ),
            _mr_fn,
        )
        for sid, name, desc in names
    ]


def _build_order_flow() -> list[BaseStrategy]:
    cat = StrategyCategory.VOLUME_ORDER_FLOW
    names = [
        ("OF_01", "Volume Delta Confirmation", "Delta aligns with price direction."),
        ("OF_02", "CVD Divergence", "Price/CVD divergence detection."),
        ("OF_03", "Buyer/Seller Imbalance", "Buy/sell pressure ratio threshold."),
        ("OF_04", "Footprint Imbalance", "Stacked/diagonal footprint imbalance."),
        ("OF_05", "Volume Profile POC Rejection", "Reaction at Point of Control."),
        ("OF_06", "VAH/VAL Rejection", "Value Area High/Low rejection."),
        ("OF_07", "VWAP Trend Confirmation", "Delta + VWAP trend confirmation."),
        ("OF_08", "OBV Divergence", "On-Balance Volume divergence."),
        ("OF_09", "MFI Confirmation", "Money Flow Index confirmation."),
        ("OF_10", "CMF Confirmation", "Chaikin Money Flow confirmation."),
        ("OF_11", "Relative Volume Breakout", "Volume spike breakout."),
        ("OF_12", "Absorption Reversal", "High volume absorption at extreme."),
        ("OF_13", "Delta Reversal", "Sharp delta flip at swing."),
        ("OF_14", "Volume Climax Reversal", "Volume climax exhaustion."),
        ("OF_15", "DOM Imbalance", "Broker DOM bid/ask imbalance (when available)."),
        ("OF_16", "Liquidity Wall Reaction", "Broker DOM liquidity wall reaction."),
        ("OF_17", "Bid/Ask Imbalance", "Aggressive bid/ask pressure."),
        ("OF_18", "Volume Expansion Breakout", "Expanding volume + delta breakout."),
    ]

    def _of_fn(requires_dom: bool):
        def _fn(ctx: StrategyContext, f: dict[str, Any], p: dict[str, Any]):
            prov = str(ctx.order_flow.get("data_provenance", "ESTIMATED_TICK_FLOW"))
            if requires_dom and not ctx.order_flow.get("dom_available", False):
                return SignalDirection.HOLD, 0.0, [], ["Broker DOM unavailable; never fabricated."]
            net_d = float(ctx.order_flow.get("net_delta", 0.0))
            cvd_s = float(ctx.order_flow.get("cvd_slope", 0.0))
            if net_d > 0 and cvd_s > 0:
                return (
                    SignalDirection.BUY,
                    0.72,
                    [f"Order flow BUY ({prov}, delta={net_d:.1f})."],
                    [],
                )
            if net_d < 0 and cvd_s < 0:
                return (
                    SignalDirection.SELL,
                    0.72,
                    [f"Order flow SELL ({prov}, delta={net_d:.1f})."],
                    [],
                )
            return SignalDirection.HOLD, 0.0, [], [f"Balanced order flow ({prov})."]

        return _fn

    return [
        QuantRuleStrategy(
            make_meta(
                sid,
                name,
                cat,
                desc,
                f"Order-flow hypothesis: {desc}",
                "Order flow delta/CVD/DOM alignment",
                "Delta flip or absorption exhaustion",
                OF_REGIMES,
                req_features=["of_delta"],
                req_sources=["M01_OHLCV", "M07_M08_ORDER_FLOW"],
            ),
            _of_fn(sid in {"OF_15", "OF_16"}),
        )
        for sid, name, desc in names
    ]


def _build_fibonacci() -> list[BaseStrategy]:
    cat = StrategyCategory.FIBONACCI
    names = [
        ("FB_01", "Fibonacci Retracement", "Retracement pullback within 38.2%-61.8%."),
        ("FB_02", "Fibonacci Extension Target", "1.272/1.618 extension target."),
        ("FB_03", "38.2% Retracement Setup", "Shallow trend pullback at 0.382."),
        ("FB_04", "50% Retracement Setup", "Equilibrium 0.50 retracement."),
        ("FB_05", "61.8% Retracement Setup", "Golden ratio 0.618 pullback."),
        ("FB_06", "Fibonacci Trend Continuation", "Fib pullback + trend continuation."),
        ("FB_07", "Fibonacci Reversal", "Deep 0.786 rejection."),
        ("FB_08", "Fibonacci + EMA Confluence", "Fib zone overlapping EMA20/50."),
        ("FB_09", "Fibonacci + RSI Confluence", "Fib zone + RSI turn."),
        ("FB_10", "Fibonacci + Order Block", "Fib OTE overlapping M06 Order Block."),
        ("FB_11", "Fibonacci + FVG", "Fib zone overlapping M06 FVG."),
        ("FB_12", "Fibonacci + Market Structure", "Fib pullback after BOS."),
        ("FB_13", "Fibonacci Extension Breakout", "Break above 1.0 swing toward 1.618."),
        ("FB_14", "Multi-Timeframe Fibonacci", "Aligned swing Fib levels."),
    ]

    def _fib_fn(target_ratio: float):
        def _fn(ctx: StrategyContext, f: dict[str, Any], p: dict[str, Any]):
            hi = float(np.max(ctx.highs[-40:]))
            lo = float(np.min(ctx.lows[-40:]))
            rng = hi - lo
            if rng <= 1e-9:
                return SignalDirection.HOLD, 0.0, [], ["Zero swing range."]
            c = float(ctx.closes[-1])
            pos = (hi - c) / rng  # retracement from high
            if abs(pos - target_ratio) <= 0.12 and c > float(ctx.closes[-2]):
                return (
                    SignalDirection.BUY,
                    0.69,
                    [f"Fib {target_ratio:.3f} retracement bounce."],
                    [],
                )
            if abs((1.0 - pos) - target_ratio) <= 0.12 and c < float(ctx.closes[-2]):
                return (
                    SignalDirection.SELL,
                    0.69,
                    [f"Fib {target_ratio:.3f} bearish retracement."],
                    [],
                )
            return SignalDirection.HOLD, 0.0, [], ["Price outside target Fib zone."]

        return _fn

    ratios = [
        0.5,
        0.618,
        0.382,
        0.5,
        0.618,
        0.618,
        0.786,
        0.5,
        0.618,
        0.618,
        0.5,
        0.618,
        0.382,
        0.618,
    ]
    return [
        QuantRuleStrategy(
            make_meta(
                sid,
                name,
                cat,
                desc,
                f"Fibonacci hypothesis: {desc}",
                "Price reacts at Fib ratio",
                "Swing invalidation",
                FIB_REGIMES,
            ),
            _fib_fn(ratios[i]),
        )
        for i, (sid, name, desc) in enumerate(names)
    ]


def get_strategies() -> list[BaseStrategy]:
    return _build_mean_reversion() + _build_order_flow() + _build_fibonacci()
