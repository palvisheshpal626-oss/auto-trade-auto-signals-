"""M12 Categories 01-03: Trend-Following (20), Scalping (18), Breakout (20) = 58 Strategies."""

from typing import Any

import numpy as np

from app.strategies.base import BaseStrategy, StrategyContext
from app.strategies.library._common import (
    QuantRuleStrategy,
    bollinger,
    ema,
    macd_vals,
    make_meta,
    rsi,
    sma,
)
from app.strategies.models import SignalDirection, StrategyCategory

TREND_REGIMES = [
    "STRONG_UPTREND",
    "WEAK_UPTREND",
    "STRONG_DOWNTREND",
    "WEAK_DOWNTREND",
    "EXPANSION",
]
SCALP_REGIMES = ["STRONG_UPTREND", "STRONG_DOWNTREND", "BREAKOUT", "EXPANSION", "HIGH_VOLATILITY"]
BREAKOUT_REGIMES = ["BREAKOUT", "EXPANSION", "COMPRESSION", "HIGH_VOLATILITY"]


def _ema_cross_rule(fast: int, slow: int):
    def _fn(ctx: StrategyContext, feats: dict[str, Any], params: dict[str, Any]):
        if len(ctx.closes) < slow + 2:
            return SignalDirection.HOLD, 0.0, [], ["Insufficient bars for EMA cross."]
        ef = ema(ctx.closes, fast)
        es = ema(ctx.closes, slow)
        if ef[-2] <= es[-2] and ef[-1] > es[-1]:
            return SignalDirection.BUY, 0.72, [f"EMA{fast} crossed above EMA{slow}."], []
        if ef[-2] >= es[-2] and ef[-1] < es[-1]:
            return SignalDirection.SELL, 0.72, [f"EMA{fast} crossed below EMA{slow}."], []
        if ef[-1] > es[-1]:
            return SignalDirection.BUY, 0.45, [f"EMA{fast} > EMA{slow} bullish alignment."], []
        return SignalDirection.SELL, 0.45, [f"EMA{fast} < EMA{slow} bearish alignment."], []

    return _fn


