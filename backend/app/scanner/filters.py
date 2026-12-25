"""Market Filtering, Session Detection & Volatility Monitoring Engine (M02)."""

from collections import deque
from datetime import UTC, datetime

import numpy as np

from app.market_data.models import (
    DataValidityStatus,
    InstrumentCategory,
    NormalizedSymbol,
    NormalizedTick,
)
from app.scanner.models import ScannerFilterConfig, ScannerStatus


class SymbolRollingState:
    """Bounded rolling state for spread baseline and short-term volatility."""

    def __init__(self, maxlen: int = 60) -> None:
        self.spreads_pts: deque[float] = deque(maxlen=maxlen)
        self.mids: deque[float] = deque(maxlen=maxlen)
        self.tick_count: int = 0
        self.last_broker_ts: datetime | None = None


def detect_market_session(
    symbol: NormalizedSymbol,
    now_utc: datetime,
    tick: NormalizedTick | None,
    stale_threshold_sec: float,
) -> tuple[str, bool]:
    """Detect market session state from broker metadata & UTC calendar.

    Returns (session_label, is_open).
    """
    if symbol.trade_mode == 0 or symbol.availability_status != "AVAILABLE":
        return "BROKER_RESTRICTED", False

    # Forex weekend closure: Friday 22:00 UTC to Sunday 21:00 UTC
    if symbol.category in {InstrumentCategory.FOREX, InstrumentCategory.METALS}:
        wd = now_utc.weekday()  # Mon=0 .. Sun=6
        hr = now_utc.hour
        if (wd == 4 and hr >= 22) or wd == 5 or (wd == 6 and hr < 21):
            return "WEEKEND_CLOSED", False

    if tick is not None and tick.freshness_seconds is not None:
        if tick.freshness_seconds > max(stale_threshold_sec * 12.0, 300.0):
            return "SESSION_INACTIVE", False

    return "OPEN", True


