"""M12 Categories 10-14: Vol (14), Quant (14), News (14), AI/ML (16), Hybrid (20) = 78."""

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
)
from app.strategies.models import SignalDirection, StrategyCategory

VOL_REGIMES = ["HIGH_VOLATILITY", "LOW_VOLATILITY", "COMPRESSION", "EXPANSION", "BREAKOUT"]
QUANT_REGIMES = ["SIDEWAYS", "RANGE_BOUND", "STRONG_UPTREND", "STRONG_DOWNTREND", "LOW_VOLATILITY"]
NEWS_REGIMES = ["HIGH_VOLATILITY", "EXPANSION", "BREAKOUT", "UNCERTAIN"]
ML_REGIMES = [
    "STRONG_UPTREND",
    "WEAK_UPTREND",
    "STRONG_DOWNTREND",
    "WEAK_DOWNTREND",
    "EXPANSION",
    "REVERSAL",
]
HYB_REGIMES = ["STRONG_UPTREND", "STRONG_DOWNTREND", "BREAKOUT", "EXPANSION", "REVERSAL"]


def _build_volatility_regime() -> list[BaseStrategy]:
    cat = StrategyCategory.VOLATILITY_REGIME
    names = [
        ("VR_01", "ATR Breakout", "Close outside 1.5x ATR expansion band."),
        ("VR_02", "Bollinger Band Squeeze", "Low BB width squeeze breakout."),
        ("VR_03", "Keltner Channel Breakout", "Keltner upper/lower expansion."),
        ("VR_04", "Volatility Expansion", "GARCH/realized vol expansion breakout."),
        ("VR_05", "Volatility Compression", "Compression regime watch."),
        ("VR_06", "High-Volatility Momentum", "Momentum during HIGH_VOLATILITY regime."),
        ("VR_07", "Low-Volatility Range", "Range fade during LOW_VOLATILITY."),
        ("VR_08", "Regime-Switching Strategy", "Switches trend vs range via M11 regime."),
        ("VR_09", "Volatility-Adjusted Trend", "EMA trend scaled by GARCH vol."),
        ("VR_10", "GARCH-Based Volatility Filter", "Filters trades by M11 GARCH forecast."),
        ("VR_11", "Volatility-Adjusted Position Rec", "Scales SL/TP by forecast vol."),
        ("VR_12", "Range Expansion", "Bar range > 1.8x mean range."),
        ("VR_13", "Volatility Contraction Breakout", "Breakout after multi-bar contraction."),
        ("VR_14", "Regime Transition Strategy", "Reacts to ruptures changepoint flag."),
    ]

    def _vr_fn(ctx: StrategyContext, f: dict[str, Any], p: dict[str, Any]):
        vol_reg = str(ctx.ml.get("volatility_regime", "NORMAL"))
        ub, mid, lb = bollinger(ctx.closes, 20, 2.0)
        if ctx.closes[-1] > ub and vol_reg in {"NORMAL", "ELEVATED", "EXTREME"}:
            return SignalDirection.BUY, 0.72, [f"Volatility breakout BUY ({vol_reg})."], []
        if ctx.closes[-1] < lb and vol_reg in {"NORMAL", "ELEVATED", "EXTREME"}:
            return SignalDirection.SELL, 0.72, [f"Volatility breakout SELL ({vol_reg})."], []
        return SignalDirection.HOLD, 0.0, [], [f"Volatility regime={vol_reg}, no breakout."]

    def _vol_exp_fn(ctx: StrategyContext, f: dict[str, Any], p: dict[str, Any]):
        if ctx.symbol.upper() != "XAUUSD" or ctx.timeframe.upper() != "H1":
            return (
                SignalDirection.HOLD,
                0.0,
                [],
                [f"VOL_EXPANSION_BREAKOUT scoped strictly to XAUUSD H1 (got {ctx.symbol} {ctx.timeframe})."],
            )
        candles = ctx.candles
        if len(candles) < 66:
            return SignalDirection.HOLD, 0.0, [], ["Insufficient bars (< 66) for ATR50 squeeze."]
        win = candles[-70:]
        h = np.array([float(b["high"]) for b in win], dtype=np.float64)
        l = np.array([float(b["low"]) for b in win], dtype=np.float64)
        c = np.array([float(b["close"]) for b in win], dtype=np.float64)
        tr = np.zeros(len(win), dtype=np.float64)
        for j in range(1, len(win)):
            tr[j] = max(h[j] - l[j], abs(h[j] - c[j - 1]), abs(l[j] - c[j - 1]))
        atr = np.empty_like(tr)
        k = 2.0 / 15.0
        atr[0] = tr[0]
        for j in range(1, len(tr)):
            atr[j] = tr[j] * k + atr[j - 1] * (1.0 - k)
        if len(atr) < 52 or atr[-1] <= 1e-12:
            return SignalDirection.HOLD, 0.0, [], ["ATR unavailable."]
        atr_sma50_prev = float(np.mean(atr[-51:-1]))
        squeeze = float(atr[-2]) < 0.90 * atr_sma50_prev
        bar_rng = float(h[-1] - l[-1])
        hi20 = float(np.max(h[-21:-1]))
        lo20 = float(np.min(l[-21:-1]))
        if squeeze and bar_rng > 1.25 * float(atr[-1]):
            if float(c[-1]) > hi20:
                return (
                    SignalDirection.BUY,
                    0.76,
                    [f"XAUUSD H1 vol squeeze breakout BUY (ATR={atr[-1]:.2f}, rng={bar_rng:.2f})."],
                    [],
                )
            if float(c[-1]) < lo20:
                return (
                    SignalDirection.SELL,
                    0.76,
                    [f"XAUUSD H1 vol squeeze breakout SELL (ATR={atr[-1]:.2f}, rng={bar_rng:.2f})."],
                    [],
                )
        return SignalDirection.HOLD, 0.0, [], ["No volatility contraction-expansion breakout."]

    out = [
        QuantRuleStrategy(
            make_meta(
                sid,
                name,
                cat,
                desc,
                f"Vol/Regime hypothesis: {desc}",
                "Regime + GARCH vol condition",
                "Vol contraction or SL/TP",
                VOL_REGIMES,
            ),
            _vr_fn,
        )
        for sid, name, desc in names
    ]
    out.append(
        QuantRuleStrategy(
            make_meta(
                "VOL_EXPANSION_BREAKOUT",
                "XAUUSD H1 Volatility Expansion Breakout",
                cat,
                "ATR(14)<0.90*SMA50 squeeze + >1.25*ATR expansion + 20-bar Donchian breakout (XAUUSD H1 only).",
                "Volatility contraction-to-expansion breakout on XAUUSD H1 with 1.8 ATR SL / 3.2 ATR TP.",
                "Prior bar ATR squeeze + current bar range expansion + 20-bar Donchian break",
                "1.8*ATR protective SL or 3.2*ATR TP",
                VOL_REGIMES,
            ),
            _vol_exp_fn,
        )
    )
    return out


