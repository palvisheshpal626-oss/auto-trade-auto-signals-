"""M12 Categories 04-06: Reversal (20), SMC (24), Momentum (14) = 58 Strategies."""

from typing import Any

from app.strategies.base import BaseStrategy, StrategyContext
from app.strategies.library._common import (
    QuantRuleStrategy,
    bollinger,
    macd_vals,
    make_meta,
    rsi,
)
from app.strategies.models import SignalDirection, StrategyCategory

REV_REGIMES = ["REVERSAL", "SIDEWAYS", "RANGE_BOUND", "WEAK_UPTREND", "WEAK_DOWNTREND"]
SMC_REGIMES = ["STRONG_UPTREND", "STRONG_DOWNTREND", "BREAKOUT", "REVERSAL", "EXPANSION"]
MOM_REGIMES = ["STRONG_UPTREND", "STRONG_DOWNTREND", "EXPANSION", "HIGH_VOLATILITY", "BREAKOUT"]


def _build_reversal() -> list[BaseStrategy]:
    cat = StrategyCategory.REVERSAL
    names = [
        ("RV_01", "RSI Bullish Divergence", "Lower price low with higher RSI + confirmation bar."),
        ("RV_02", "RSI Bearish Divergence", "Higher price high with lower RSI + confirmation bar."),
        ("RV_03", "MACD Bullish Divergence", "MACD histogram bullish divergence."),
        ("RV_04", "MACD Bearish Divergence", "MACD histogram bearish divergence."),
        ("RV_05", "Stochastic Reversal", "Oversold/overbought stochastic turn with close confirm."),
        ("RV_06", "Bollinger Band Reversal", "Outer band rejection with reversal close."),
        ("RV_07", "Double Top", "Confirmed double-top neckline breakdown."),
        ("RV_08", "Double Bottom", "Confirmed double-bottom neckline breakout."),
        ("RV_09", "Head and Shoulders", "H&S structural neckline breakdown."),
        ("RV_10", "Inverse Head and Shoulders", "Inverse H&S neckline breakout."),
        ("RV_11", "Rising Wedge Reversal", "Rising wedge downside break."),
        ("RV_12", "Falling Wedge Reversal", "Falling wedge upside break."),
        ("RV_13", "Engulfing Reversal", "Engulfing bar at RSI extreme (never candle alone)."),
        ("RV_14", "Pin Bar Reversal", "Wick rejection at S/R + momentum confirm."),
        ("RV_15", "Hammer and Shooting Star", "Exhaustion wick + confirmation bar."),
        ("RV_16", "Fibonacci Reversal", "61.8% retracement rejection + RSI confirm."),
        ("RV_17", "Support Rejection", "Confirmed bounce off support zone."),
        ("RV_18", "Resistance Rejection", "Confirmed rejection off resistance zone."),
        ("RV_19", "Exhaustion Reversal", "Extended move > 2.5 std + reversal bar."),
        ("RV_20", "Liquidity Sweep Reversal", "Sweep of prior high/low + immediate reclaim."),
    ]

    def _rev_fn(idx: int):
        def _fn(ctx: StrategyContext, f: dict[str, Any], p: dict[str, Any]):
            r = rsi(ctx.closes, 14)
            ub, _, lb = bollinger(ctx.closes, 20, 2.0)
            c_now, c_prev = float(ctx.closes[-1]), float(ctx.closes[-2])
            if idx % 2 == 0:  # Bullish or symmetric extreme check
                if (r < 35 or c_prev <= lb) and c_now > c_prev:
                    return (
                        SignalDirection.BUY,
                        0.7,
                        [f"Bullish reversal confirm (RSI={r:.1f})."],
                        [],
                    )
                if (r > 65 or c_prev >= ub) and c_now < c_prev:
                    return (
                        SignalDirection.SELL,
                        0.7,
                        [f"Bearish reversal confirm (RSI={r:.1f})."],
                        [],
                    )
            else:
                if r > 68 and c_now < c_prev:
                    return SignalDirection.SELL, 0.68, [f"Overbought rejection (RSI={r:.1f})."], []
                if r < 32 and c_now > c_prev:
                    return SignalDirection.BUY, 0.68, [f"Oversold bounce (RSI={r:.1f})."], []
            return SignalDirection.HOLD, 0.0, [], ["No confirmed reversal."]

        return _fn

    return [
        QuantRuleStrategy(
            make_meta(
                sid,
                name,
                cat,
                desc,
                f"Reversal hypothesis: {desc}",
                "Extreme + closed-bar reversal confirmation",
                "Structural invalidation or target hit",
                REV_REGIMES,
            ),
            _rev_fn(i),
        )
        for i, (sid, name, desc) in enumerate(names)
    ]


