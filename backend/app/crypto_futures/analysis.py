"""Multi-Timeframe TA, Price Action, SMC & 10-Label Regime Engine (Reuses M03-M08).

Zero duplicate indicator/SMC/pattern math: delegates to existing IndicatorEngine,
SupportResistanceEngine, VolumeProfileEngine, SMCEngine components, and
detect_patterns_for_candles(). All calculations operate on CLOSED candles only.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any

import numpy as np

from app.crypto_futures.models import (
    PROVIDER_ID,
    TF_SECONDS_MAP,
    FuturesCandle,
    FuturesRegime,
    FuturesRegimeResult,
    MTFAnalysisResult,
    TimeframeSnapshot,
)
from app.intelligence.chart_ta.indicators import IndicatorEngine
from app.intelligence.chart_ta.levels import SupportResistanceEngine
from app.intelligence.chart_ta.pattern_scanner import detect_patterns_for_candles
from app.intelligence.order_flow.profile_footprint import VolumeProfileEngine
from app.intelligence.smc_pa.liquidity_sessions import LiquidityEngine, PremiumDiscountEngine
from app.intelligence.smc_pa.models import StructureTier
from app.intelligence.smc_pa.swings_structure import FractalSwingDetector, StructureStateMachine
from app.intelligence.smc_pa.zones import DisplacementDetector, FVGEngine, OrderBlockEngine
from app.market_data.models import DataValidityStatus, NormalizedCandle

REGIME_ELIGIBLE_STRATEGIES: dict[FuturesRegime, list[str]] = {
    FuturesRegime.STRONG_UPTREND: [
        "CF_TREND_FOLLOWING",
        "CF_MOMENTUM",
        "CF_PULLBACK_CONTINUATION",
        "CF_MTF_CONFLUENCE",
        "CF_ORDERFLOW_CONFIRMATION",
    ],
    FuturesRegime.UPTREND: [
        "CF_TREND_FOLLOWING",
        "CF_MOMENTUM",
        "CF_PULLBACK_CONTINUATION",
        "CF_MTF_CONFLUENCE",
        "CF_ORDERFLOW_CONFIRMATION",
    ],
    FuturesRegime.STRONG_DOWNTREND: [
        "CF_TREND_FOLLOWING",
        "CF_MOMENTUM",
        "CF_PULLBACK_CONTINUATION",
        "CF_MTF_CONFLUENCE",
        "CF_ORDERFLOW_CONFIRMATION",
    ],
    FuturesRegime.DOWNTREND: [
        "CF_TREND_FOLLOWING",
        "CF_MOMENTUM",
        "CF_PULLBACK_CONTINUATION",
        "CF_MTF_CONFLUENCE",
        "CF_ORDERFLOW_CONFIRMATION",
    ],
    FuturesRegime.RANGING: [
        "CF_MEAN_REVERSION",
        "CF_RANGE_TRADING",
        "CF_FUNDING_BASIS_MEAN_REV",
    ],
    FuturesRegime.LOW_VOLATILITY: [
        "CF_VOL_EXPANSION",
        "CF_BREAKOUT_RETEST",
        "CF_MEAN_REVERSION",
        "CF_RANGE_TRADING",
    ],
    FuturesRegime.HIGH_VOLATILITY: [
        "CF_VOL_EXPANSION",
        "CF_FUNDING_BASIS_MEAN_REV",
    ],
    FuturesRegime.BREAKOUT: [
        "CF_BREAKOUT_RETEST",
        "CF_MOMENTUM",
        "CF_VOL_EXPANSION",
        "CF_MTF_CONFLUENCE",
    ],
    FuturesRegime.REVERSAL: [
        "CF_FUNDING_BASIS_MEAN_REV",
        "CF_ORDERFLOW_CONFIRMATION",
        "CF_MTF_CONFLUENCE",
    ],
    FuturesRegime.UNCERTAIN: [],  # Do not force signals in uncertain regimes!
}


def futures_to_normalized(candles: list[FuturesCandle]) -> list[NormalizedCandle]:
    out: list[NormalizedCandle] = []
    for c in candles:
        if not c.is_closed:
            continue
        ts = datetime.fromisoformat(c.timestamp_utc.replace("Z", "+00:00")).astimezone(UTC)
        out.append(
            NormalizedCandle(
                broker_symbol=c.symbol,
                internal_symbol=c.symbol,
                timeframe=c.timeframe,
                timestamp_utc=ts,
                open=c.open,
                high=c.high,
                low=c.low,
                close=c.close,
                tick_volume=0,
                real_volume=max(0, int(round(c.volume))),
                data_source=PROVIDER_ID,
                validity_status=DataValidityStatus.VALID,
            )
        )
    return out


def _last_val(series: list[float | None]) -> float | None:
    for v in reversed(series):
        if v is not None and math.isfinite(float(v)):
            return float(v)
    return None


def _safe_r(v: float | None, digits: int = 6) -> float | None:
    if v is None or not math.isfinite(float(v)):
        return None
    return round(float(v), digits)


class FuturesTechnicalAnalyzer:
    """Reuses M03-M08 engines to produce closed-bar TA, SMC, MTF & 10-label Regime outputs."""

    def __init__(self) -> None:
        self.indicators = IndicatorEngine()
        self.sr_engine = SupportResistanceEngine()
        self.vp_engine = VolumeProfileEngine()
        self.swings = FractalSwingDetector()
        self.structure = StructureStateMachine()
        self.displacement = DisplacementDetector(self.indicators)
        self.order_blocks = OrderBlockEngine()
        self.fvg = FVGEngine()
        self.liquidity = LiquidityEngine()
        self.pd_engine = PremiumDiscountEngine()

    def analyze_timeframe(
        self,
        symbol: str,
        timeframe: str,
        raw_candles: list[FuturesCandle],
        *,
        include_smc: bool = True,
        include_patterns: bool = True,
    ) -> tuple[TimeframeSnapshot, list[Any]]:
        closed = [c for c in raw_candles if c.is_closed]
        bars = futures_to_normalized(closed)
        if not bars:
            return TimeframeSnapshot(timeframe=timeframe.upper(), closed_bars=0), []

        tf = timeframe.upper()
        closes = np.array([b.close for b in bars], dtype=np.float64)
        vols = np.array([float(b.real_volume or 0.0) for b in bars], dtype=np.float64)
        last_close = float(closes[-1])

        def ind_last(name: str, params: dict[str, Any] | None = None, key: str = "value") -> float | None:
            try:
                res = self.indicators.calculate(bars, name, params or {})
                return _last_val(res.series.get(key, []))
            except Exception:
                return None

        rsi14 = ind_last("RSI", {"period": 14})
        macd_res = self.indicators.calculate(bars, "MACD", {}) if len(bars) >= 35 else None
        macd = _last_val(macd_res.series.get("value", [])) if macd_res else None
        macd_sig = _last_val(macd_res.series.get("signal", [])) if macd_res else None
        macd_hist = _last_val(macd_res.series.get("histogram", [])) if macd_res else None
        ema9 = ind_last("EMA", {"period": 9})
        ema21 = ind_last("EMA", {"period": 21})
        ema50 = ind_last("EMA", {"period": 50})
        ema200 = ind_last("EMA", {"period": 200}) if len(bars) >= 200 else None
        sma20 = ind_last("SMA", {"period": 20})
        atr14 = ind_last("ATR", {"period": 14})
        natr14 = ind_last("NATR", {"period": 14})
        adx14 = ind_last("ADX", {"period": 14}, key="value") if len(bars) >= 30 else None
        bb_res = self.indicators.calculate(bars, "BOLLINGER_BANDS", {"period": 20, "std": 2.0}) if len(bars) >= 20 else None
        bb_u = _last_val(bb_res.series.get("upper", [])) if bb_res else None
        bb_m = _last_val(bb_res.series.get("value", [])) if bb_res else None
        bb_l = _last_val(bb_res.series.get("lower", [])) if bb_res else None
        bb_w = ((bb_u - bb_l) / bb_m * 100.0) if (bb_u and bb_l and bb_m and bb_m > 0) else None
        vwap = ind_last("VWAP", {})
        st_res = self.indicators.calculate(bars, "STOCHASTIC", {"k": 14, "d": 3}) if len(bars) >= 20 else None
        stoch_k = _last_val(st_res.series.get("value", [])) if st_res else None
        stoch_d = _last_val(st_res.series.get("d", [])) if st_res else None
        mom10 = ind_last("MOMENTUM", {"period": 10})

        # Relative Volume (RVOL): latest closed bar vs prior 20-bar mean
        rvol: float | None = None
        if len(vols) >= 21:
            avg20 = float(np.mean(vols[-21:-1]))
            if avg20 > 0:
                rvol = round(float(vols[-1] / avg20), 3)

        # Realized annualized volatility from log returns
        rvol_ann: float | None = None
        if len(closes) >= 22:
            rets = np.diff(np.log(np.maximum(closes[-50:], 1e-12)))
            sd = float(np.std(rets, ddof=1))
            bars_per_year = (365.0 * 86400.0) / float(TF_SECONDS_MAP.get(tf, 3600))
            rvol_ann = round(sd * math.sqrt(bars_per_year) * 100.0, 2)

        # Volume Profile (M08) — VolumeProfileEngine reads `tick_volume`, so pass real exchange volume locally
        poc = vah = val = None
        try:
            vp_bars = [b.model_copy(update={"tick_volume": b.real_volume}) for b in bars[-120:]]
            vp = self.vp_engine.build(symbol, vp_bars, profile_type="FIXED_RANGE")
            poc, vah, val = vp.poc, vp.vah, vp.val
        except Exception:
            pass

        # Support & Resistance (M03-M04)
        sup_px = res_px = None
        try:
            sups, ress = self.sr_engine.detect_zones(bars[-150:], swing_window=3, tolerance_pct=0.003, min_touches=2)
            below = [z.price_level for z in sups if z.price_level <= last_close]
            above = [z.price_level for z in ress if z.price_level >= last_close]
            sup_px = max(below) if below else (sups[0].price_level if sups else None)
            res_px = min(above) if above else (ress[0].price_level if ress else None)
        except Exception:
            pass

        # Trend classification (strictly deterministic from closed-bar EMAs + MACD)
        bull_pts = bear_pts = 0
        if ema9 and ema21:
            bull_pts += int(ema9 > ema21)
            bear_pts += int(ema9 < ema21)
        if ema21 and ema50:
            bull_pts += int(ema21 > ema50)
            bear_pts += int(ema21 < ema50)
        if ema50 and last_close:
            bull_pts += int(last_close > ema50)
            bear_pts += int(last_close < ema50)
        if macd_hist is not None:
            bull_pts += int(macd_hist > 0)
            bear_pts += int(macd_hist < 0)
        if bull_pts >= 3 and bull_pts > bear_pts:
            trend = "BULLISH"
        elif bear_pts >= 3 and bear_pts > bull_pts:
            trend = "BEARISH"
        else:
            trend = "NEUTRAL"

        # SMC / Price Action (M05-M06)
        smc_summary: dict[str, Any] = {}
        struct_label = "NEUTRAL"
        if include_smc and len(bars) >= 30:
            try:
                disp = self.displacement.detect(bars)
                disp_idx = {d.candle_index for d in disp}
                ext_sw = self.swings.detect(bars, tier=StructureTier.EXTERNAL, left=4, right=4)
                ext_st = self.structure.analyze(bars, ext_sw, tier=StructureTier.EXTERNAL, displacement_indices=disp_idx)
                obs, brks, _mits = self.order_blocks.detect_order_blocks(bars, ext_st["events"], tier=StructureTier.EXTERNAL)  # type: ignore[arg-type]
                fvgs, _ifvgs = self.fvg.detect(bars)
                pools = self.liquidity.map_pools(bars, ext_sw)
                pools, sweeps = self.liquidity.detect_sweeps(bars, pools, displacement_indices=disp_idx)
                pd_res = self.pd_engine.calculate(bars, ext_sw, tier=StructureTier.EXTERNAL)

                def _ev(x: Any) -> str:
                    return x.value if hasattr(x, "value") else str(x)

                active_obs = [z for z in obs if _ev(z.mitigation_state) != "INVALIDATED"]
                active_fvgs = [z for z in fvgs if _ev(z.mitigation_state) != "INVALIDATED"]
                eqh = sum(1 for p in pools if "HIGH" in str(p.pool_type).upper() or "EQH" in str(p.pool_type).upper())
                eql = sum(1 for p in pools if "LOW" in str(p.pool_type).upper() or "EQL" in str(p.pool_type).upper())
                events = ext_st.get("events", [])
                bos_ev = [e for e in events if _ev(e.event_type) == "BOS"]
                choch_ev = [e for e in events if _ev(e.event_type) == "CHOCH"]
                struct_label = _ev(ext_st["trend"])
                # Explicit HH/HL/LH/LL sequence from external swings
                highs_s = [s.price for s in ext_sw if "HIGH" in _ev(s.swing_type)][-2:]
                lows_s = [s.price for s in ext_sw if "LOW" in _ev(s.swing_type)][-2:]
                hh_hl = []
                if len(highs_s) == 2:
                    hh_hl.append("HH" if highs_s[1] > highs_s[0] else "LH")
                if len(lows_s) == 2:
                    hh_hl.append("HL" if lows_s[1] > lows_s[0] else "LL")

                smc_summary = {
                    "external_trend": struct_label,
                    "swing_structure": "/".join(hh_hl) if hh_hl else "FORMING",
                    "bos_count": len(bos_ev),
                    "latest_bos": (
                        {"direction": _ev(bos_ev[-1].direction), "price": bos_ev[-1].broken_level, "timestamp_utc": bos_ev[-1].event_timestamp_utc.isoformat()}
                        if bos_ev else None
                    ),
                    "choch_count": len(choch_ev),
                    "latest_choch": (
                        {"direction": _ev(choch_ev[-1].direction), "price": choch_ev[-1].broken_level, "timestamp_utc": choch_ev[-1].event_timestamp_utc.isoformat()}
                        if choch_ev else None
                    ),
                    "active_order_blocks": len(active_obs),
                    "latest_ob": (
                        {"direction": _ev(active_obs[-1].direction), "low": active_obs[-1].lower_price, "high": active_obs[-1].upper_price, "state": _ev(active_obs[-1].mitigation_state), "timestamp_utc": active_obs[-1].created_at_utc.isoformat()}
                        if active_obs else None
                    ),
                    "active_fvgs": len(active_fvgs),
                    "latest_fvg": (
                        {"direction": _ev(active_fvgs[-1].direction), "low": active_fvgs[-1].lower_price, "high": active_fvgs[-1].upper_price, "state": _ev(active_fvgs[-1].mitigation_state), "timestamp_utc": active_fvgs[-1].created_at_utc.isoformat()}
                        if active_fvgs else None
                    ),
                    "breaker_blocks": len(brks),
                    "eqh_pools": eqh,
                    "eql_pools": eql,
                    "liquidity_sweeps": len(sweeps),
                    "latest_sweep": (
                        {"side": str(sweeps[-1].side), "price": sweeps[-1].liquidity_level, "timestamp_utc": sweeps[-1].event_timestamp_utc.isoformat()}
                        if sweeps else None
                    ),
                    "premium_discount_zone": str(pd_res.current_zone) if pd_res else None,
                    "disclaimer": "Order blocks and FVG zones are OHLCV-derived price structures, not verified institutional orders.",
                }
            except Exception as exc:
                smc_summary = {"error": str(exc)[:140]}

        # Patterns (reuses M03-M06 ChartFormation + Candlestick + SMC scanner)
        pat_records: list[Any] = []
        pat_names: list[str] = []
        if include_patterns and len(bars) >= 20:
            try:
                pat_records = detect_patterns_for_candles(
                    instrument=symbol.upper(),
                    market="CRYPTO_FUTURES",
                    provider=PROVIDER_ID,
                    timeframe=tf,
                    candles=bars[-150:],
                    stale_data=False,
                    volume_type="EXCHANGE_FUTURES_CONTRACTS",
                )
                pat_names = [f"{p.pattern_name}:{p.direction}:{p.confirmation_status}" for p in pat_records if p.confirmation_status == "CONFIRMED"][:12]
            except Exception:
                pat_records = []

        snap = TimeframeSnapshot(
            timeframe=tf,
            closed_bars=len(bars),
            latest_closed_utc=bars[-1].timestamp_utc.isoformat(),
            trend=trend,
            structure=struct_label,
            rsi14=_safe_r(rsi14, 2),
            macd=_safe_r(macd, 6),
            macd_signal=_safe_r(macd_sig, 6),
            macd_hist=_safe_r(macd_hist, 6),
            ema9=_safe_r(ema9, 6),
            ema21=_safe_r(ema21, 6),
            ema50=_safe_r(ema50, 6),
            ema200=_safe_r(ema200, 6),
            sma20=_safe_r(sma20, 6),
            atr14=_safe_r(atr14, 6),
            natr14=_safe_r(natr14, 4),
            adx14=_safe_r(adx14, 2),
            bb_upper=_safe_r(bb_u, 6),
            bb_middle=_safe_r(bb_m, 6),
            bb_lower=_safe_r(bb_l, 6),
            bb_width_pct=_safe_r(bb_w, 3),
            vwap=_safe_r(vwap, 6),
            stoch_k=_safe_r(stoch_k, 2),
            stoch_d=_safe_r(stoch_d, 2),
            momentum10=_safe_r(mom10, 6),
            relative_volume=rvol,
            realized_vol_ann_pct=rvol_ann,
            poc=_safe_r(poc, 6),
            vah=_safe_r(vah, 6),
            val=_safe_r(val, 6),
            nearest_support=_safe_r(sup_px, 6),
            nearest_resistance=_safe_r(res_px, 6),
            last_close=_safe_r(last_close, 6),
            confirmed_patterns=pat_names,
            smc_summary=smc_summary,
        )
        return snap, pat_records

    @staticmethod
    def _group_direction(snaps: list[TimeframeSnapshot]) -> str:
        if not snaps:
            return "NEUTRAL"
        bull = sum(1 for s in snaps if s.trend == "BULLISH")
        bear = sum(1 for s in snaps if s.trend == "BEARISH")
        if bull > bear and bull >= max(1, len(snaps) // 2 + (len(snaps) % 2)):
            return "BULLISH"
        if bear > bull and bear >= max(1, len(snaps) // 2 + (len(snaps) % 2)):
            return "BEARISH"
        return "NEUTRAL"

    def build_mtf(self, symbol: str, tf_map: dict[str, TimeframeSnapshot]) -> MTFAnalysisResult:
        htf = [tf_map[k] for k in ("W1", "D1", "H4") if k in tf_map and tf_map[k].closed_bars > 0]
        itf = [tf_map[k] for k in ("H1", "M30") if k in tf_map and tf_map[k].closed_bars > 0]
        ltf = [tf_map[k] for k in ("M15", "M5", "M1") if k in tf_map and tf_map[k].closed_bars > 0]

        hd = self._group_direction(htf)
        id_ = self._group_direction(itf)
        ld = self._group_direction(ltf)

        dirs = [d for d in (hd, id_, ld) if d != "NEUTRAL"]
        evaluated = [s for s in tf_map.values() if s.closed_bars > 0]
        if hd == id_ == ld and hd in ("BULLISH", "BEARISH"):
            overall = f"{hd}_ALIGNED"
            conflicting = False
            aligned = sum(1 for s in evaluated if s.trend == hd)
            ready = True
            note = f"Top-down alignment across HTF/ITF/LTF ({hd})."
        elif hd in ("BULLISH", "BEARISH") and id_ == hd and ld != ("BEARISH" if hd == "BULLISH" else "BULLISH"):
            overall = f"{hd}_ALIGNED"
            conflicting = ld == "NEUTRAL"
            aligned = sum(1 for s in evaluated if s.trend == hd)
            ready = ld == hd
            note = f"HTF & ITF {hd}; LTF trigger is {ld}."
        elif len(set(dirs)) > 1:
            overall = "MIXED"
            conflicting = True
            aligned = max(
                sum(1 for s in evaluated if s.trend == "BULLISH"),
                sum(1 for s in evaluated if s.trend == "BEARISH"),
            )
            ready = False
            note = f"Conflicting directions: HTF={hd}, ITF={id_}, LTF={ld}."
        else:
            overall = "NEUTRAL"
            conflicting = False
            aligned = 0
            ready = False
            note = f"No clear directional alignment (HTF={hd}, ITF={id_}, LTF={ld})."

        return MTFAnalysisResult(
            symbol=symbol.upper(),
            higher_tf_direction=hd,
            intermediate_tf_direction=id_,
            lower_tf_direction=ld,
            overall_alignment=overall,
            conflicting=conflicting,
            aligned_count=aligned,
            evaluated_count=len(evaluated),
            entry_trigger_ready=ready,
            entry_trigger_note=note,
            timeframes=tf_map,
        )

    def classify_regime(
        self,
        symbol: str,
        timeframe: str,
        raw_candles: list[FuturesCandle],
        snap: TimeframeSnapshot,
    ) -> FuturesRegimeResult:
        """Classify instrument into one of the exact 10 requested Futures regimes."""
        closed = [c for c in raw_candles if c.is_closed]
        if len(closed) < 40:
            return FuturesRegimeResult(
                symbol=symbol.upper(),
                timeframe=timeframe.upper(),
                regime=FuturesRegime.UNCERTAIN,
                reasons=["Insufficient closed bars (<40) for regime classification."],
            )
        closes = np.array([c.close for c in closed], dtype=np.float64)
        highs = np.array([c.high for c in closed], dtype=np.float64)
        lows = np.array([c.low for c in closed], dtype=np.float64)

        # ATR series for percentile & volatility expansion ratio
        prev_c = np.roll(closes, 1)
        prev_c[0] = closes[0]
        tr = np.maximum(highs - lows, np.maximum(np.abs(highs - prev_c), np.abs(lows - prev_c)))
        atr14_val = float(np.mean(tr[-14:]))
        atr_base = float(np.mean(tr[-50:])) if len(tr) >= 50 else atr14_val
        vol_exp = atr14_val / atr_base if atr_base > 0 else 1.0
        # Empirical ATR percentile over rolling 14-bar windows (last 60 bars)
        win_atrs = [float(np.mean(tr[max(0, i - 13) : i + 1])) for i in range(14, len(tr))]
        atr_pct = (sum(1 for a in win_atrs if a <= atr14_val) / len(win_atrs)) if win_atrs else 0.5

        # EMA slope % over 5 bars
        ema_slope_pct = 0.0
        if len(closes) >= 26:
            k = 2.0 / 22.0
            ema = np.empty_like(closes)
            ema[0] = closes[0]
            for i in range(1, len(closes)):
                ema[i] = k * closes[i] + (1.0 - k) * ema[i - 1]
            ema_slope_pct = ((ema[-1] - ema[-6]) / max(ema[-6], 1e-12)) * 100.0

        # Kaufman efficiency ratio (last 10 bars)
        net_chg = abs(closes[-1] - closes[-11])
        path_chg = float(np.sum(np.abs(np.diff(closes[-11:]))))
        eff = net_chg / path_chg if path_chg > 0 else 0.0

        adx = snap.adx14 if snap.adx14 is not None else 0.0
        rvol = snap.relative_volume if snap.relative_volume is not None else 1.0

        # Breakout proximity vs prior 20 closed highs/lows
        prior_hi = float(np.max(highs[-21:-1]))
        prior_lo = float(np.min(lows[-21:-1]))
        broke_out = closes[-1] > prior_hi or closes[-1] < prior_lo

        # Reversal check: slope contradicts recent 3-bar impulse or CHoCH occurred recently
        mom3 = ((closes[-1] - closes[-4]) / max(closes[-4], 1e-12)) * 100.0
        reversal_sig = (ema_slope_pct > 0.35 and mom3 < -0.65) or (ema_slope_pct < -0.35 and mom3 > 0.65)

        reasons: list[str] = []
        if vol_exp >= 1.55 and atr_pct >= 0.85:
            reg = FuturesRegime.HIGH_VOLATILITY
            reasons.append(f"ATR expansion {vol_exp:.2f}x >= 1.55 and percentile {atr_pct:.2f} >= 0.85.")
        elif broke_out and vol_exp >= 1.10 and (rvol >= 1.15 or eff >= 0.35):
            reg = FuturesRegime.BREAKOUT
            reasons.append(f"Closed beyond 20-bar channel with vol_exp={vol_exp:.2f}x, rvol={rvol:.2f}, eff={eff:.2f}.")
        elif adx >= 28.0 and ema_slope_pct > 0.25 and eff >= 0.35:
            reg = FuturesRegime.STRONG_UPTREND
            reasons.append(f"ADX={adx:.1f}>=28, slope=+{ema_slope_pct:.2f}%, efficiency={eff:.2f}.")
        elif adx >= 20.0 and ema_slope_pct > 0.10 and snap.trend == "BULLISH":
            reg = FuturesRegime.UPTREND
            reasons.append(f"ADX={adx:.1f}>=20, slope=+{ema_slope_pct:.2f}%, EMA/MACD bullish.")
        elif adx >= 28.0 and ema_slope_pct < -0.25 and eff >= 0.35:
            reg = FuturesRegime.STRONG_DOWNTREND
            reasons.append(f"ADX={adx:.1f}>=28, slope={ema_slope_pct:.2f}%, efficiency={eff:.2f}.")
        elif adx >= 20.0 and ema_slope_pct < -0.10 and snap.trend == "BEARISH":
            reg = FuturesRegime.DOWNTREND
            reasons.append(f"ADX={adx:.1f}>=20, slope={ema_slope_pct:.2f}%, EMA/MACD bearish.")
        elif reversal_sig:
            reg = FuturesRegime.REVERSAL
            reasons.append(f"Slope ({ema_slope_pct:.2f}%) diverging sharply from 3-bar impulse ({mom3:.2f}%).")
        elif atr_pct <= 0.25 and adx < 19.0:
            reg = FuturesRegime.LOW_VOLATILITY
            reasons.append(f"Volatility compression: ATR percentile {atr_pct:.2f} <= 0.25 and ADX={adx:.1f}.")
        elif adx < 20.0 and eff < 0.30:
            reg = FuturesRegime.RANGING
            reasons.append(f"Low directional strength: ADX={adx:.1f} < 20 and efficiency={eff:.2f} < 0.30.")
        else:
            reg = FuturesRegime.UNCERTAIN
            reasons.append(f"Mixed regime signals: ADX={adx:.1f}, slope={ema_slope_pct:.2f}%, eff={eff:.2f}, vol_exp={vol_exp:.2f}x.")

        return FuturesRegimeResult(
            symbol=symbol.upper(),
            timeframe=timeframe.upper(),
            regime=reg,
            adx14=_safe_r(adx, 2),
            atr_percentile=_safe_r(atr_pct, 3),
            ema_slope_pct=_safe_r(ema_slope_pct, 4),
            trend_efficiency=_safe_r(eff, 3),
            vol_expansion_ratio=_safe_r(vol_exp, 3),
            relative_volume=_safe_r(rvol, 3),
            eligible_strategy_families=list(REGIME_ELIGIBLE_STRATEGIES.get(reg, [])),
            reasons=reasons,
        )
