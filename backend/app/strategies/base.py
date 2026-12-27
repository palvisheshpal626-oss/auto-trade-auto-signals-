"""Standardized BaseStrategy Contract & Common Signal Validator (M12)."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import numpy as np

from app.market_data.models import NormalizedCandle
from app.strategies.models import (
    SignalDirection,
    StrategyMetadata,
    StrategySignal,
)


@dataclass
class StrategyContext:
    """Shared M01-M11 analytical context passed to strategies without redundant computation."""

    symbol: str
    timeframe: str
    candles: list[NormalizedCandle]
    closes: np.ndarray
    highs: np.ndarray
    lows: np.ndarray
    volumes: np.ndarray
    indicators: dict[str, Any] = field(default_factory=dict)
    smc: dict[str, Any] = field(default_factory=dict)
    order_flow: dict[str, Any] = field(default_factory=dict)
    news_macro: dict[str, Any] = field(default_factory=dict)
    ml: dict[str, Any] = field(default_factory=dict)
    spread_points: float | None = None
    data_timestamp_utc: datetime = field(default_factory=lambda: datetime.now(UTC))


class SignalValidator:
    """Common signal validation gate preventing malformed or illogical SL/TP outputs."""

    @staticmethod
    def validate(signal: StrategySignal) -> StrategySignal:
        reasons: list[str] = list(signal.rejection_reasons)
        if signal.direction in {SignalDirection.BUY, SignalDirection.SELL}:
            if signal.entry_reference is None or not np.isfinite(signal.entry_reference) or signal.entry_reference <= 0:
                reasons.append("Missing or non-positive entry_reference.")
            if signal.stop_loss_reference is None or not np.isfinite(signal.stop_loss_reference) or signal.stop_loss_reference <= 0:
                reasons.append("Missing or non-positive stop_loss_reference.")
            if signal.take_profit_reference is None or not np.isfinite(signal.take_profit_reference) or signal.take_profit_reference <= 0:
                reasons.append("Missing or non-positive take_profit_reference.")
            if (
                signal.entry_reference is not None
                and signal.stop_loss_reference is not None
                and signal.take_profit_reference is not None
            ):
                if signal.direction == SignalDirection.BUY:
                    if signal.stop_loss_reference >= signal.entry_reference:
                        reasons.append("BUY stop_loss must be below entry_reference.")
                    if signal.take_profit_reference <= signal.entry_reference:
                        reasons.append("BUY take_profit must be above entry_reference.")
                elif signal.direction == SignalDirection.SELL:
                    if signal.stop_loss_reference <= signal.entry_reference:
                        reasons.append("SELL stop_loss must be above entry_reference.")
                    if signal.take_profit_reference >= signal.entry_reference:
                        reasons.append("SELL take_profit must be below entry_reference.")

        if reasons:
            return signal.model_copy(
                update={
                    "validation_status": "REJECTED",
                    "rejection_reasons": reasons,
                }
            )
        return signal


class BaseStrategy(ABC):
    """Standardized M12 strategy interface enforced across all 14 categories."""

    def __init__(self, metadata: StrategyMetadata) -> None:
        self.metadata = metadata
        self._initialized = False

    @property
    def strategy_id(self) -> str:
        return self.metadata.strategy_id

    def initialize(self) -> None:
        self._initialized = True

    def validate_inputs(self, ctx: StrategyContext) -> tuple[bool, list[str]]:
        missing: list[str] = []
        if len(ctx.candles) < 30:
            missing.append("OHLCV_MIN_30_BARS")
        for req in self.metadata.required_features:
            if req.startswith("ml_") and not ctx.ml:
                missing.append(req)
            elif req.startswith("of_") and not ctx.order_flow:
                missing.append(req)
            elif req.startswith("smc_") and not ctx.smc:
                missing.append(req)
            elif req.startswith("news_") and not ctx.news_macro:
                missing.append(req)
        return len(missing) == 0, missing

    def calculate_features(self, ctx: StrategyContext) -> dict[str, Any]:
        return {
            "close": float(ctx.closes[-1]) if len(ctx.closes) else 0.0,
            "atr": float(
                ctx.indicators.get("atr_14")
                or (ctx.closes[-1] * 0.002 if len(ctx.closes) else 0.001)
            ),
            "rsi": ctx.indicators.get("rsi_14"),
        }

    @abstractmethod
    def detect_entry(
        self, ctx: StrategyContext, feats: dict[str, Any]
    ) -> tuple[SignalDirection, float, list[str], list[str]]:
        """Return (direction, strength [0..1], supporting_evidence, conflicting_evidence)."""

    def detect_exit(self, ctx: StrategyContext, feats: dict[str, Any]) -> bool:
        return False

    def calculate_stop_loss(
        self, ctx: StrategyContext, direction: SignalDirection, feats: dict[str, Any]
    ) -> float | None:
        if direction not in {SignalDirection.BUY, SignalDirection.SELL}:
            return None
        entry = float(ctx.closes[-1])
        atr = max(float(feats.get("atr") or entry * 0.002), entry * 0.0005)
        sl_mult = float(self.metadata.parameters.get("sl_atr_mult", 1.5))
        return (
            round(entry - atr * sl_mult, 5)
            if direction == SignalDirection.BUY
            else round(entry + atr * sl_mult, 5)
        )

    def calculate_take_profit(
        self, ctx: StrategyContext, direction: SignalDirection, feats: dict[str, Any]
    ) -> float | None:
        if direction not in {SignalDirection.BUY, SignalDirection.SELL}:
            return None
        entry = float(ctx.closes[-1])
        atr = max(float(feats.get("atr") or entry * 0.002), entry * 0.0005)
        tp_mult = float(self.metadata.parameters.get("tp_atr_mult", 2.5))
        return (
            round(entry + atr * tp_mult, 5)
            if direction == SignalDirection.BUY
            else round(entry - atr * tp_mult, 5)
        )

    def calculate_trailing_stop(self, feats: dict[str, Any]) -> dict[str, Any]:
        return {"logic": self.metadata.trailing_stop_logic, "atr_mult": 1.5}

    def calculate_break_even(self, feats: dict[str, Any]) -> dict[str, Any]:
        return {"logic": self.metadata.break_even_logic, "trigger_rr": 1.0}

    def calculate_partial_close(self, feats: dict[str, Any]) -> dict[str, Any]:
        return {"logic": self.metadata.partial_close_logic, "close_pct": 0.5, "trigger_rr": 1.5}

    def generate_signal(self, ctx: StrategyContext) -> StrategySignal:
        if not self._initialized:
            self.initialize()
        now = datetime.now(UTC)
        ok, missing = self.validate_inputs(ctx)
        if not ok:
            return StrategySignal(
                signal_id=f"SIG-{uuid4().hex[:10]}",
                strategy_id=self.metadata.strategy_id,
                strategy_name=self.metadata.strategy_name,
                strategy_version=self.metadata.strategy_version,
                category=self.metadata.category,
                symbol=ctx.symbol,
                timeframe=ctx.timeframe,
                direction=SignalDirection.HOLD,
                strength=0.0,
                signal_timestamp_utc=now,
                data_timestamp_utc=ctx.data_timestamp_utc,
                conflicting_evidence=[f"Missing inputs: {', '.join(missing)}"],
                validation_status="DATA_UNAVAILABLE",
                rejection_reasons=missing,
            )

        feats = self.calculate_features(ctx)
        direction, strength, supporting, conflicting = self.detect_entry(ctx, feats)
        exit_flag = self.detect_exit(ctx, feats)
        entry = (
            float(ctx.closes[-1])
            if direction in {SignalDirection.BUY, SignalDirection.SELL}
            else None
        )
        sl = self.calculate_stop_loss(ctx, direction, feats)
        tp = self.calculate_take_profit(ctx, direction, feats)

        sig = StrategySignal(
            signal_id=f"SIG-{uuid4().hex[:10]}",
            strategy_id=self.metadata.strategy_id,
            strategy_name=self.metadata.strategy_name,
            strategy_version=self.metadata.strategy_version,
            category=self.metadata.category,
            symbol=ctx.symbol,
            timeframe=ctx.timeframe,
            direction=direction,
            strength=round(float(np.clip(strength, 0.0, 1.0)), 4),
            entry_reference=entry,
            stop_loss_reference=sl,
            take_profit_reference=tp,
            exit_triggered=exit_flag,
            trailing_stop_config=self.calculate_trailing_stop(feats),
            break_even_config=self.calculate_break_even(feats),
            partial_close_config=self.calculate_partial_close(feats),
            signal_timestamp_utc=now,
            data_timestamp_utc=ctx.data_timestamp_utc,
            supporting_evidence=supporting,
            conflicting_evidence=conflicting,
            data_provenance=str(feats.get("provenance", "M01_M03_M11")),
        )
        return self.validate_signal(sig)

    def validate_signal(self, signal: StrategySignal) -> StrategySignal:
        return SignalValidator.validate(signal)

    def get_metadata(self) -> StrategyMetadata:
        return self.metadata

    def get_strategy_version(self) -> str:
        return self.metadata.strategy_version