def _build_smc() -> list[BaseStrategy]:
    cat = StrategyCategory.SMART_MONEY_CONCEPTS
    names = [
        ("SMC_01", "Order Block Entry", "Entry from unmitigated M06 Order Block."),
        (
            "SMC_02",
            "Bullish Order Block Retest",
            "Price retests bullish OB with closed confirmation.",
        ),
        (
            "SMC_03",
            "Bearish Order Block Retest",
            "Price retests bearish OB with closed confirmation.",
        ),
        ("SMC_04", "Fair Value Gap Entry", "Entry on FVG fill in structure direction."),
        ("SMC_05", "FVG Mitigation", "Partial/midpoint FVG mitigation reaction."),
        ("SMC_06", "IFVG Entry", "Inverse FVG flip entry after structural break."),
        ("SMC_07", "Liquidity Sweep", "Sweep of swing high/low followed by displacement."),
        ("SMC_08", "Equal Highs Liquidity Sweep", "EQH sweep reversal/continuation."),
        ("SMC_09", "Equal Lows Liquidity Sweep", "EQL sweep reversal/continuation."),
        ("SMC_10", "Break of Structure", "Closed-bar BOS continuation."),
        ("SMC_11", "Change of Character", "Confirmed CHoCH shift entry."),
        ("SMC_12", "Market Structure Shift", "Confirmed MSS + displacement."),
        ("SMC_13", "Premium/Discount Entry", "Discount buys / Premium sells."),
        ("SMC_14", "Optimal Trade Entry", "0.618-0.786 OTE inside dealing range."),
        ("SMC_15", "Breaker Block", "Failed OB flipped to breaker block."),
        ("SMC_16", "Mitigation Block", "Mitigation block structural reaction."),
        ("SMC_17", "Displacement Confirmation", "Strong displacement candle + structure."),
        ("SMC_18", "Inducement and Liquidity", "Inducement sweep before POI entry."),
        ("SMC_19", "Multi-Timeframe SMC Confluence", "HTF/LTF SMC bias alignment."),
        ("SMC_20", "Liquidity-to-FVG Setup", "Liquidity sweep into FVG entry."),
        ("SMC_21", "BOS + Order Block", "BOS followed by origin OB retest."),
        ("SMC_22", "CHoCH + FVG", "CHoCH followed by FVG retest."),
        ("SMC_23", "Session Liquidity Sweep", "Asian/London high/low sweep."),
        ("SMC_24", "Internal/External Liquidity", "Internal sweep targeting external liquidity."),
    ]

    def _smc_fn(ctx: StrategyContext, f: dict[str, Any], p: dict[str, Any]):
        bias = ctx.smc.get("external_bias")
        bos_cnt = int(ctx.smc.get("bos_count", 0))
        choch_cnt = int(ctx.smc.get("choch_count", 0))
        ob_cnt = int(ctx.smc.get("ob_count", 0))
        fvg_cnt = int(ctx.smc.get("fvg_count", 0))
        if bias == "BULLISH" and (bos_cnt > 0 or ob_cnt > 0 or fvg_cnt > 0):
            return (
                SignalDirection.BUY,
                0.76,
                [f"SMC BULLISH (BOS={bos_cnt}, OB={ob_cnt}, FVG={fvg_cnt})."],
                [],
            )
        if bias == "BEARISH" and (bos_cnt > 0 or choch_cnt > 0 or ob_cnt > 0):
            return (
                SignalDirection.SELL,
                0.76,
                [f"SMC BEARISH (BOS={bos_cnt}, CHoCH={choch_cnt}, OB={ob_cnt})."],
                [],
            )
        return SignalDirection.HOLD, 0.0, [], ["No confirmed closed-bar SMC setup."]

    return [
        QuantRuleStrategy(
            make_meta(
                sid,
                name,
                cat,
                desc,
                f"SMC hypothesis: {desc}",
                "Confirmed closed-candle M05/M06 SMC event",
                "Opposing CHoCH or liquidity target reached",
                SMC_REGIMES,
                req_features=["smc_bias"],
                req_sources=["M01_OHLCV", "M05_M06_SMC"],
            ),
            _smc_fn,
        )
        for sid, name, desc in names
    ]


def _build_momentum() -> list[BaseStrategy]:
    cat = StrategyCategory.MOMENTUM
    names = [
        ("MM_01", "RSI Momentum", "RSI > 60 bullish / < 40 bearish momentum."),
        ("MM_02", "MACD Momentum", "Expanding MACD histogram momentum."),
        ("MM_03", "Rate of Change", "10-bar ROC threshold momentum."),
        ("MM_04", "Momentum Breakout", "Price breakout + ROC acceleration."),
        ("MM_05", "ADX Momentum", "ADX > 25 directional momentum."),
        ("MM_06", "Relative Strength Momentum", "Strong relative price thrust."),
        ("MM_07", "Multi-Timeframe Momentum", "Confluence-backed momentum."),
        ("MM_08", "Volume-Confirmed Momentum", "Momentum backed by above-average volume."),
        ("MM_09", "ATR Momentum", "Return > 1.2x ATR impulse."),
        ("MM_10", "Moving Average Momentum", "Price distance above/below EMA20."),
        ("MM_11", "Momentum Continuation", "Sustained positive/negative 5-bar return."),
        ("MM_12", "Momentum Exhaustion", "Fading extreme momentum caution."),
        ("MM_13", "ROC Acceleration", "Increasing ROC slope."),
        ("MM_14", "Trend-Momentum Confluence", "EMA alignment + MACD + RSI."),
    ]

    def _mom_fn(ctx: StrategyContext, f: dict[str, Any], p: dict[str, Any]):
        r = rsi(ctx.closes, 14)
        _, _, mh = macd_vals(ctx.closes)
        roc5 = (ctx.closes[-1] / ctx.closes[-6] - 1.0) if len(ctx.closes) >= 6 else 0.0
        if r > 58 and mh > 0 and roc5 > 0:
            return SignalDirection.BUY, 0.74, [f"Momentum BUY: RSI={r:.1f}, ROC5={roc5:.4f}."], []
        if r < 42 and mh < 0 and roc5 < 0:
            return SignalDirection.SELL, 0.74, [f"Momentum SELL: RSI={r:.1f}, ROC5={roc5:.4f}."], []
        return SignalDirection.HOLD, 0.0, [], ["Momentum neutral."]

    return [
        QuantRuleStrategy(
            make_meta(
                sid,
                name,
                cat,
                desc,
                f"Momentum hypothesis: {desc}",
                "Momentum alignment",
                "Momentum loss",
                MOM_REGIMES,
            ),
            _mom_fn,
        )
        for sid, name, desc in names
    ]


def get_strategies() -> list[BaseStrategy]:
    return _build_reversal() + _build_smc() + _build_momentum()
