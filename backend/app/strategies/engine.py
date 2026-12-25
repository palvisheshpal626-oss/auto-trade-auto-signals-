"""M12-M14 Strategy Platform Coordinator (Registry + Selector + Weighted Voting)."""

import asyncio
from datetime import UTC, datetime

import numpy as np
from loguru import logger

from app.ai_engine.engine import AIEngine
from app.market_data.models import NormalizedCandle
from app.persistence.redis_store import RedisStore
from app.persistence.sqlite_store import SQLiteStore
from app.persistence.supabase_store import SupabaseStore
from app.strategies.base import StrategyContext
from app.strategies.library import (
    meanrev_flow_fib,
    reversal_smc_momentum,
    trend_scalp_breakout,
    vol_quant_news_ml_hybrid,
)
from app.strategies.models import (
    SelectorReport,
    StrategySignal,
    TradeIntent,
    VotingResult,
)
from app.strategies.registry import StrategyRegistry
from app.strategies.selector import RegimeStrategySelector
from app.strategies.voting import CorrelationAwareVotingEngine

KEY_STRATEGIES_OVERVIEW = "aits:strategies:overview"
KEY_VOTING_PREFIX = "aits:voting:latest:"
KEY_TRADE_INTENT_PREFIX = "aits:trade_intent:latest:"