class MarketConditionFilter:
    """Evaluates freshness, spread spikes, volatility, sessions, and M01 data quality."""

    def __init__(self, config: ScannerFilterConfig | None = None) -> None:
        self.config = config or ScannerFilterConfig()
        self._rolling: dict[str, SymbolRollingState] = {}

    def _get_state(self, broker_symbol: str) -> SymbolRollingState:
        state = self._rolling.get(broker_symbol)
        if state is None:
            state = SymbolRollingState()
            self._rolling[broker_symbol] = state
        return state

    def evaluate(
        self,
        symbol: NormalizedSymbol,
        tick: NormalizedTick | None,
        now_utc: datetime | None = None,
    ) -> dict[str, object]:
        """Evaluate a symbol + latest tick and return status, metrics, and reasons."""
        now = now_utc or datetime.now(UTC)
        state = self._get_state(symbol.broker_symbol)
        reasons: list[str] = []

        session_label, session_open = detect_market_session(
            symbol=symbol,
            now_utc=now,
            tick=tick,
            stale_threshold_sec=self.config.stale_threshold_sec,
        )

        # 1. Missing tick / unavailable data
        if tick is None:
            if not session_open:
                reasons.append(f"Market session closed ({session_label}).")
                return self._result(
                    status=ScannerStatus.MARKET_CLOSED,
                    is_tradable=False,
                    session=session_label,
                    reasons=reasons,
                    spread_condition="UNAVAILABLE",
                    state=state,
                )
            reasons.append("No tick data available from M01.")
            return self._result(
                status=ScannerStatus.DATA_UNAVAILABLE,
                is_tradable=False,
                session=session_label,
                reasons=reasons,
                spread_condition="UNAVAILABLE",
                state=state,
            )

        # 2. M01 invalid data check
        if tick.validity_status in {
            DataValidityStatus.INVALID_PRICE,
            DataValidityStatus.INVALID_SPREAD,
            DataValidityStatus.OUT_OF_ORDER,
        }:
            reasons.extend(
                tick.rejection_reasons or [f"M01 validation failed: {tick.validity_status}"]
            )
            return self._result(
                status=ScannerStatus.INVALID_DATA,
                is_tradable=False,
                session=session_label,
                reasons=reasons,
                spread_condition="INVALID",
                state=state,
            )

        # 3. Freshness check (> 5.0s default per Master PDF)
        freshness = (
            (now - tick.broker_timestamp_utc).total_seconds()
            if tick.broker_timestamp_utc is not None
            else None
        )
        if freshness is None or tick.validity_status == DataValidityStatus.STALE:
            reasons.append("Missing or stale broker tick timestamp.")
            return self._result(
                status=ScannerStatus.STALE if session_open else ScannerStatus.MARKET_CLOSED,
                is_tradable=False,
                session=session_label,
                reasons=reasons,
                spread_condition="STALE",
                freshness=freshness,
                state=state,
            )
        if freshness > self.config.stale_threshold_sec:
            reasons.append(
                f"Stale tick: {freshness:.2f}s > {self.config.stale_threshold_sec:.2f}s threshold."
            )
            status = ScannerStatus.MARKET_CLOSED if not session_open else ScannerStatus.STALE
            return self._result(
                status=status,
                is_tradable=False,
                session=session_label,
                reasons=reasons,
                spread_condition="STALE",
                freshness=freshness,
                state=state,
            )

        # 4. Market session check
        if not session_open:
            reasons.append(f"Market session closed ({session_label}).")
            return self._result(
                status=ScannerStatus.MARKET_CLOSED,
                is_tradable=False,
                session=session_label,
                reasons=reasons,
                spread_condition="CLOSED",
                freshness=freshness,
                state=state,
            )

        # 5. Spread & 10x Spike check
        spread_pts: float | None = None
        if tick.spread is not None and symbol.point > 0:
            spread_pts = round(tick.spread / symbol.point, 2)

        max_spread = self._max_spread_for_category(symbol.category)
        baseline = float(np.median(state.spreads_pts)) if len(state.spreads_pts) >= 3 else None

        spread_condition = "NORMAL"
        wide_spread = False
        if spread_pts is None:
            reasons.append("Spread unavailable.")
            wide_spread = True
            spread_condition = "UNAVAILABLE"
        else:
            if spread_pts > max_spread:
                reasons.append(f"Spread {spread_pts:.1f} pts > max {max_spread:.1f} pts.")
                wide_spread = True
                spread_condition = "WIDE"
            elif (
                baseline is not None
                and baseline > 0
                and spread_pts >= baseline * self.config.spread_spike_multiplier
            ):
                mult = self.config.spread_spike_multiplier
                reasons.append(
                    f"Spread spike {spread_pts:.1f} pts >= {mult}x baseline ({baseline:.1f})."
                )
                wide_spread = True
                spread_condition = "SPIKE"
            elif spread_pts >= max_spread * self.config.watch_spread_ratio:
                spread_condition = "ELEVATED"

        # Update rolling state only with valid non-spike samples for baseline stability
        state.tick_count += 1
        state.last_broker_ts = tick.broker_timestamp_utc
        if spread_pts is not None and not wide_spread:
            state.spreads_pts.append(spread_pts)
        if tick.mid_price is not None and tick.mid_price > 0:
            state.mids.append(tick.mid_price)

        # 6. NumPy Volatility & Price Movement
        volatility_pct = 0.0
        price_move_pct = 0.0
        if len(state.mids) >= 2:
            arr = np.fromiter(state.mids, dtype=np.float64)
            mean_p = float(np.mean(arr))
            if mean_p > 0:
                volatility_pct = round(float(np.std(arr) / mean_p * 100.0), 4)
            if arr[0] > 0:
                price_move_pct = round(float((arr[-1] - arr[0]) / arr[0] * 100.0), 4)

        if wide_spread:
            return self._result(
                status=ScannerStatus.WIDE_SPREAD,
                is_tradable=False,
                session=session_label,
                reasons=reasons,
                spread_condition=spread_condition,
                spread_pts=spread_pts,
                baseline=baseline,
                freshness=freshness,
                volatility_pct=volatility_pct,
                price_move_pct=price_move_pct,
                state=state,
            )

        if abs(price_move_pct) >= self.config.abnormal_jump_pct:
            reasons.append(f"Abnormal price jump {price_move_pct:.2f}%.")
            return self._result(
                status=ScannerStatus.WATCH,
                is_tradable=True,
                session=session_label,
                reasons=reasons,
                spread_condition=spread_condition,
                spread_pts=spread_pts,
                baseline=baseline,
                freshness=freshness,
                volatility_pct=volatility_pct,
                price_move_pct=price_move_pct,
                state=state,
            )

        final_status = (
            ScannerStatus.WATCH if spread_condition == "ELEVATED" else ScannerStatus.ACTIVE
        )
        if final_status == ScannerStatus.WATCH:
            reasons.append("Spread elevated above watch ratio.")

        return self._result(
            status=final_status,
            is_tradable=True,
            session=session_label,
            reasons=reasons,
            spread_condition=spread_condition,
            spread_pts=spread_pts,
            baseline=baseline,
            freshness=freshness,
            volatility_pct=volatility_pct,
            price_move_pct=price_move_pct,
            state=state,
        )

    def _max_spread_for_category(self, category: InstrumentCategory) -> float:
        if category == InstrumentCategory.FOREX:
            return self.config.forex_max_spread_points
        if category == InstrumentCategory.CRYPTO:
            return self.config.crypto_max_spread_points
        return self.config.other_max_spread_points

    @staticmethod
    def _result(
        status: ScannerStatus,
        is_tradable: bool,
        session: str,
        reasons: list[str],
        spread_condition: str,
        state: SymbolRollingState,
        spread_pts: float | None = None,
        baseline: float | None = None,
        freshness: float | None = None,
        volatility_pct: float = 0.0,
        price_move_pct: float = 0.0,
    ) -> dict[str, object]:
        return {
            "scanner_status": status,
            "is_tradable": is_tradable,
            "market_session": session,
            "rejection_reasons": reasons,
            "spread_condition": spread_condition,
            "spread_points": spread_pts,
            "spread_baseline_points": round(baseline, 2) if baseline is not None else None,
            "freshness_seconds": round(freshness, 3) if freshness is not None else None,
            "volatility_pct": volatility_pct,
            "price_movement_pct": price_move_pct,
            "tick_updates_count": state.tick_count,
        }