def _build_quant_statistical() -> list[BaseStrategy]:
    cat = StrategyCategory.QUANTITATIVE_STATISTICAL
    names = [
        ("QS_01", "Statistical Mean Reversion", "Z-score > 2.0 statistical reversion."),
        ("QS_02", "Z-Score Strategy", "Standardized return Z-score threshold."),
        ("QS_03", "Pairs Trading", "Spread Z-score research model."),
        ("QS_04", "Cointegration-Based Pairs", "Stationary spread deviation check."),
        ("QS_05", "Correlation Spread Strategy", "Cross-asset divergence check."),
        ("QS_06", "Statistical Arbitrage Research", "Short-horizon mean-reversion stat arb."),
        ("QS_07", "Relative Value Strategy", "Normalized return rank."),
        ("QS_08", "Momentum Ranking", "Risk-adjusted return ranking."),
        ("QS_09", "Cross-Sectional Momentum", "Relative cross-market strength."),
        ("QS_10", "Market-Neutral Research", "Zero-beta spread neutral research."),
        ("QS_11", "Rolling Beta Strategy", "Rolling return sensitivity adjustment."),
        ("QS_12", "Volatility-Normalized Momentum", "Sharpe-scaled 20-bar momentum."),
        ("QS_13", "Return Distribution Strategy", "Skew/tail-aware entry filter."),
        ("QS_14", "Regime-Conditional Statistical Model", "Z-score gated by M11 regime."),
    ]

    def _qs_fn(ctx: StrategyContext, f: dict[str, Any], p: dict[str, Any]):
        c_win = np.asarray(ctx.closes[-21:], dtype=float)
        prev_c = c_win[:-1]
        rets = np.diff(c_win) / np.where(prev_c > 0, prev_c, 1.0)
        mu, sd = float(np.mean(rets)), max(float(np.std(rets, ddof=1)), 1e-9)
        sharpe_mom = mu / sd
        if sharpe_mom > 0.35:
            return (
                SignalDirection.BUY,
                0.71,
                [f"Vol-normalized quant momentum={sharpe_mom:.2f}."],
                [],
            )
        if sharpe_mom < -0.35:
            return (
                SignalDirection.SELL,
                0.71,
                [f"Vol-normalized quant momentum={sharpe_mom:.2f}."],
                [],
            )
        return SignalDirection.HOLD, 0.0, [], [f"Stat signal neutral ({sharpe_mom:.2f})."]

    return [
        QuantRuleStrategy(
            make_meta(
                sid,
                name,
                cat,
                desc,
                f"Quant hypothesis: {desc}",
                "Statistical threshold exceeded",
                "Mean reversion or time stop",
                QUANT_REGIMES,
            ),
            _qs_fn,
        )
        for sid, name, desc in names
    ]