class StrategyPlatformEngine:
    """Coordinates M12 Strategy Library, M13 Selector, and M14 Weighted Voting."""

    def __init__(
        self,
        ai_engine: AIEngine,
        redis: RedisStore,
        sqlite: SQLiteStore,
        supabase: SupabaseStore,
    ) -> None:
        self.ai_engine = ai_engine
        self.redis = redis
        self.sqlite = sqlite
        self.supabase = supabase
        self.registry = StrategyRegistry()
        self.selector = RegimeStrategySelector(self.registry)
        self.voting = CorrelationAwareVotingEngine(self.registry)

        self.latest_selector: dict[str, SelectorReport] = {}
        self.latest_voting: dict[str, VotingResult] = {}
        self.voting_history: list[VotingResult] = []
        self.signal_history: list[StrategySignal] = []
        self.trade_intents: dict[str, TradeIntent] = {}

    async def start(self) -> None:
        """Register all 14 categories of M12 strategies cleanly at startup."""
        if len(self.registry.list_all()) == 0:
            all_strats = (
                trend_scalp_breakout.get_strategies()
                + reversal_smc_momentum.get_strategies()
                + meanrev_flow_fib.get_strategies()
                + vol_quant_news_ml_hybrid.get_strategies()
            )
            for strat in all_strats:
                self.registry.register(strat)

        ov = self.registry.overview()
        await self.redis.set_json(KEY_STRATEGIES_OVERVIEW, ov, ttl_seconds=600)
        logger.info(
            "M12-M14 StrategyPlatformEngine started ({} strategies across {} categories).",
            ov["total_registered"],
            ov["total_categories"],
        )

    async def build_context(
        self,
        symbol: str,
        timeframe: str = "M15",
        candles: list[NormalizedCandle] | None = None,
    ) -> StrategyContext:
        c_list = candles or self.ai_engine._get_candles(symbol, timeframe=timeframe, count=250)
        closes = np.array([c.close for c in c_list], dtype=float)
        highs = np.array([c.high for c in c_list], dtype=float)
        lows = np.array([c.low for c in c_list], dtype=float)
        vols = np.array([float(c.tick_volume) for c in c_list], dtype=float)

        feat_snap = await self.ai_engine.features.build_live_snapshot(
            symbol, timeframe=timeframe, candles=c_list
        )
        f = feat_snap.features

        reg_pred = self.ai_engine.regime_engine.predict(symbol, timeframe, c_list)
        vol_pred = self.ai_engine.vol_engine.forecast(symbol, timeframe, c_list)
        anomalies = self.ai_engine.anomaly_engine.detect(symbol, timeframe, c_list)
        cached_tf = self.ai_engine.latest_trends.get(symbol)

        indicators = {
            "rsi_14": f.get("ta_rsi_14"),
            "macd_hist": f.get("ta_macd_hist"),
            "adx_14": f.get("ta_adx_14"),
            "atr_14": f.get("ta_atr_14"),
            "ta_confluence_score": f.get("ta_confluence_score"),
        }
        smc_ctx = {
            "external_bias": (
                "BULLISH"
                if (f.get("smc_bias_num") or 0) > 0
                else ("BEARISH" if (f.get("smc_bias_num") or 0) < 0 else "NEUTRAL")
            ),
            "bos_count": int(f.get("smc_bos_count") or 0),
            "choch_count": int(f.get("smc_choch_count") or 0),
            "ob_count": int(f.get("smc_active_ob_count") or 0),
            "fvg_count": int(f.get("smc_active_fvg_count") or 0),
        }
        of_ctx = {
            "net_delta": f.get("of_net_delta") or 0.0,
            "cvd_slope": f.get("of_cvd_slope") or 0.0,
            "dom_available": f.get("of_dom_imbalance") is not None,
            "data_provenance": feat_snap.provenance.get("m07_m08", "ESTIMATED_TICK_FLOW"),
        }
        news_ctx = {
            "macro_lockout_active": bool(f.get("macro_lockout_active", 0.0)),
            "news_sentiment_mean": f.get("news_sentiment_mean"),
        }
        ml_ctx = {
            "regime": reg_pred.current_regime.value,
            "regime_probability": reg_pred.regime_probability,
            "regime_confidence": reg_pred.confidence,
            "volatility_regime": vol_pred.volatility_regime,
            "anomaly_count": len(anomalies),
            "is_calibrated": cached_tf.is_calibrated if cached_tf else False,
            "bullish_prob": cached_tf.bullish_prob if cached_tf else 0.5,
        }
        return StrategyContext(
            symbol=symbol,
            timeframe=timeframe,
            candles=c_list,
            closes=closes,
            highs=highs,
            lows=lows,
            volumes=vols,
            indicators=indicators,
            smc=smc_ctx,
            order_flow=of_ctx,
            news_macro=news_ctx,
            ml=ml_ctx,
            data_timestamp_utc=c_list[-1].timestamp_utc if c_list else datetime.now(UTC),
        )

    async def evaluate_selector(
        self,
        symbol: str,
        timeframe: str = "M15",
        candles: list[NormalizedCandle] | None = None,
    ) -> SelectorReport:
        ctx = await self.build_context(symbol, timeframe=timeframe, candles=candles)
        rep = self.selector.select(
            symbol=symbol,
            timeframe=timeframe,
            regime=str(ctx.ml.get("regime", "UNCERTAIN")),
            regime_probability=float(ctx.ml.get("regime_probability", 0.0)),
            regime_confidence=float(ctx.ml.get("regime_confidence", 0.0)),
            volatility_regime=str(ctx.ml.get("volatility_regime", "NORMAL")),
            macro_lockout_active=bool(ctx.news_macro.get("macro_lockout_active", False)),
        )
        self.latest_selector[symbol] = rep
        return rep

    async def evaluate_voting(
        self,
        symbol: str,
        timeframe: str = "M15",
        candles: list[NormalizedCandle] | None = None,
    ) -> tuple[VotingResult, TradeIntent]:
        ctx = await self.build_context(symbol, timeframe=timeframe, candles=candles)
        sel = self.selector.select(
            symbol=symbol,
            timeframe=timeframe,
            regime=str(ctx.ml.get("regime", "UNCERTAIN")),
            regime_probability=float(ctx.ml.get("regime_probability", 0.0)),
            regime_confidence=float(ctx.ml.get("regime_confidence", 0.0)),
            volatility_regime=str(ctx.ml.get("volatility_regime", "NORMAL")),
            macro_lockout_active=bool(ctx.news_macro.get("macro_lockout_active", False)),
        )
        self.latest_selector[symbol] = sel

        sym_spec = self.ai_engine.market_data.symbols.get_symbol(symbol)
        asset_class = sym_spec.category.value if sym_spec else "FOREX"
        vote_res, intent, sigs = await asyncio.to_thread(
            self.voting.evaluate, ctx, sel, asset_class=asset_class
        )

        self.latest_voting[symbol] = vote_res
        self.voting_history.append(vote_res)
        self.voting_history = self.voting_history[-100:]
        self.signal_history.extend(sigs[:30])
        self.signal_history = self.signal_history[-300:]
        self.trade_intents[intent.intent_id] = intent

        await self.redis.set_json(
            f"{KEY_VOTING_PREFIX}{symbol}", vote_res.model_dump(mode="json"), ttl_seconds=300
        )
        await self.redis.set_json(
            f"{KEY_TRADE_INTENT_PREFIX}{symbol}", intent.model_dump(mode="json"), ttl_seconds=300
        )
        return vote_res, intent