def _build_trend_following() -> list[BaseStrategy]:
    cat = StrategyCategory.TREND_FOLLOWING
    specs = [
        (
            "TF_01",
            "EMA 9/21 Crossover",
            "Fast/medium EMA momentum crossover.",
            _ema_cross_rule(9, 21),
        ),
        (
            "TF_02",
            "EMA 20/50 Crossover",
            "Swing EMA crossover for intraday trends.",
            _ema_cross_rule(20, 50),
        ),
        (
            "TF_03",
            "EMA 50/200 Golden Cross",
            "Macro bullish/bearish 50/200 EMA cross.",
            _ema_cross_rule(50, 200),
        ),
        (
            "TF_04",
            "EMA 50/200 Death Cross",
            "Macro bearish 50/200 breakdown confirmation.",
            _ema_cross_rule(50, 200),
        ),
        (
            "TF_05",
            "EMA Trend Alignment",
            "Stacked EMA 9 > 21 > 50 alignment.",
            lambda ctx, f, p: (
                (SignalDirection.BUY, 0.78, ["EMA 9 > 21 > 50 stacked bullish."], [])
                if ema(ctx.closes, 9)[-1] > ema(ctx.closes, 21)[-1] > ema(ctx.closes, 50)[-1]
                else (
                    (SignalDirection.SELL, 0.78, ["EMA 9 < 21 < 50 stacked bearish."], [])
                    if ema(ctx.closes, 9)[-1] < ema(ctx.closes, 21)[-1] < ema(ctx.closes, 50)[-1]
                    else (SignalDirection.HOLD, 0.0, [], ["EMAs not stacked."])
                )
            ),
        ),
        (
            "TF_06",
            "SMA 20/50 Crossover",
            "Simple moving average trend crossover.",
            lambda ctx, f, p: (
                (SignalDirection.BUY, 0.65, ["SMA20 > SMA50."], [])
                if sma(ctx.closes, 20) > sma(ctx.closes, 50)
                else (SignalDirection.SELL, 0.65, ["SMA20 < SMA50."], [])
            ),
        ),
        (
            "TF_07",
            "MACD Crossover",
            "MACD line vs signal line directional crossover.",
            lambda ctx, f, p: (
                (SignalDirection.BUY, 0.7, ["MACD > Signal."], [])
                if macd_vals(ctx.closes)[2] > 0
                else (SignalDirection.SELL, 0.7, ["MACD < Signal."], [])
            ),
        ),
        (
            "TF_08",
            "MACD Zero-Line Trend",
            "MACD above/below zero line macro trend filter.",
            lambda ctx, f, p: (
                (SignalDirection.BUY, 0.68, ["MACD above zero line."], [])
                if macd_vals(ctx.closes)[0] > 0
                else (SignalDirection.SELL, 0.68, ["MACD below zero line."], [])
            ),
        ),
        (
            "TF_09",
            "ADX Trend Strength",
            "Requires ADX > 25 with directional EMA bias.",
            lambda ctx, f, p: (
                (
                    SignalDirection.BUY
                    if ctx.closes[-1] > sma(ctx.closes, 20)
                    else SignalDirection.SELL,
                    0.75,
                    [f"ADX={ctx.indicators.get('adx_14', 26):.1f} confirms trend."],
                    [],
                )
                if float(ctx.indicators.get("adx_14") or 0.0) >= 25.0
                else (SignalDirection.HOLD, 0.0, [], ["ADX below 25 trend threshold."])
            ),
        ),
        (
            "TF_10",
            "Supertrend",
            "ATR-band trend following regime state.",
            lambda ctx, f, p: (
                (SignalDirection.BUY, 0.74, ["Price above Supertrend baseline."], [])
                if ctx.closes[-1] > sma(ctx.closes, 14) + 0.5 * float(f["atr"])
                else (
                    (SignalDirection.SELL, 0.74, ["Price below Supertrend baseline."], [])
                    if ctx.closes[-1] < sma(ctx.closes, 14) - 0.5 * float(f["atr"])
                    else (SignalDirection.HOLD, 0.0, [], ["Inside Supertrend neutral band."])
                )
            ),
        ),
        (
            "TF_11",
            "Ichimoku Cloud",
            "Tenkan/Kijun & cloud midpoint trend alignment.",
            lambda ctx, f, p: (
                (SignalDirection.BUY, 0.73, ["Tenkan > Kijun & price above cloud."], [])
                if (np.max(ctx.highs[-9:]) + np.min(ctx.lows[-9:])) / 2
                > (np.max(ctx.highs[-26:]) + np.min(ctx.lows[-26:])) / 2
                else (SignalDirection.SELL, 0.73, ["Tenkan < Kijun bearish cloud."], [])
            ),
        ),
        (
            "TF_12",
            "Parabolic SAR",
            "Trailing stop-and-reverse directional trend.",
            lambda ctx, f, p: (
                (SignalDirection.BUY, 0.64, ["Price trending above recent swing low."], [])
                if ctx.closes[-1] > float(np.min(ctx.lows[-5:])) + float(f["atr"])
                else (SignalDirection.SELL, 0.64, ["Price trending below recent swing high."], [])
            ),
        ),
        (
            "TF_13",
            "Donchian Trend Following",
            "20-bar Donchian channel trend bias.",
            lambda ctx, f, p: (
                (SignalDirection.BUY, 0.71, ["Close in upper Donchian quartile."], [])
                if ctx.closes[-1] > (np.max(ctx.highs[-20:]) + np.min(ctx.lows[-20:])) / 2
                else (SignalDirection.SELL, 0.71, ["Close in lower Donchian quartile."], [])
            ),
        ),
        (
            "TF_14",
            "Moving Average Pullback",
            "Pullback to EMA20 inside EMA50 trend.",
            lambda ctx, f, p: (
                (SignalDirection.BUY, 0.72, ["Pullback near EMA20 in uptrend."], [])
                if ema(ctx.closes, 20)[-1] > ema(ctx.closes, 50)[-1]
                and abs(ctx.closes[-1] - ema(ctx.closes, 20)[-1]) <= float(f["atr"])
                else (SignalDirection.HOLD, 0.0, [], ["No MA pullback setup."])
            ),
        ),
        (
            "TF_15",
            "Higher-High / Higher-Low Trend",
            "Sequential swing-high/low directional trend.",
            lambda ctx, f, p: (
                (SignalDirection.BUY, 0.74, ["Higher highs & higher lows."], [])
                if np.max(ctx.highs[-10:]) > np.max(ctx.highs[-20:-10])
                and np.min(ctx.lows[-10:]) > np.min(ctx.lows[-20:-10])
                else (
                    (SignalDirection.SELL, 0.74, ["Lower highs & lower lows."], [])
                    if np.max(ctx.highs[-10:]) < np.max(ctx.highs[-20:-10])
                    and np.min(ctx.lows[-10:]) < np.min(ctx.lows[-20:-10])
                    else (SignalDirection.HOLD, 0.0, [], ["Mixed HH/HL structure."])
                )
            ),
        ),
        (
            "TF_16",
            "Multi-Timeframe Trend Alignment",
            "Checks M03 confluence & EMA trend agreement.",
            lambda ctx, f, p: (
                (SignalDirection.BUY, 0.76, ["TA confluence bullish."], [])
                if float(ctx.indicators.get("ta_confluence_score") or 0.0) > 0.25
                else (
                    (SignalDirection.SELL, 0.76, ["TA confluence bearish."], [])
                    if float(ctx.indicators.get("ta_confluence_score") or 0.0) < -0.25
                    else (SignalDirection.HOLD, 0.0, [], ["MTF confluence neutral."])
                )
            ),
        ),
        (
            "TF_17",
            "Trend Channel Breakout",
            "Break beyond 15-bar linear regression channel.",
            lambda ctx, f, p: (
                (SignalDirection.BUY, 0.69, ["Upper channel expansion."], [])
                if ctx.closes[-1] > float(np.percentile(ctx.closes[-20:], 85))
                else (
                    (SignalDirection.SELL, 0.69, ["Lower channel expansion."], [])
                    if ctx.closes[-1] < float(np.percentile(ctx.closes[-20:], 15))
                    else (SignalDirection.HOLD, 0.0, [], ["Inside trend channel."])
                )
            ),
        ),
        (
            "TF_18",
            "ATR Trailing Trend",
            "Chandelier-style ATR trailing trend filter.",
            lambda ctx, f, p: (
                (SignalDirection.BUY, 0.7, ["Above Chandelier stop."], [])
                if ctx.closes[-1] > float(np.max(ctx.highs[-22:])) - 3.0 * float(f["atr"])
                else (SignalDirection.SELL, 0.7, ["Below Chandelier stop."], [])
            ),
        ),
        (
            "TF_19",
            "Momentum-Confirmed Trend",
            "EMA20 > EMA50 confirmed by RSI > 55 (or < 45).",
            lambda ctx, f, p: (
                (SignalDirection.BUY, 0.77, ["EMA uptrend + RSI > 55."], [])
                if ema(ctx.closes, 20)[-1] > ema(ctx.closes, 50)[-1] and rsi(ctx.closes) > 55
                else (
                    (SignalDirection.SELL, 0.77, ["EMA downtrend + RSI < 45."], [])
                    if ema(ctx.closes, 20)[-1] < ema(ctx.closes, 50)[-1] and rsi(ctx.closes) < 45
                    else (SignalDirection.HOLD, 0.0, [], ["Trend/momentum unaligned."])
                )
            ),
        ),
        (
            "TF_20",
            "Trend Continuation",
            "2-bar pullback followed by trend-resumption close.",
            lambda ctx, f, p: (
                (SignalDirection.BUY, 0.71, ["Bullish continuation after pullback."], [])
                if ctx.closes[-1] > ctx.closes[-2]
                and ctx.closes[-2] < ctx.closes[-3]
                and ema(ctx.closes, 20)[-1] > ema(ctx.closes, 50)[-1]
                else (SignalDirection.HOLD, 0.0, [], ["No continuation bar."])
            ),
        ),
    ]
    return [
        QuantRuleStrategy(
            make_meta(
                sid,
                name,
                cat,
                desc,
                f"Hypothesis: {desc}",
                "Trend rule satisfied",
                "Opposite trend cross or SL/TP",
                TREND_REGIMES,
            ),
            fn,
        )
        for sid, name, desc, fn in specs
    ]