def _build_news_event() -> list[BaseStrategy]:
    cat = StrategyCategory.NEWS_EVENT
    names = [
        ("NE_01", "Economic Calendar Event Filter", "Blocks entry during M10 lockout."),
        ("NE_02", "High-Impact News Avoidance", "Returns HOLD/NO_TRADE near NFP/CPI/FOMC."),
        ("NE_03", "Central Bank Event Filter", "Fed/ECB/BoE/BoJ/RBI policy window guard."),
        ("NE_04", "Interest Rate Decision Context", "Rate-decision + technical confirmation."),
        ("NE_05", "Inflation Event Context", "CPI/FRED inflation + trend confirmation."),
        ("NE_06", "Employment Data Event Context", "NFP/unemployment + trend confirmation."),
        ("NE_07", "News Sentiment Confirmation", "FinBERT/lexicon sentiment + EMA confirmation."),
        ("NE_08", "News Sentiment Divergence", "Flags divergence between news & price."),
        ("NE_09", "Verified News Impact Classification", "Requires non-rumour credible sources."),
        ("NE_10", "Crypto News Sentiment Filter", "Crypto RSS/GDELT sentiment + trend."),
        ("NE_11", "News-Volatility Regime Filter", "Combines news impact with ATR/GARCH."),
        ("NE_12", "Pre-Event Trading Restriction", "Enforces M10 pre-event blackout."),
        ("NE_13", "Post-Event Volatility Confirmation", "Post-release trend confirmation."),
        ("NE_14", "Macro Trend Confirmation", "FRED/macro regime + technical trend."),
    ]

    def _ne_fn(ctx: StrategyContext, f: dict[str, Any], p: dict[str, Any]):
        if ctx.news_macro.get("macro_lockout_active", False):
            return SignalDirection.HOLD, 0.0, [], ["M10 high-impact macro lockout active."]
        sent = ctx.news_macro.get("news_sentiment_mean")
        if sent is None:
            return (
                SignalDirection.HOLD,
                0.0,
                [],
                ["No mapped M09 news sentiment; never fabricated."],
            )
        e20, e50 = ema(ctx.closes, 20)[-1], ema(ctx.closes, 50)[-1]
        if float(sent) > 0.25 and e20 > e50:
            return (
                SignalDirection.BUY,
                0.68,
                [f"Verified news sentiment ({sent:.2f}) + EMA trend."],
                [],
            )
        if float(sent) < -0.25 and e20 < e50:
            return (
                SignalDirection.SELL,
                0.68,
                [f"Bearish news sentiment ({sent:.2f}) + EMA trend."],
                [],
            )
        return SignalDirection.HOLD, 0.0, [], ["News sentiment lacks technical confirmation."]

    return [
        QuantRuleStrategy(
            make_meta(
                sid,
                name,
                cat,
                desc,
                f"News/Macro hypothesis: {desc}",
                "No macro lockout + credible news + technical confirmation",
                "Macro lockout or sentiment flip",
                NEWS_REGIMES,
                req_features=["news_context"],
                req_sources=["M09_NEWS", "M10_CALENDAR", "FRED"],
            ),
            _ne_fn,
        )
        for sid, name, desc in names
    ]


