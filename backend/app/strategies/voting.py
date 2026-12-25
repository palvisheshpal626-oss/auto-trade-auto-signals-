"""M14 Correlation-Aware Weighted Voting Engine & TradeIntent Generator."""

import math
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.strategies.base import StrategyContext
from app.strategies.models import (
    SelectorReport,
    SignalDirection,
    StrategyCategory,
    StrategySignal,
    StrategyVoteContribution,
    TradeIntent,
    VotingResult,
    VotingWeightConfig,
)
from app.strategies.registry import StrategyRegistry


class CorrelationAwareVotingEngine:
    """Resolves multi-strategy signals with correlation penalties (no naive majority bias)."""

    def __init__(
        self,
        registry: StrategyRegistry,
        weights: VotingWeightConfig | None = None,
    ) -> None:
        self.registry = registry
        self.weights = weights or VotingWeightConfig()

    def evaluate(
        self,
        ctx: StrategyContext,
        selector_report: SelectorReport,
        asset_class: str = "FOREX",
    ) -> tuple[VotingResult, TradeIntent, list[StrategySignal]]:
        now = datetime.now(UTC)
        selected_ids = {d.strategy_id: d for d in selector_report.decisions if d.selected}
        eligible_strats = [
            s
            for s in self.registry.list_strategies(enabled_only=True)
            if s.strategy_id in selected_ids
        ]

        signals: list[StrategySignal] = []
        rejected_ids: list[str] = []
        for strat in eligible_strats:
            try:
                sig = strat.generate_signal(ctx)
                if sig.validation_status == "VALID":
                    signals.append(sig)
                else:
                    rejected_ids.append(strat.strategy_id)
            except Exception:
                rejected_ids.append(strat.strategy_id)

        # Group active directional signals by (category, direction) for correlation penalty
        cluster_counts: dict[tuple[StrategyCategory, SignalDirection], int] = {}
        for sig in signals:
            key = (sig.category, sig.direction)
            cluster_counts[key] = cluster_counts.get(key, 0) + 1

        buy_score = 0.0
        sell_score = 0.0
        hold_score = 0.0
        buy_cnt = 0
        sell_cnt = 0
        hold_cnt = 0
        contributions: list[StrategyVoteContribution] = []
        supporting_ids: list[str] = []
        conflicting: list[str] = []

        w = self.weights
        data_quality = 1.0 if len(ctx.candles) >= 60 else 0.4
        of_conf = 1.0 if ctx.order_flow else 0.0
        ta_conf = 1.0 if ctx.indicators else 0.5
        ml_cal = 1.0 if ctx.ml.get("is_calibrated", False) else 0.0

        for sig in signals:
            sel = selected_ids[sig.strategy_id]
            cluster_n = cluster_counts.get((sig.category, sig.direction), 1)
            # Correlation penalty: 1 / sqrt(cluster_n) so correlated family members cannot overwhelm
            corr_penalty = round(1.0 / math.sqrt(cluster_n), 4)

            strat_obj = self.registry.get(sig.strategy_id)
            oos_exp = (
                float(strat_obj.metadata.metrics.get("expectancy") or 0.0)
                if strat_obj and strat_obj.metadata.metrics
                else 0.0
            )
            oos_norm = min(1.0, max(0.0, oos_exp))

            base_weight = (
                w.w_oos_expectancy * oos_norm
                + w.w_regime_fit * sel.suitability_score
                + w.w_timeframe_confluence * 0.7
                + w.w_signal_strength * sig.strength
                + w.w_data_quality * data_quality
                + w.w_order_flow * of_conf
                + w.w_technical * ta_conf
                + w.w_calibration * ml_cal
            )
            eff_weight = round(base_weight * corr_penalty, 4)
            contrib = round(eff_weight * max(0.1, sig.strength), 4)

            if sig.direction == SignalDirection.BUY:
                buy_score += contrib
                buy_cnt += 1
            elif sig.direction == SignalDirection.SELL:
                sell_score += contrib
                sell_cnt += 1
            else:
                hold_score += eff_weight * 0.25
                hold_cnt += 1

            contributions.append(
                StrategyVoteContribution(
                    strategy_id=sig.strategy_id,
                    category=sig.category,
                    direction=sig.direction,
                    raw_strength=sig.strength,
                    regime_fit=sel.suitability_score,
                    correlation_penalty=corr_penalty,
                    effective_weight=eff_weight,
                    weighted_contribution=contrib,
                    explanation=f"Cluster size={cluster_n} -> penalty={corr_penalty:.3f}",
                )
            )

        total_dir = buy_score + sell_score + hold_score
        if total_dir > 0:
            buy_norm = round(buy_score / total_dir, 4)
            sell_norm = round(sell_score / total_dir, 4)
            hold_norm = round(hold_score / total_dir, 4)
        else:
            buy_norm, sell_norm, hold_norm = 0.0, 0.0, 1.0

        no_trade_reasons: list[str] = []
        if ctx.news_macro.get("macro_lockout_active", False):
            no_trade_reasons.append("M10 high-impact macro event lockout active.")
        if data_quality < 0.5:
            no_trade_reasons.append("Insufficient OHLCV history (< 60 bars).")
        if buy_cnt > 0 and sell_cnt > 0 and abs(buy_norm - sell_norm) < 0.12:
            no_trade_reasons.append("Conflicting BUY and SELL consensus within ambiguity band.")
            conflicting.append(f"BUY={buy_norm:.3f} vs SELL={sell_norm:.3f}")

        if no_trade_reasons:
            final_dir = SignalDirection.NO_TRADE
        elif buy_norm >= w.min_consensus_threshold and buy_norm > sell_norm:
            final_dir = SignalDirection.BUY
            supporting_ids = [s.strategy_id for s in signals if s.direction == SignalDirection.BUY]
        elif sell_norm >= w.min_consensus_threshold and sell_norm > buy_norm:
            final_dir = SignalDirection.SELL
            supporting_ids = [s.strategy_id for s in signals if s.direction == SignalDirection.SELL]
        else:
            final_dir = SignalDirection.HOLD
            no_trade_reasons.append("Neither BUY nor SELL exceeded min_consensus_threshold.")

        corr_adj_consensus = round(abs(buy_norm - sell_norm), 4)
        decision_exp = (
            f"Direction={final_dir.value}: BUY={buy_norm:.3f} ({buy_cnt}), "
            f"SELL={sell_norm:.3f} ({sell_cnt}), HOLD={hold_norm:.3f} ({hold_cnt}), "
            f"Regime={selector_report.current_regime}."
        )

        voting_res = VotingResult(
            voting_id=f"VOTE-{uuid4().hex[:10]}",
            symbol=ctx.symbol,
            timeframe=ctx.timeframe,
            timestamp_utc=now,
            direction=final_dir,
            buy_score=buy_norm,
            sell_score=sell_norm,
            hold_score=hold_norm,
            eligible_strategy_count=len(eligible_strats),
            buy_count=buy_cnt,
            sell_count=sell_cnt,
            hold_count=hold_cnt,
            regime=selector_report.current_regime,
            regime_fit=selector_report.regime_probability,
            correlation_adjusted_consensus=corr_adj_consensus,
            correlation_status="CATEGORY_CLUSTER_PENALTY_APPLIED",
            contributions=contributions[:50],
            conflicting_signals=conflicting,
            supporting_strategies=supporting_ids,
            rejected_strategies=rejected_ids,
            data_quality=data_quality,
            confidence=corr_adj_consensus
            if final_dir in {SignalDirection.BUY, SignalDirection.SELL}
            else None,
            no_trade_reasons=no_trade_reasons,
            decision_explanation=decision_exp,
        )

        # Determine reference Entry / SL / TP from matching directional signals (never fabricated)
        matching = (
            [s for s in signals if s.direction == final_dir]
            if final_dir in {SignalDirection.BUY, SignalDirection.SELL}
            else []
        )
        entry_ref = float(ctx.closes[-1]) if matching else None
        sl_vals = [s.stop_loss_reference for s in matching if s.stop_loss_reference is not None]
        tp_vals = [s.take_profit_reference for s in matching if s.take_profit_reference is not None]
        sl_ref = round(sum(sl_vals) / len(sl_vals), 5) if sl_vals else None
        tp_ref = round(sum(tp_vals) / len(tp_vals), 5) if tp_vals else None

        intent = TradeIntent(
            intent_id=f"INT-{uuid4().hex[:10]}",
            symbol=ctx.symbol,
            asset_class=asset_class,
            timeframe=ctx.timeframe,
            direction=final_dir,
            strategy_ids=[s.strategy_id for s in matching],
            strategy_versions={s.strategy_id: s.strategy_version for s in matching},
            strategy_categories=sorted({s.category for s in matching}, key=lambda c: c.value),
            entry_reference=entry_ref,
            stop_loss_reference=sl_ref,
            take_profit_reference=tp_ref,
            trailing_stop_configuration={"logic": "ATR_TRAILING_1.5X"},
            break_even_configuration={"logic": "MOVE_TO_ENTRY_AT_1R"},
            partial_close_configuration={"logic": "CLOSE_50PCT_AT_1_5R"},
            weighted_buy_score=buy_norm,
            weighted_sell_score=sell_norm,
            weighted_hold_score=hold_norm,
            regime=selector_report.current_regime,
            regime_probability=selector_report.regime_probability,
            timeframe_confluence=float(ctx.indicators.get("ta_confluence_score") or 0.0),
            order_flow_confirmation=ctx.order_flow,
            ai_model_context=ctx.ml,
            signal_timestamp_utc=now,
            data_timestamp_utc=ctx.data_timestamp_utc,
            expiration_timestamp_utc=now + timedelta(minutes=30),
            validation_status=(
                "VALID"
                if final_dir in {SignalDirection.BUY, SignalDirection.SELL}
                else ("NO_TRADE" if final_dir == SignalDirection.NO_TRADE else "HOLD")
            ),
            supporting_evidence=[
                f"{s.strategy_id}: {s.supporting_evidence[0]}"
                for s in matching[:10]
                if s.supporting_evidence
            ],
            conflicting_evidence=conflicting,
            data_quality=data_quality,
            rejection_reasons=no_trade_reasons,
            decision_explanation=decision_exp,
            requires_m18_risk_approval=True,
        )
        return voting_res, intent, signals