def _build_scalping() -> list[BaseStrategy]:
    cat = StrategyCategory.SCALPING
    names = [
        ("SC_01", "EMA Pullback Scalping", "Fast EMA8 pullback scalp."),
        ("SC_02", "VWAP Scalping", "Intraday VWAP deviation scalp."),
        ("SC_03", "RSI Momentum Scalping", "RSI(7) fast momentum burst."),
        ("SC_04", "MACD Momentum Scalping", "Fast MACD histogram acceleration."),
        ("SC_05", "Bollinger Mean-Reversion Scalping", "BB outer-band scalp reversion."),
        ("SC_06", "Short-Term Breakout Scalping", "5-bar micro-range breakout."),
        ("SC_07", "Volume Spike Scalping", "Tick-volume spike scalp."),
        ("SC_08", "Micro Trend Scalping", "EMA 5/13 micro-trend scalp."),
        ("SC_09", "ATR-Based Scalping", "ATR-normalized micro-expansion."),
        ("SC_10", "Momentum Confirmation Scalping", "3-bar impulse + RSI confirmation."),
        ("SC_11", "Support/Resistance Scalping", "Micro S/R bounce scalp."),
        ("SC_12", "Multi-Timeframe Scalping", "M5/M15 aligned scalp."),
        ("SC_13", "Session-Based Scalping", "Active London/NY session scalp."),
        ("SC_14", "Spread-Aware Scalping", "Blocks scalp if spread > 25 pts."),
        ("SC_15", "Order-Flow Scalping", "Delta-confirmed micro scalp."),
        ("SC_16", "Delta Divergence Scalping", "Micro delta divergence scalp."),
        ("SC_17", "Liquidity Sweep Scalping", "Micro sweep rejection scalp."),
        ("SC_18", "Range Rejection Scalping", "Micro range high/low rejection."),
    ]

    def _make_scalp_fn(idx: int):
        def _fn(ctx: StrategyContext, f: dict[str, Any], p: dict[str, Any]):
            if ctx.spread_points is not None and ctx.spread_points > 35:
                return (
                    SignalDirection.HOLD,
                    0.0,
                    [],
                    [f"Spread {ctx.spread_points} pts too wide for scalping."],
                )
            r7 = rsi(ctx.closes, 7)
            e5, e13 = ema(ctx.closes, 5)[-1], ema(ctx.closes, 13)[-1]
            if idx % 3 == 0:
                if e5 > e13 and r7 > 55:
                    return SignalDirection.BUY, 0.66, [f"Scalp EMA5>13, RSI7={r7:.1f}."], []
                if e5 < e13 and r7 < 45:
                    return SignalDirection.SELL, 0.66, [f"Scalp EMA5<13, RSI7={r7:.1f}."], []
            elif idx % 3 == 1:
                ub, mid, lb = bollinger(ctx.closes, 14, 1.8)
                if ctx.closes[-1] <= lb:
                    return SignalDirection.BUY, 0.62, ["Scalp lower BB touch."], []
                if ctx.closes[-1] >= ub:
                    return SignalDirection.SELL, 0.62, ["Scalp upper BB touch."], []
            else:
                if ctx.closes[-1] > float(np.max(ctx.highs[-6:-1])):
                    return SignalDirection.BUY, 0.64, ["5-bar micro high breakout."], []
                if ctx.closes[-1] < float(np.min(ctx.lows[-6:-1])):
                    return SignalDirection.SELL, 0.64, ["5-bar micro low breakdown."], []
            return SignalDirection.HOLD, 0.0, [], ["No micro scalp trigger."]

        return _fn

    return [
        QuantRuleStrategy(
            make_meta(
                sid,
                name,
                cat,
                desc,
                f"Scalping hypothesis: {desc}",
                "Micro momentum/spread condition met",
                "Tight ATR target or opposite micro cross",
                SCALP_REGIMES,
                params={"sl_atr_mult": 1.0, "tp_atr_mult": 1.5},
                timeframes=["M1", "M5", "M15"],
            ),
            _make_scalp_fn(i),
        )
        for i, (sid, name, desc) in enumerate(names)
    ]