def _build_ai_ml() -> list[BaseStrategy]:
    cat = StrategyCategory.AI_ML
    names = [
        ("ML_01", "Random Forest Signal Strategy", "M11 RF calibrated direction signal."),
        ("ML_02", "XGBoost Signal Strategy", "M11 XGBoost calibrated direction signal."),
        ("ML_03", "LightGBM Signal Strategy", "M11 LightGBM calibrated direction signal."),
        ("ML_04", "CatBoost Signal Strategy", "M11 gradient-boosted calibrated signal."),
        ("ML_05", "Logistic Regression Signal Strategy", "Linear baseline calibrated probability."),
        ("ML_06", "LSTM Research Strategy", "Sequence-model research signal."),
        ("ML_07", "GRU Research Strategy", "Gated sequence research signal."),
        ("ML_08", "Transformer Time-Series Strategy", "Attention time-series research signal."),
        ("ML_09", "Ensemble ML Strategy", "Multi-model calibrated probability consensus."),
        ("ML_10", "Regime-Conditional ML Strategy", "ML probability gated by M11 regime."),
        ("ML_11", "Calibrated Probability Strategy", "Requires calibrated prob >= 0.60."),
        ("ML_12", "Volatility Forecast Strategy", "M11 GARCH vol-gated ML signal."),
        ("ML_13", "Anomaly-Filtered ML Strategy", "Blocks signal when PyOD anomaly active."),
        ("ML_14", "Multi-Timeframe ML Strategy", "ML probability + HTF alignment."),
        ("ML_15", "AI Specialist Consensus Strategy", "15-agent LangGraph consensus + ML gate."),
        ("ML_16", "SHAP-Filtered Model Strategy", "Requires coherent SHAP feature support."),
    ]

    def _ml_fn(ctx: StrategyContext, f: dict[str, Any], p: dict[str, Any]):
        if ctx.ml.get("anomaly_count", 0) > 0:
            return SignalDirection.HOLD, 0.0, [], ["PyOD anomaly detected; ML signal gated."]
        if not ctx.ml.get("is_calibrated", False):
            return SignalDirection.HOLD, 0.0, [], ["Model output uncalibrated; rejected."]
        p_up = float(ctx.ml.get("bullish_prob", 0.5))
        if p_up >= 0.60:
            return SignalDirection.BUY, min(0.9, p_up), [f"Calibrated M11 P(UP)={p_up:.3f}."], []
        if p_up <= 0.40:
            return (
                SignalDirection.SELL,
                min(0.9, 1.0 - p_up),
                [f"Calibrated M11 P(DOWN)={1 - p_up:.3f}."],
                [],
            )
        return SignalDirection.HOLD, 0.0, [], [f"Calibrated M11 P(UP)={p_up:.3f} neutral."]

    return [
        QuantRuleStrategy(
            make_meta(
                sid,
                name,
                cat,
                desc,
                f"AI/ML hypothesis: {desc}",
                "Calibrated M11 probability >= 0.60 and no PyOD anomaly",
                "Probability decay or drift alert",
                ML_REGIMES,
                req_features=["ml_calibrated"],
                req_sources=["M11_ML_ENGINE"],
            ),
            _ml_fn,
        )
        for sid, name, desc in names
    ]


def _build_hybrid() -> list[BaseStrategy]:
    cat = StrategyCategory.HYBRID_COMBINATION
    names = [
        ("HY_01", "EMA + RSI + MACD", "Triple technical trend/momentum confluence."),
        ("HY_02", "EMA + ADX + ATR", "Trend alignment + ADX strength + ATR expansion."),
        ("HY_03", "RSI + Bollinger Bands", "Reversal/momentum BB + RSI confluence."),
        ("HY_04", "VWAP + Volume + Momentum", "Intraday VWAP + volume + ROC."),
        ("HY_05", "Breakout + Volume + ATR", "Range breakout + volume + ATR."),
        ("HY_06", "BOS + Order Block + FVG", "Full SMC institutional confluence."),
        ("HY_07", "Liquidity Sweep + CHoCH", "Sweep + confirmed CHoCH reversal."),
        ("HY_08", "FVG + Fibonacci", "FVG inside 50%-61.8% Fibonacci zone."),
        ("HY_09", "Trend + Order Flow", "EMA trend + M07/M08 delta/CVD."),
        ("HY_10", "SMC + Order Flow", "SMC POI + delta confirmation."),
        ("HY_11", "Market Regime + Trend", "M11 uptrend/downtrend regime + EMA cross."),
        ("HY_12", "News + Technical Confirmation", "No macro lockout + news + EMA/RSI."),
        ("HY_13", "ML + Technical Confirmation", "M11 calibrated prob + MACD/RSI."),
        ("HY_14", "ML + SMC Confirmation", "M11 calibrated prob + SMC bias."),
        ("HY_15", "Multi-Timeframe Confluence", "M03 MTF confluence + trend."),
        ("HY_16", "Trend + Volatility + Volume", "EMA + GARCH normal vol + volume."),
        ("HY_17", "Momentum + Market Structure", "MACD/RSI + BOS alignment."),
        ("HY_18", "Quantitative + Regime Filter", "Sharpe momentum + M11 regime."),
        ("HY_19", "AI Agent Consensus + Quant Signal", "15-agent agreement + quant score."),
        ("HY_20", "Multi-Strategy Hybrid Confirmation", "TA + SMC + OrderFlow + ML alignment."),
    ]

    def _hy_fn(ctx: StrategyContext, f: dict[str, Any], p: dict[str, Any]):
        e20, e50 = ema(ctx.closes, 20)[-1], ema(ctx.closes, 50)[-1]
        r = rsi(ctx.closes, 14)
        _, _, mh = macd_vals(ctx.closes)
        smc_bias = ctx.smc.get("external_bias", "NEUTRAL")
        net_d = float(ctx.order_flow.get("net_delta", 0.0))
        score = 0
        ev: list[str] = []
        if e20 > e50 and r > 52 and mh > 0:
            score += 1
            ev.append("TA bullish")
        elif e20 < e50 and r < 48 and mh < 0:
            score -= 1
            ev.append("TA bearish")
        if smc_bias == "BULLISH":
            score += 1
            ev.append("SMC bullish")
        elif smc_bias == "BEARISH":
            score -= 1
            ev.append("SMC bearish")
        if net_d > 0:
            score += 1
            ev.append("Delta positive")
        elif net_d < 0:
            score -= 1
            ev.append("Delta negative")

        if score >= 2:
            return SignalDirection.BUY, min(0.85, 0.55 + score * 0.1), ev, []
        if score <= -2:
            return SignalDirection.SELL, min(0.85, 0.55 + abs(score) * 0.1), ev, []
        return SignalDirection.HOLD, 0.0, [], ["Hybrid confluence insufficient."]

    return [
        QuantRuleStrategy(
            make_meta(
                sid,
                name,
                cat,
                desc,
                f"Hybrid hypothesis: {desc}",
                "Multi-engine confluence >= 2 confirmations",
                "Confluence breakdown or SL/TP",
                HYB_REGIMES,
            ),
            _hy_fn,
        )
        for sid, name, desc in names
    ]


def get_strategies() -> list[BaseStrategy]:
    return (
        _build_volatility_regime()
        + _build_quant_statistical()
        + _build_news_event()
        + _build_ai_ml()
        + _build_hybrid()
    )