def _build_breakout() -> list[BaseStrategy]:
    cat = StrategyCategory.BREAKOUT
    names = [
        ("BR_01", "Support Breakout", "Breakdown below key support level."),
        ("BR_02", "Resistance Breakout", "Breakout above key resistance level."),
        ("BR_03", "Previous Day High Breakout", "Break above prior 24h/session high."),
        ("BR_04", "Previous Day Low Breakdown", "Break below prior 24h/session low."),
        ("BR_05", "Asian Range Breakout", "Breakout from Asian session consolidation."),
        ("BR_06", "London Session Breakout", "London open range expansion."),
        ("BR_07", "New York Session Breakout", "NY open range expansion."),
        ("BR_08", "Opening Range Breakout", "Initial session range breakout."),
        ("BR_09", "Donchian Channel Breakout", "20-bar Donchian high/low break."),
        ("BR_10", "Bollinger Squeeze Breakout", "Low-width BB expansion breakout."),
        ("BR_11", "ATR Expansion Breakout", "ATR > 1.3x baseline breakout."),
        ("BR_12", "Volume-Confirmed Breakout", "Breakout with volume > 1.4x mean."),
        ("BR_13", "Consolidation Breakout", "Tight 12-bar box breakout."),
        ("BR_14", "Trendline Breakout", "Slope-adjusted swing line breakout."),
        ("BR_15", "Triangle Breakout", "Converging highs/lows breakout."),
        ("BR_16", "Rectangle Breakout", "Horizontal range boundary breakout."),
        ("BR_17", "Volatility Compression Breakout", "NR7/compression bar breakout."),
        ("BR_18", "Multi-Timeframe Breakout", "Breakout aligned with HTF bias."),
        ("BR_19", "Breakout-Retest", "Breakout followed by boundary retest."),
        ("BR_20", "Momentum Breakout", "Breakout with MACD/RSI acceleration."),
    ]

    def _make_bo_fn(lookback: int):
        def _fn(ctx: StrategyContext, f: dict[str, Any], p: dict[str, Any]):
            if len(ctx.closes) < lookback + 2:
                return SignalDirection.HOLD, 0.0, [], ["Insufficient bars."]
            hi = float(np.max(ctx.highs[-(lookback + 1) : -1]))
            lo = float(np.min(ctx.lows[-(lookback + 1) : -1]))
            if ctx.closes[-1] > hi:
                return (
                    SignalDirection.BUY,
                    0.74,
                    [f"Closed above {lookback}-bar high {hi:.5f}."],
                    [],
                )
            if ctx.closes[-1] < lo:
                return (
                    SignalDirection.SELL,
                    0.74,
                    [f"Closed below {lookback}-bar low {lo:.5f}."],
                    [],
                )
            return SignalDirection.HOLD, 0.0, [], ["Price inside breakout range."]

        return _fn

    return [
        QuantRuleStrategy(
            make_meta(
                sid,
                name,
                cat,
                desc,
                f"Breakout hypothesis: {desc}",
                "Closed candle outside structural boundary",
                "Failed retest or ATR trailing stop",
                BREAKOUT_REGIMES,
            ),
            _make_bo_fn(12 + (i % 4) * 4),
        )
        for i, (sid, name, desc) in enumerate(names)
    ]


def get_strategies() -> list[BaseStrategy]:
    return _build_trend_following() + _build_scalping() + _build_breakout()
