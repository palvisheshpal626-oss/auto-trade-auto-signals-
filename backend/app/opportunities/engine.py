"""Global Best Trade Opportunity Engine (M02 + M03-M06 + M11 + M12-M14 + M18)."""

from __future__ import annotations

import asyncio
import math
import uuid
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from loguru import logger

from app.opportunities.models import (
    GlobalScanResult,
    OpportunityCandidate,
    ScoringWeights,
    SignalClassification,
    SignalLifecycleState,
    TimeframeAnalysis,
    TrackedSignalRecord,
)

TIMEFRAMES_ANALYZED = ["M5", "M15", "M30", "H1", "H4", "D1"]


def _ema(values: list[float], period: int) -> float | None:
    if len(values) < period or period < 1:
        return None
    k = 2.0 / (period + 1.0)
    val = sum(values[:period]) / period
    for v in values[period:]:
        val = v * k + val * (1.0 - k)
    return val


def _rsi(closes: list[float], period: int = 14) -> float | None:
    if len(closes) <= period:
        return None
    gains = 0.0
    losses = 0.0
    for i in range(1, period + 1):
        d = closes[i] - closes[i - 1]
        if d >= 0:
            gains += d
        else:
            losses -= d
    ag = gains / period
    al = losses / period
    for i in range(period + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        ag = (ag * (period - 1) + (d if d > 0 else 0.0)) / period
        al = (al * (period - 1) + (-d if d < 0 else 0.0)) / period
    if al == 0:
        return 100.0
    return 100.0 - (100.0 / (1.0 + ag / al))


def _atr(candles: list[Any], period: int = 14) -> float | None:
    if len(candles) <= period:
        return None
    trs: list[float] = []
    for i in range(1, len(candles)):
        h = float(candles[i].high)
        lo = float(candles[i].low)
        pc = float(candles[i - 1].close)
        trs.append(max(h - lo, abs(h - pc), abs(lo - pc)))
    val = sum(trs[:period]) / period
    for tr in trs[period:]:
        val = (val * (period - 1) + tr) / period
    return val


class GlobalOpportunityEngine:
    """Scans all eligible markets, analyzes MTF + AI + Strategies, ranks & selects best trade."""

    def __init__(self, services_ref: Any) -> None:
        self.services = services_ref
        self.weights = ScoringWeights()
        self.latest_scan: GlobalScanResult | None = None
        self.scan_history: list[GlobalScanResult] = []
        self.tracked_signals: list[TrackedSignalRecord] = []
        self.signal_ttl_minutes: int = 120
        self.min_rr: float = 1.3
        self.max_spread_points: float = 80.0
        self._task: asyncio.Task[None] | None = None
        self._running = False
        self._scan_lock = asyncio.Lock()

        from app.opportunities.hunter import OpportunityHunterConfig, OpportunityHunterState
        self.hunter_config = OpportunityHunterConfig()
        self.hunter_state = OpportunityHunterState.INITIALIZING
        self.hunter_heartbeat_utc: str | None = None
        self.last_hunter_scan_utc: str | None = None
        self.next_hunter_scan_utc: str | None = None
        self.hunter_status_banner: str = "WAITING FOR A VALIDATED 80%+ OPPORTUNITY"
        self.qualified_80pct_candidate: dict[str, Any] | None = None
        self.hunter_gate_evaluations: list[dict[str, Any]] = []

    def _analyze_timeframe(self, symbol: str, tf: str) -> TimeframeAnalysis:
        try:
            candles = self.services.chart_ta.get_candles(symbol, tf, count=120)
        except Exception:
            candles = []
        if len(candles) < 55:
            return TimeframeAnalysis(timeframe=tf, available=False)

        closes = [float(c.close) for c in candles]
        ema20 = _ema(closes, 20)
        ema50 = _ema(closes, 50)
        ema12 = _ema(closes, 12)
        ema26 = _ema(closes, 26)
        rsi_val = _rsi(closes, 14)
        atr_val = _atr(candles, 14)
        macd_hist = (ema12 - ema26) if (ema12 is not None and ema26 is not None) else None
        last_close = closes[-1]

        direction = "NEUTRAL"
        aligned = False
        if ema20 is not None and ema50 is not None:
            if last_close > ema20 > ema50:
                direction = "BULLISH"
                aligned = True
            elif last_close < ema20 < ema50:
                direction = "BEARISH"
                aligned = True
            elif ema20 > ema50:
                direction = "BULLISH"
            elif ema20 < ema50:
                direction = "BEARISH"

        return TimeframeAnalysis(
            timeframe=tf,
            available=True,
            direction=direction,
            ema_aligned=aligned,
            rsi=round(rsi_val, 2) if rsi_val is not None else None,
            macd_hist=round(macd_hist, 6) if macd_hist is not None else None,
            atr=round(atr_val, 6) if atr_val is not None else None,
            close=last_close,
        )

    def _compute_sl_tp_and_size(
        self,
        symbol: str,
        direction: str,
        entry_px: float,
        atr_val: float,
    ) -> dict[str, Any]:
        mt5 = self.services.execution.mt5
        sym_info = mt5.symbol_info(symbol) if mt5 is not None else None
        acct = mt5.get_account_info() if mt5 is not None else None

        digits = int(getattr(sym_info, "digits", 5) or 5)
        tick_size = float(getattr(sym_info, "trade_tick_size", 0.0) or 0.0)
        tick_val = float(getattr(sym_info, "trade_tick_value", 0.0) or 0.0)
        vol_min = float(getattr(sym_info, "volume_min", 0.01) or 0.01)
        vol_max = float(getattr(sym_info, "volume_max", 100.0) or 100.0)
        vol_step = float(getattr(sym_info, "volume_step", 0.01) or 0.01)
        currency = str(
            (acct.get("currency") if isinstance(acct, dict) else getattr(acct, "currency", "USD"))
            or "USD"
        )
        equity = float(
            (acct.get("equity") if isinstance(acct, dict) else getattr(acct, "equity", 0.0)) or 0.0
        )
        free_margin = float(
            (
                acct.get("margin_free")
                if isinstance(acct, dict)
                else getattr(acct, "margin_free", equity)
            )
            or equity
        )

        point = float(getattr(sym_info, "point", 0.00001) or 0.00001)
        pip_size = point * 10.0 if digits in (3, 5) else point
        stops_level = float(getattr(sym_info, "trade_stops_level", 0) or 0) * point
        freeze_level = float(getattr(sym_info, "trade_freeze_level", 0) or 0) * point
        min_stop_dist = max(stops_level, freeze_level, 6.0 * pip_size)
        sl_dist = max(atr_val * 1.5, entry_px * 0.0005, min_stop_dist)
        if direction == "BUY":
            sl = round(entry_px - sl_dist, digits)
            tp1 = round(entry_px + sl_dist * 1.5, digits)
            tp2 = round(entry_px + sl_dist * 2.5, digits)
            tp3 = round(entry_px + sl_dist * 3.5, digits)
        else:
            sl = round(entry_px + sl_dist, digits)
            tp1 = round(entry_px - sl_dist * 1.5, digits)
            tp2 = round(entry_px - sl_dist * 2.5, digits)
            tp3 = round(entry_px - sl_dist * 3.5, digits)

        # Enforce strict directional SL/TP invariants
        if direction == "BUY" and not (sl < entry_px < tp1):
            return {"sl": 0.0, "tp1": 0.0, "tp2": 0.0, "tp3": 0.0, "rr": 0.0, "lots": 0.0, "risk_amt": 0.0, "reward_amt": 0.0, "reward_tp1": 0.0, "reward_tp2": 0.0, "reward_tp3": 0.0, "estimated_margin": None, "free_margin": round(free_margin, 2), "total_exposure": 0.0, "currency": currency, "zone_low": entry_px, "zone_high": entry_px}
        if direction == "SELL" and not (tp1 < entry_px < sl):
            return {"sl": 0.0, "tp1": 0.0, "tp2": 0.0, "tp3": 0.0, "rr": 0.0, "lots": 0.0, "risk_amt": 0.0, "reward_amt": 0.0, "reward_tp1": 0.0, "reward_tp2": 0.0, "reward_tp3": 0.0, "estimated_margin": None, "free_margin": round(free_margin, 2), "total_exposure": 0.0, "currency": currency, "zone_low": entry_px, "zone_high": entry_px}

        rr = round(abs(tp2 - entry_px) / max(abs(entry_px - sl), 1e-9), 2)
        risk_pct = float(self.services.risk_engine.settings.max_risk_per_trade_pct)
        fm = getattr(self.services, "fund_manager", None)
        if fm is not None and getattr(fm, "risk_profile", None) is not None:
            risk_pct = min(risk_pct, float(fm.risk_profile.risk_per_trade_pct))
        risk_budget = equity * (risk_pct / 100.0) if equity > 0 else 0.0

        lots = vol_min
        risk_amt = 0.0
        reward_amt = 0.0
        est_margin: float | None = None
        if tick_size > 0 and tick_val > 0 and risk_budget > 0:
            ticks_to_sl = sl_dist / tick_size
            risk_per_lot = ticks_to_sl * tick_val
            if risk_per_lot > 0:
                raw_lots = risk_budget / risk_per_lot
                steps = max(1, math.floor(raw_lots / vol_step))
                lots = round(min(vol_max, max(vol_min, steps * vol_step)), 4)
                risk_amt = round(lots * risk_per_lot, 2)

        if mt5 is not None and hasattr(mt5, "get_trade_constants"):
            try:
                consts = mt5.get_trade_constants()
                act = consts["ORDER_TYPE_BUY"] if direction == "BUY" else consts["ORDER_TYPE_SELL"]
                if hasattr(mt5, "order_calc_margin"):
                    cm1 = mt5.order_calc_margin(act, symbol, 1.0, entry_px)
                    if isinstance(cm1, (int, float)) and float(cm1) > 0 and free_margin > 0:
                        max_margin_budget = free_margin * 0.25
                        if float(cm1) * lots > max_margin_budget:
                            max_steps = max(0, math.floor((max_margin_budget / float(cm1)) / vol_step))
                            if max_steps * vol_step >= vol_min:
                                lots = round(max_steps * vol_step, 4)
                if hasattr(mt5, "order_calc_profit"):
                    calc_p = mt5.order_calc_profit(act, symbol, lots, entry_px, sl)
                    if isinstance(calc_p, (int, float)) and abs(float(calc_p)) > 0:
                        risk_amt = round(abs(float(calc_p)), 2)
                if hasattr(mt5, "order_calc_margin"):
                    cm = mt5.order_calc_margin(act, symbol, lots, entry_px)
                    if isinstance(cm, (int, float)) and float(cm) > 0:
                        est_margin = round(float(cm), 2)
            except Exception as exc:
                logger.warning("MT5 margin/profit calc error for {}: {}", symbol, exc)

        # Reject if minimum lot exceeds authorized risk budget or free margin
        if risk_budget > 0 and risk_amt > risk_budget * 1.15:
            risk_amt = 0.0
        if est_margin is not None and free_margin > 0 and est_margin > free_margin * 0.85:
            risk_amt = 0.0

        reward_amt = round(risk_amt * rr, 2) if risk_amt > 0 else 0.0
        reward_tp1 = round(risk_amt * 1.5, 2) if risk_amt > 0 else 0.0
        reward_tp2 = round(risk_amt * 2.5, 2) if risk_amt > 0 else 0.0
        reward_tp3 = round(risk_amt * 3.5, 2) if risk_amt > 0 else 0.0
        contract_size = float(getattr(sym_info, "trade_contract_size", 100000.0) or 100000.0)
        total_exposure = round(lots * contract_size * entry_px, 2)

        return {
            "sl": sl,
            "tp1": tp1,
            "tp2": tp2,
            "tp3": tp3,
            "rr": rr,
            "lots": lots,
            "risk_amt": risk_amt,
            "reward_amt": reward_amt,
            "reward_tp1": reward_tp1,
            "reward_tp2": reward_tp2,
            "reward_tp3": reward_tp3,
            "estimated_margin": est_margin,
            "free_margin": round(free_margin, 2),
            "total_exposure": total_exposure,
            "currency": currency,
            "zone_low": round(entry_px - atr_val * 0.2, digits),
            "zone_high": round(entry_px + atr_val * 0.2, digits),
        }

    def _classify_signal(self, direction: str, score: float) -> SignalClassification:
        if direction == "BUY":
            if score >= 78.0:
                return SignalClassification.STRONG_BUY
            if score >= 62.0:
                return SignalClassification.BUY
            if score >= 50.0:
                return SignalClassification.WEAK_BUY
            return SignalClassification.WAIT
        if direction == "SELL":
            if score >= 78.0:
                return SignalClassification.STRONG_SELL
            if score >= 62.0:
                return SignalClassification.SELL
            if score >= 50.0:
                return SignalClassification.WEAK_SELL
            return SignalClassification.WAIT
        return SignalClassification.WAIT

    async def scan_all_markets(
        self,
        primary_timeframe: str = "M15",
        max_candidates: int = 30,
        refresh_scanner: bool = True,
    ) -> GlobalScanResult:
        """Scan all eligible markets (serialized via single-flight lock)."""
        async with self._scan_lock:
            return await self._scan_all_markets_locked(
                primary_timeframe=primary_timeframe,
                max_candidates=max_candidates,
                refresh_scanner=refresh_scanner,
            )

    async def _scan_all_markets_locked(
        self,
        primary_timeframe: str = "M15",
        max_candidates: int = 30,
        refresh_scanner: bool = True,
    ) -> GlobalScanResult:
        """Scan all eligible markets, evaluate MTF + M12-M14 + M11 + M18, and rank."""
        scan_id = f"gscan-{uuid.uuid4().hex[:8]}"
        last_ref = getattr(self, "_last_scanner_refresh_ts", 0.0)
        import time as _time
        if refresh_scanner and (
            self.services.scanner.get_overview().total_scanned == 0
            or (_time.monotonic() - last_ref) >= 55.0
        ):
            try:
                await self.services.scanner.run_scan_cycle()
                self._last_scanner_refresh_ts = _time.monotonic()
            except Exception as exc:
                logger.warning("Scanner cycle warning during global scan: %s", exc)

        ov = self.services.scanner.get_overview()
        _, all_snaps = self.services.scanner.query_snapshots(limit=5000)

        # Rotate starting offset across snapshots so continuous cycles cover the full universe
        if all_snaps:
            rot = getattr(self, "_scan_rotation_offset", 0) % len(all_snaps)
            all_snaps = all_snaps[rot:] + all_snaps[:rot]
            self._scan_rotation_offset = (rot + max_candidates) % len(all_snaps)

        eligible_list: list[OpportunityCandidate] = []
        rejected_list: list[OpportunityCandidate] = []

        # News lockout check from M10
        macro_lockouts: list[str] = []
        try:
            lock_res = self.services.news_macro.get_active_lockouts()
            macro_lockouts = [str(x.get("currency", "")) for x in lock_res if x.get("active")]
        except Exception:
            macro_lockouts = []

        evaluated_count = 0
        for idx, snap in enumerate(all_snaps):
            if idx > 0 and idx % 40 == 0:
                await asyncio.sleep(0)
            sym = snap.broker_symbol
            cat = snap.category.value

            # Pre-filter untradeable / closed / stale / wide-spread
            pre_rejects: list[str] = []
            if not snap.is_tradable:
                raw_reasons = (
                    getattr(snap, "rejection_reasons", None)
                    or getattr(snap, "exclusion_reasons", None)
                    or []
                )
                excl = ", ".join(raw_reasons) or "not tradable"
                snap_st = getattr(
                    getattr(snap, "scanner_status", None) or getattr(snap, "status", None),
                    "value",
                    "UNAVAILABLE",
                )
                pre_rejects.append(f"Scanner marked {snap_st}: {excl}")
            if snap.bid is None or snap.ask is None or snap.bid <= 0:
                pre_rejects.append("Missing live Bid/Ask quote")
            if snap.spread_points is not None and snap.spread_points > self.max_spread_points:
                pre_rejects.append(
                    f"Spread {snap.spread_points:.1f} pts > {self.max_spread_points} pts"
                )
            if any(ccy and ccy in sym.upper() for ccy in macro_lockouts):
                pre_rejects.append(
                    f"High-impact M10 news lockout active ({','.join(macro_lockouts)})"
                )

            if pre_rejects:
                rejected_list.append(
                    OpportunityCandidate(
                        symbol=sym,
                        category=cat,
                        direction="WAIT",
                        signal_class=SignalClassification.WAIT,
                        timeframe=primary_timeframe,
                        score=0.0,
                        selected_strategy="NONE",
                        spread_points=snap.spread_points,
                        rejected=True,
                        qualification_status="REJECTED_CANDIDATE",
                        qualification_reasons=pre_rejects,
                        rejection_reasons=pre_rejects,
                    )
                )
                continue

            if evaluated_count >= max_candidates:
                continue
            evaluated_count += 1
            await asyncio.sleep(0.01)

            # Multi-timeframe analysis (offload sync CPU/MT5 work so FastAPI event loop stays responsive)
            tf_results = await asyncio.to_thread(
                lambda s=sym: [self._analyze_timeframe(s, tf) for tf in TIMEFRAMES_ANALYZED]
            )
            primary_candles = await asyncio.to_thread(
                self.services.chart_ta.get_candles, sym, primary_timeframe, 120
            )
            if len(primary_candles) < 60:
                rejected_list.append(
                    OpportunityCandidate(
                        symbol=sym,
                        category=cat,
                        direction="WAIT",
                        signal_class=SignalClassification.WAIT,
                        timeframe=primary_timeframe,
                        score=0.0,
                        selected_strategy="NONE",
                        timeframe_details=tf_results,
                        spread_points=snap.spread_points,
                        rejected=True,
                        qualification_status="REJECTED_CANDIDATE",
                        qualification_reasons=[
                            f"Insufficient candles ({len(primary_candles)} < 60) "
                            f"on {primary_timeframe}"
                        ],
                        rejection_reasons=[
                            f"Insufficient candles ({len(primary_candles)} < 60) "
                            f"on {primary_timeframe}"
                        ],
                    )
                )
                continue

            # M12-M14 Strategy Voting
            vote, intent = await self.services.strategies.evaluate_voting(
                sym, timeframe=primary_timeframe, candles=primary_candles
            )
            direction = intent.direction.value
            intent_conf = float(
                getattr(intent, "confidence", None)
                or getattr(intent, "calibrated_confidence", None)
                or getattr(vote, "confidence", None)
                or 0.0
            )
            supp_strats = list(
                getattr(vote, "supporting_strategies", None)
                or getattr(vote, "contributing_strategies", None)
                or []
            )
            strat_id = supp_strats[0] if supp_strats else "ENSEMBLE"
            raw_contribs = [
                {
                    "name": c.strategy_id,
                    "type": "STRATEGY",
                    "category": str(
                        c.category.value if hasattr(c.category, "value") else c.category
                    ),
                    "direction": str(
                        c.direction.value if hasattr(c.direction, "value") else c.direction
                    ),
                    "result": "SUPPORTING" if c.strategy_id in supp_strats else "EVALUATED",
                    "score": round(
                        float(getattr(c, "weighted_contribution", getattr(c, "confidence", 0.0))), 3
                    ),
                    "data_status": "VALID",
                }
                for c in (getattr(vote, "contributions", None) or [])[:30]
            ]

            if direction not in ("BUY", "SELL"):
                rejected_list.append(
                    OpportunityCandidate(
                        symbol=sym,
                        category=cat,
                        direction="WAIT",
                        signal_class=SignalClassification.WAIT,
                        timeframe=primary_timeframe,
                        score=round(intent_conf * 40.0, 1),
                        selected_strategy=strat_id,
                        timeframe_details=tf_results,
                        spread_points=snap.spread_points,
                        rejected=True,
                        qualification_status="REJECTED_CANDIDATE",
                        qualification_reasons=[
                            "Strategy ensemble consensus is WAIT (no directional edge)"
                        ],
                        rejection_reasons=[
                            "Strategy ensemble consensus is WAIT (no directional edge)"
                        ],
                    )
                )
                continue

            # MTF agreement check
            want_bias = "BULLISH" if direction == "BUY" else "BEARISH"
            aligned_tfs = [
                t.timeframe for t in tf_results if t.available and t.direction == want_bias
            ]
            opposing_tfs = [
                t.timeframe
                for t in tf_results
                if t.available and t.direction not in (want_bias, "NEUTRAL")
            ]
            available_tfs = [t for t in tf_results if t.available]
            mtf_ratio = len(aligned_tfs) / max(len(available_tfs), 1)

            primary_tf_obj = next((t for t in tf_results if t.timeframe == primary_timeframe), None)
            atr_val = (primary_tf_obj.atr if primary_tf_obj and primary_tf_obj.atr else None) or (
                float(primary_candles[-1].close) * 0.001
            )
            entry_px = float(snap.ask if direction == "BUY" else snap.bid)

            calc = self._compute_sl_tp_and_size(sym, direction, entry_px, atr_val)
            if calc["rr"] < self.min_rr or calc["sl"] <= 0 or calc["risk_amt"] <= 0:
                rej_msg = (
                    f"Risk/Reward {calc['rr']} below minimum {self.min_rr}"
                    if calc["rr"] < self.min_rr
                    else "Monetary risk could not be calculated (invalid symbol/account spec)"
                )
                rejected_list.append(
                    OpportunityCandidate(
                        symbol=sym,
                        category=cat,
                        direction=direction,
                        signal_class=SignalClassification.WAIT,
                        timeframe=primary_timeframe,
                        score=0.0,
                        selected_strategy=strat_id,
                        mtf_alignment=aligned_tfs,
                        timeframe_details=tf_results,
                        spread_points=snap.spread_points,
                        rejected=True,
                        qualification_status="REJECTED_CANDIDATE",
                        qualification_reasons=[rej_msg],
                        rejection_reasons=[rej_msg],
                    )
                )
                continue

            # Weighted scoring (0-100, NOT win probability)
            w = self.weights
            mtf_pts = mtf_ratio * 100.0
            strat_pts = min(100.0, intent_conf * 100.0)
            struct_pts = 80.0 if (primary_tf_obj and primary_tf_obj.ema_aligned) else 50.0
            mom_pts = 75.0
            if primary_tf_obj and primary_tf_obj.rsi is not None:
                if direction == "BUY" and 45 <= primary_tf_obj.rsi <= 70:
                    mom_pts = 88.0
                elif direction == "SELL" and 30 <= primary_tf_obj.rsi <= 55:
                    mom_pts = 88.0
                else:
                    mom_pts = 55.0
            spread_pts = max(
                20.0,
                100.0 - ((float(snap.spread_points or 10.0) / self.max_spread_points) * 80.0),
            )
            rr_pts = min(100.0, (calc["rr"] / 3.0) * 100.0)
            news_pts = 100.0 if not macro_lockouts else 40.0
            freshness_sec = 0.0
            snap_ts = (
                getattr(snap, "last_tick_utc", None)
                or getattr(snap, "quote_timestamp_utc", None)
                or getattr(snap, "updated_at_utc", None)
            )
            if snap_ts:
                freshness_sec = max(0.0, (datetime.now(UTC) - snap_ts).total_seconds())
            fresh_pts = 100.0 if freshness_sec < 15 else (70.0 if freshness_sec < 60 else 30.0)

            total_score = round(
                mtf_pts * w.mtf_alignment
                + strat_pts * w.strategy_robustness
                + struct_pts * w.structure_smc
                + mom_pts * w.momentum_indicators
                + spread_pts * w.spread_liquidity
                + rr_pts * w.risk_reward
                + news_pts * w.news_macro_safety
                + fresh_pts * w.freshness,
                2,
            )

            sig_cls = self._classify_signal(direction, total_score)
            if sig_cls == SignalClassification.WAIT:
                rejected_list.append(
                    OpportunityCandidate(
                        symbol=sym,
                        category=cat,
                        direction=direction,
                        signal_class=SignalClassification.WAIT,
                        timeframe=primary_timeframe,
                        score=total_score,
                        selected_strategy=strat_id,
                        mtf_alignment=aligned_tfs,
                        timeframe_details=tf_results,
                        spread_points=snap.spread_points,
                        rejected=True,
                        qualification_status="REJECTED_CANDIDATE",
                        qualification_reasons=[f"Composite score {total_score} < 50.0 threshold"],
                        rejection_reasons=[f"Composite score {total_score} < 50.0 threshold"],
                    )
                )
                continue

            tf_list_str = ", ".join(aligned_tfs) or "None"
            reasons = [
                f"{want_bias} alignment ({len(aligned_tfs)}/{len(available_tfs)}: {tf_list_str})",
                f"Strategy '{strat_id}' confirmed {direction} (conf {intent_conf:.2f})",
                f"Spread {snap.spread_points or 0:.1f} pts within limit; R:R = 1:{calc['rr']}",
            ]
            conflicts = []
            if opposing_tfs:
                conflicts.append(f"Opposing bias on {', '.join(opposing_tfs)}")

            bullish_n = sum(1 for t in available_tfs if t.direction == "BULLISH")
            bearish_n = sum(1 for t in available_tfs if t.direction == "BEARISH")
            neutral_n = sum(1 for t in available_tfs if t.direction == "NEUTRAL")
            ta_parts: list[str] = []
            if primary_tf_obj:
                if primary_tf_obj.ema_aligned:
                    ta_parts.append("EMA20/50 aligned")
                if primary_tf_obj.rsi is not None:
                    ta_parts.append(f"RSI={primary_tf_obj.rsi:.1f}")
                if primary_tf_obj.atr is not None:
                    ta_parts.append(f"ATR={primary_tf_obj.atr:.5f}")

            eligible_list.append(
                OpportunityCandidate(
                    symbol=sym,
                    category=cat,
                    direction=direction,
                    signal_class=sig_cls,
                    timeframe=primary_timeframe,
                    score=total_score,
                    mtf_alignment=aligned_tfs,
                    timeframe_details=tf_results,
                    selected_strategy=strat_id,
                    strategy_metrics={
                        "ensemble_confidence": round(intent_conf, 3),
                        "supporting_strategies": supp_strats,
                        "eligible_strategy_count": getattr(vote, "eligible_strategy_count", 0),
                        "buy_count": getattr(vote, "buy_count", 0),
                        "sell_count": getattr(vote, "sell_count", 0),
                        "hold_count": getattr(vote, "hold_count", 0),
                    },
                    strategy_contributions=raw_contribs,
                    analyzer_contributions=[
                        {
                            "name": "M03/M04 Technical Analysis",
                            "type": "ANALYZER",
                            "result": "Confirmation" if ta_parts else "Unavailable",
                            "direction": want_bias,
                            "score": round(mom_pts, 1),
                            "data_status": "VALID" if ta_parts else "DATA UNAVAILABLE",
                        },
                        {
                            "name": "M09/M10 News & Macro",
                            "type": "ANALYZER",
                            "result": "Clear" if not macro_lockouts else "Lockout",
                            "direction": "NEUTRAL",
                            "score": 100.0 if not macro_lockouts else 0.0,
                            "data_status": "VALID",
                        },
                    ],
                    entry_price=entry_px,
                    entry_zone_low=calc["zone_low"],
                    entry_zone_high=calc["zone_high"],
                    stop_loss=calc["sl"],
                    take_profit_1=calc["tp1"],
                    take_profit_2=calc["tp2"],
                    take_profit_3=calc["tp3"],
                    risk_reward=calc["rr"],
                    position_size_lots=calc["lots"],
                    risk_amount_currency=calc["risk_amt"],
                    reward_amount_currency=calc["reward_amt"],
                    reward_tp1=calc["reward_tp1"],
                    reward_tp2=calc["reward_tp2"],
                    reward_tp3=calc["reward_tp3"],
                    expected_net_value=None,
                    estimated_margin=calc["estimated_margin"],
                    free_margin=calc["free_margin"],
                    total_exposure=calc["total_exposure"],
                    account_currency=calc["currency"],
                    market_session=str(getattr(snap, "market_session", "UNKNOWN")),
                    market_status="OPEN",
                    trend_direction=want_bias,
                    ta_confirmation=", ".join(ta_parts) or "UNAVAILABLE",
                    news_macro_impact="CLEAR"
                    if not macro_lockouts
                    else f"LOCKOUT({','.join(macro_lockouts)})",
                    mtf_consensus={
                        "bullish_count": bullish_n,
                        "bearish_count": bearish_n,
                        "neutral_count": neutral_n,
                        "conflicting_tfs": opposing_tfs,
                        "alignment": f"{len(aligned_tfs)}/{len(available_tfs)}",
                    },
                    spread_points=snap.spread_points,
                    signal_freshness_sec=round(freshness_sec, 1),
                    entry_quality="HIGH" if total_score >= 75 else "MODERATE",
                    reasons=reasons,
                    conflicts=conflicts,
                    invalidation_price=calc["sl"],
                    invalidation_reason=f"Price breaking SL {calc['sl']} or MTF structure flip",
                    data_source="MT5 Broker Terminal (MetaQuotes-Demo)",
                    provider="mt5_broker_terminal",
                    provider_label="MT5",
                    market="FOREX" if cat == "FOREX" else cat,
                    exchange="MetaQuotes-Demo",
                    source_mode="MT5_DEMO",
                    adapter_capability="DEMO_EXECUTABLE",
                    bid=float(snap.bid) if snap.bid is not None else None,
                    ask=float(snap.ask) if snap.ask is not None else None,
                    current_price=entry_px,
                    data_state="LIVE" if freshness_sec <= 30.0 else "STALE",
                    rejected=False,
                )
            )

        # Rank descending by score
        eligible_list.sort(key=lambda c: c.score, reverse=True)
        for idx, c in enumerate(eligible_list, start=1):
            c.rank = idx

        # Enrich eligible candidates with full M03/M04 Chart Intelligence, M05/M06 SMC (excluding invalidated/mitigated/expired), M07/M08 Order Flow & M11 AI
        def _run_chart_ta_enrichment(cta: Any, sym_str: str, tf_str: str) -> dict[str, Any]:
            from app.intelligence.chart_ta.indicators import INDICATOR_CATALOG

            candles = cta.get_candles(sym_str, tf_str, count=120)
            if len(candles) < 30:
                return {"candles": candles, "has_ta": False}
            ind_names = [
                x["name"] if isinstance(x, dict) else getattr(x, "name", str(x))
                for x in INDICATOR_CATALOG
            ]
            ind_res = cta.compute_indicators(candles, ind_names)
            ind_list = ind_res.get("indicators", []) if isinstance(ind_res, dict) else []
            ind_valid = [
                i
                for i in ind_list
                if (i.get("valid", True) if isinstance(i, dict) else getattr(i, "valid", True))
            ]
            cdl_patterns = cta.candlesticks.detect_all(candles[-30:])
            formations = cta.formations.detect_all(candles)
            skills_report = cta.understand_chart(sym_str, tf_str, candles)
            sup_zones, res_zones = cta.sr.detect_zones(candles)
            return {
                "candles": candles,
                "has_ta": True,
                "ind_list": ind_list,
                "ind_valid": ind_valid,
                "cdl_patterns": cdl_patterns,
                "formations": formations,
                "skills_report": skills_report,
                "sup_zones": sup_zones,
                "res_zones": res_zones,
            }

        for top in eligible_list[:10]:
            try:
                cta = getattr(self.services, "chart_ta", None)
                if cta is None:
                    top_candles = []
                    ta_bundle: dict[str, Any] = {"has_ta": False}
                else:
                    ta_bundle = await asyncio.to_thread(
                        _run_chart_ta_enrichment, cta, top.symbol, top.timeframe
                    )
                    top_candles = ta_bundle.get("candles", [])
                if ta_bundle.get("has_ta"):
                    ind_list = ta_bundle["ind_list"]
                    ind_valid = ta_bundle["ind_valid"]
                    cdl_patterns = ta_bundle["cdl_patterns"]
                    formations = ta_bundle["formations"]
                    skills_report = ta_bundle["skills_report"]
                    sup_zones = ta_bundle["sup_zones"]
                    res_zones = ta_bundle["res_zones"]

                    skills_list = getattr(skills_report, "skills_evaluated", []) or []
                    confirmed_cdl = [
                        {
                            "name": getattr(p, "pattern_name", str(p)),
                            "direction": str(getattr(p, "direction", "NEUTRAL")),
                            "strength": getattr(p, "strength", 0),
                        }
                        for p in cdl_patterns
                    ]
                    valid_forms = [
                        {
                            "name": getattr(f, "formation_name", str(f)),
                            "direction": str(getattr(f, "direction", "NEUTRAL")),
                            "status": str(getattr(f, "status", "FORMING")),
                        }
                        for f in formations
                    ]
                    top.ta_confirmation = (
                        f"Indicators={len(ind_valid)}/{len(ind_list)}, "
                        f"Candles={len(confirmed_cdl)}, Formations={len(valid_forms)}, Skills={len(skills_list)}"
                    )
                    top.chart_intelligence_snapshot = {
                        "symbol": top.symbol,
                        "timeframe": top.timeframe,
                        "indicators_evaluated": len(ind_list),
                        "indicators_valid": len(ind_valid),
                        "candlestick_patterns_count": len(confirmed_cdl),
                        "candlestick_patterns": confirmed_cdl[:10],
                        "chart_formations_count": len(valid_forms),
                        "chart_formations": valid_forms[:10],
                        "skills_evaluated": len(skills_list),
                        "sr_support_count": len(sup_zones),
                        "sr_resistance_count": len(res_zones),
                        "timestamp_utc": datetime.now(UTC).isoformat(),
                    }
                    top.analyzer_contributions.append(
                        {
                            "name": "M03/M04 Full Chart Intelligence",
                            "type": "ANALYZER",
                            "result": f"{len(ind_valid)} indicators, {len(confirmed_cdl)} patterns, {len(valid_forms)} formations, {len(skills_list)} skills",
                            "direction": top.direction,
                            "score": float(len(ind_valid) + len(skills_list)),
                            "data_status": "VALID",
                        }
                    )

                if len(top_candles) >= 30 and getattr(self.services, "smc", None) is not None:
                    smc_res = await self.services.smc.analyze(
                        top.symbol, timeframe=top.timeframe, candles=top_candles
                    )
                    if isinstance(smc_res, dict):
                        ext_t = str(smc_res.get("external_trend", "NEUTRAL"))
                        int_t = str(smc_res.get("internal_trend", "NEUTRAL"))
                        raw_obs = smc_res.get("order_blocks", []) or []
                        raw_fvgs = smc_res.get("fvg", []) or []

                        # Exclude INVALIDATED, MITIGATED, EXPIRED zones
                        def _is_active_zone(z: Any) -> bool:
                            st = str((z.get("status") if isinstance(z, dict) else getattr(z, "status", "ACTIVE")) or "ACTIVE").upper()
                            return st in ("FRESH", "ACTIVE", "PARTIALLY_MITIGATED", "UNMITIGATED", "VALID")

                        active_obs = [z for z in raw_obs if _is_active_zone(z)]
                        active_fvgs = [z for z in raw_fvgs if _is_active_zone(z)]
                        excluded_cnt = (len(raw_obs) - len(active_obs)) + (len(raw_fvgs) - len(active_fvgs))

                        bos_n = len(smc_res.get("bos", []) or [])
                        choch_n = len(smc_res.get("choch", []) or [])
                        top.pa_confirmation = (
                            f"Ext={ext_t}, Int={int_t}, BOS={bos_n}, CHoCH={choch_n}"
                        )
                        top.smc_confirmation = (
                            f"ActiveOB={len(active_obs)}, ActiveFVG={len(active_fvgs)}, "
                            f"ExcludedInvalid={excluded_cnt}, Bias={ext_t}"
                        )
                        if top.chart_intelligence_snapshot:
                            top.chart_intelligence_snapshot["smc_active_obs"] = len(active_obs)
                            top.chart_intelligence_snapshot["smc_active_fvgs"] = len(active_fvgs)
                            top.chart_intelligence_snapshot["smc_invalidated_excluded"] = excluded_cnt
                        top.analyzer_contributions.append(
                            {
                                "name": "M05/M06 SMC & Price Action (Filtered)",
                                "type": "ANALYZER",
                                "result": "Confirmation"
                                if ext_t in ("BULLISH", "BEARISH")
                                else "Neutral",
                                "direction": ext_t,
                                "score": float(len(active_obs) + len(active_fvgs)),
                                "data_status": "VALID",
                            }
                        )
                if (
                    len(top_candles) >= 30
                    and getattr(self.services, "order_flow", None) is not None
                ):
                    of_res = await self.services.order_flow.analyze(
                        top.symbol, timeframe=top.timeframe, candles=top_candles
                    )
                    of_sum = of_res.get("summary", {}) if isinstance(of_res, dict) else {}
                    if of_sum:
                        vd = of_sum.get("volume_delta") or {}
                        prov = str(of_sum.get("data_provenance", "ESTIMATED_TICK_FLOW"))
                        net_d = float(vd.get("net_delta", 0.0))
                        top.order_flow_confirmation = f"Delta={net_d:+.1f} ({prov})"
                        top.analyzer_contributions.append(
                            {
                                "name": "M07/M08 Order Flow",
                                "type": "ANALYZER",
                                "result": "Estimated Tick Flow",
                                "direction": "BULLISH"
                                if net_d > 0
                                else ("BEARISH" if net_d < 0 else "NEUTRAL"),
                                "score": round(abs(net_d), 1),
                                "data_status": prov,
                            }
                        )
            except Exception as exc:
                logger.warning("Chart/SMC enrichment error for {}: {}", top.symbol, exc)

            try:
                ai_res = await self.services.ai_engine.run_full_intelligence(
                    top.symbol, timeframe=top.timeframe
                )
                reg_obj = getattr(ai_res, "regime", None)
                reg_name = str(
                    getattr(reg_obj, "current_regime", None)
                    or getattr(reg_obj, "regime", "UNKNOWN")
                )
                ag_rep = getattr(ai_res, "agent_reports", {}) or {}
                top.regime = reg_name
                top.ai_specialists_summary = {
                    "available": True,
                    "agents_count": len(ag_rep),
                    "regime": reg_name,
                }
                top.analyzer_contributions.append(
                    {
                        "name": "M11 AI & 15 Specialists",
                        "type": "ANALYZER",
                        "result": f"{len(ag_rep)} Agents ({reg_name})",
                        "direction": top.trend_direction,
                        "score": round(float(getattr(reg_obj, "confidence", 0.0) or 0.0) * 100, 1),
                        "data_status": "VALID",
                    }
                )
            except Exception as exc:
                top.ai_specialists_summary = {
                    "available": False,
                    "reason": str(exc)[:100],
                }

            # Unified Quant Intelligence (TA-Lib + PIT + Regime/HMM + Sklearn Meta-Label + Calibration)
        qr = getattr(self.services, "quant_research", None)
        if qr is not None and hasattr(qr, "evaluate_candidate_quant"):
            for top in eligible_list:
                try:
                    qres = await asyncio.to_thread(
                        qr.evaluate_candidate_quant,
                        symbol=top.symbol,
                        timeframe=top.timeframe,
                        strategy_id=top.selected_strategy,
                        primary_direction=top.direction,
                    )
                    top.quant_intelligence = qres
                    if qres.get("expected_net_value_r") is not None:
                        top.expected_net_value_r = float(qres["expected_net_value_r"])
                        if top.risk_amount_currency:
                            top.expected_net_value = round(
                                float(qres["expected_net_value_r"]) * float(top.risk_amount_currency), 2
                            )
                    if qres.get("calibrated_probability") is not None:
                        top.calibrated_probability = float(qres["calibrated_probability"])
                    if qres.get("calibration_status"):
                        top.calibration_status = str(qres["calibration_status"])
                    if qres.get("model_version"):
                        top.calibration_model_version = str(qres["model_version"])
                    if qres.get("regime") and qres.get("regime") != "UNCERTAIN":
                        top.regime = str(qres["regime"])
                    top.analyzer_contributions.append(
                        {
                            "name": "Quant: TA-Lib & PIT Features",
                            "type": "QUANT_INDICATOR",
                            "result": f"Parity {qres.get('talib_parity_status', 'UNKNOWN')}",
                            "direction": top.direction,
                            "score": 100.0 if qres.get("talib_parity_status") == "PASSED" else 50.0,
                            "data_status": qres.get("availability_status", "UNKNOWN"),
                        }
                    )
                    top.analyzer_contributions.append(
                        {
                            "name": "Quant: Market Regime (HMM/GMM)",
                            "type": "QUANT_REGIME",
                            "result": f"{qres.get('regime', 'UNCERTAIN')} ({qres.get('regime_note', '')})",
                            "direction": "NEUTRAL",
                            "score": round(float(qres.get("regime_confidence", 0.0) or 0.0) * 100.0, 1),
                            "data_status": "VALID" if qres.get("regime_compatible") else "MISMATCH",
                        }
                    )
                    top.analyzer_contributions.append(
                        {
                            "name": "Quant: Meta-Label & Calibration",
                            "type": "QUANT_ML",
                            "result": f"{qres.get('meta_decision', 'ABSTAIN')} ({qres.get('meta_reason', '')})",
                            "direction": top.direction,
                            "score": round(float(qres.get("calibrated_probability") or qres.get("raw_probability") or 0.0) * 100.0, 1),
                            "data_status": qres.get("model_version", "untrained"),
                        }
                    )
                except Exception as exc:
                    top.quant_intelligence = {"availability_status": "FAILED", "error": str(exc)[:120]}

        # Phase 18.1: Run Hunter gates BEFORE promoting any candidate to best_opportunity.
        from app.opportunities.crypto_futures_adapter import (
            QualificationStatus,
            classify_forex_qualification,
        )

        # Build a temporary scan shell so evaluate_hunter_candidates has scan_id/count metadata.
        pre_scan = GlobalScanResult(
            scan_id=scan_id,
            completed_at_utc=datetime.now(UTC),
            total_discovered=ov.total_discovered,
            total_scanned=ov.total_scanned,
            eligible_count=0,
            rejected_count=len(rejected_list),
            ranked_opportunities=[],
            rejected_candidates=[],
            weights=self.weights,
        )
        self.latest_scan = pre_scan
        if self.hunter_config.hunter_enabled:
            self.evaluate_hunter_candidates(candidates_override=eligible_list)

        qualified_list: list[OpportunityCandidate] = []
        research_list: list[OpportunityCandidate] = []
        for cand in eligible_list:
            q_status, q_reasons, _is_hard_rej = classify_forex_qualification(
                cand,
                min_rr=self.min_rr,
                min_calibrated_prob=self.hunter_config.min_calibrated_win_probability,
                max_spread_points=self.max_spread_points,
                max_signal_age_sec=float(self.hunter_config.max_signal_age_sec),
                hunter_enabled=self.hunter_config.hunter_enabled,
            )
            cand.qualification_status = q_status.value
            cand.qualification_reasons = q_reasons
            cand.execution_eligible = q_status == QualificationStatus.QUALIFIED_OPPORTUNITY
            if q_status == QualificationStatus.QUALIFIED_OPPORTUNITY:
                cand.rejected = False
                qualified_list.append(cand)
            elif q_status == QualificationStatus.REJECTED_CANDIDATE:
                cand.rejected = True
                for qr_msg in q_reasons:
                    if qr_msg not in cand.rejection_reasons:
                        cand.rejection_reasons.append(qr_msg)
                rejected_list.append(cand)
            else:
                cand.rejected = False
                research_list.append(cand)

        qualified_list.sort(key=lambda c: c.score, reverse=True)
        for idx, c in enumerate(qualified_list, start=1):
            c.rank = idx

        best = qualified_list[0] if len(qualified_list) >= 1 else None
        second = qualified_list[1] if len(qualified_list) >= 2 else None
        third = qualified_list[2] if len(qualified_list) >= 3 else None

        no_trade_reason = None
        if best is None:
            if research_list:
                no_trade_reason = (
                    f"NO TRADE: Scanned {evaluated_count}/{ov.total_discovered} symbols; "
                    f"0 qualified ({len(research_list)} research candidates awaiting calibration/gates, "
                    f"{len(rejected_list)} rejected)."
                )
            else:
                no_trade_reason = (
                    f"NO TRADE: Scanned {evaluated_count}/{ov.total_discovered} symbols; "
                    "zero setups satisfied MTF, strategy, R:R, calibration, and risk gates."
                )
        else:
            self._record_signal(best)

        self.update_signal_lifecycle()

        now_done = datetime.now(UTC)
        forex_diag = {
            "empty_state_code": "QUALIFIED_FOUND" if best else ("SIGNALS_GENERATED_BUT_REJECTED" if (rejected_list and not research_list) else "NO_QUALIFIED_OPPORTUNITIES"),
            "empty_state_title": "QUALIFIED FOREX / MT5 OPPORTUNITY" if best else "NO QUALIFIED FOREX / MT5 OPPORTUNITY",
            "scanner_running": self._running,
            "scan_in_progress": False,
            "provider_status": "CONNECTED" if ov.total_scanned > 0 else "UNAVAILABLE",
            "eligible_contracts": ov.total_discovered,
            "analyzed_count": evaluated_count,
            "qualified_count": len(qualified_list),
            "research_count": len(research_list),
            "rejected_count": len(rejected_list),
            "last_scan_id": scan_id,
            "last_scan_utc": now_done.isoformat(),
            "last_update_utc": now_done.isoformat(),
        }
        result = GlobalScanResult(
            scan_id=scan_id,
            completed_at_utc=now_done,
            total_discovered=ov.total_discovered,
            total_scanned=ov.total_scanned,
            eligible_count=len(qualified_list),
            qualified_count=len(qualified_list),
            rejected_count=len(rejected_list),
            best_opportunity=best,
            second_best=second,
            third_best=third,
            no_trade_reason=no_trade_reason,
            ranked_opportunities=qualified_list,
            research_candidates=research_list,
            rejected_candidates=rejected_list[:200],
            weights=self.weights,
            market_filter="FOREX_MT5",
            market_diagnostics=forex_diag,
        )
        self.latest_scan = result
        self.scan_history.insert(0, result)
        self.scan_history = self.scan_history[:30]
        return result

    def get_market_scan_view(
        self,
        market: str = "ALL",
        *,
        include_crypto_history: bool = False,
    ) -> dict[str, Any]:
        """Return market-filtered opportunity view across CRYPTO_FUTURES, FOREX_MT5, or ALL.

        Never substitutes Forex data when Crypto Futures data is unavailable,
        and never promotes rejected or uncalibrated candidates to best_opportunity.
        """
        from app.opportunities.crypto_futures_adapter import (
            QualificationStatus,
            build_crypto_futures_opportunity_view,
            classify_forex_qualification,
            normalize_market_filter,
        )

        filt = normalize_market_filter(market)
        if filt == "CRYPTO_FUTURES":
            return build_crypto_futures_opportunity_view(
                self.services,
                min_rr=self.min_rr,
                min_calibrated_prob=self.hunter_config.min_calibrated_win_probability,
                include_history=include_crypto_history,
            )

        # Build sanitized Forex / MT5 view (defensively blocks non-qualified cached best_opportunity)
        if self.latest_scan is None:
            ov = self.services.scanner.get_overview() if getattr(self.services, "scanner", None) is not None else None
            scan_locked = bool(self._scan_lock.locked())
            fx_view = GlobalScanResult(
                scan_id="gscan-pending",
                completed_at_utc=datetime.now(UTC),
                total_discovered=ov.total_discovered if ov else 0,
                total_scanned=ov.total_scanned if ov else 0,
                eligible_count=0,
                qualified_count=0,
                rejected_count=0,
                no_trade_reason="Global MT5 scan in progress; awaiting first completed cycle." if scan_locked else "No MT5 scan completed yet.",
                market_filter="FOREX_MT5",
                market_diagnostics={
                    "empty_state_code": "SCAN_IN_PROGRESS" if scan_locked else "SCANNER_NOT_RUNNING",
                    "empty_state_title": "NO QUALIFIED FOREX / MT5 OPPORTUNITY",
                    "scanner_running": self._running,
                    "scan_in_progress": scan_locked,
                    "provider_status": "CONNECTED" if (ov and ov.total_scanned > 0) else "UNAVAILABLE",
                    "qualified_count": 0,
                    "research_count": 0,
                    "rejected_count": 0,
                },
            ).model_dump(mode="json")
        else:
            fx_view = self.latest_scan.model_dump(mode="json")
            raw_ranked = list(self.latest_scan.ranked_opportunities or [])
            raw_research = list(getattr(self.latest_scan, "research_candidates", None) or [])
            raw_rejected = list(self.latest_scan.rejected_candidates or [])
            san_qual: list[dict[str, Any]] = []
            san_res: list[dict[str, Any]] = [c.model_dump(mode="json") for c in raw_research]
            san_rej: list[dict[str, Any]] = [c.model_dump(mode="json") for c in raw_rejected]
            for c in raw_ranked:
                qs, qr, _ = classify_forex_qualification(
                    c,
                    min_rr=self.min_rr,
                    min_calibrated_prob=self.hunter_config.min_calibrated_win_probability,
                    max_spread_points=self.max_spread_points,
                    max_signal_age_sec=float(self.hunter_config.max_signal_age_sec),
                    hunter_enabled=self.hunter_config.hunter_enabled,
                )
                d = c.model_dump(mode="json")
                d["qualification_status"] = qs.value
                d["qualification_reasons"] = qr
                d["execution_eligible"] = qs == QualificationStatus.QUALIFIED_OPPORTUNITY
                if qs == QualificationStatus.QUALIFIED_OPPORTUNITY:
                    san_qual.append(d)
                elif qs == QualificationStatus.REJECTED_CANDIDATE:
                    d["rejected"] = True
                    d["rejection_reasons"] = list(dict.fromkeys(list(d.get("rejection_reasons") or []) + qr))
                    san_rej.insert(0, d)
                else:
                    san_res.append(d)
            for item_rej in san_rej:
                if item_rej.get("rejected") and item_rej.get("qualification_status") != QualificationStatus.REJECTED_CANDIDATE.value:
                    item_rej["qualification_status"] = QualificationStatus.REJECTED_CANDIDATE.value
            fx_view["ranked_opportunities"] = san_qual
            fx_view["research_candidates"] = san_res
            fx_view["rejected_candidates"] = san_rej[:200]
            fx_view["eligible_count"] = len(san_qual)
            fx_view["qualified_count"] = len(san_qual)
            fx_view["best_opportunity"] = san_qual[0] if len(san_qual) >= 1 else None
            fx_view["second_best"] = san_qual[1] if len(san_qual) >= 2 else None
            fx_view["third_best"] = san_qual[2] if len(san_qual) >= 3 else None
            fx_view["market_filter"] = "FOREX_MT5"
            if not san_qual and not fx_view.get("no_trade_reason"):
                fx_view["no_trade_reason"] = (
                    f"NO QUALIFIED FOREX / MT5 OPPORTUNITY — 0 qualified "
                    f"({len(san_res)} research candidates, {len(san_rej)} rejected)."
                )
            fx_view["market_diagnostics"] = fx_view.get("market_diagnostics") or {
                "empty_state_code": "QUALIFIED_FOUND" if san_qual else "NO_QUALIFIED_OPPORTUNITIES",
                "empty_state_title": "QUALIFIED FOREX / MT5 OPPORTUNITY" if san_qual else "NO QUALIFIED FOREX / MT5 OPPORTUNITY",
                "scanner_running": self._running,
                "scan_in_progress": bool(self._scan_lock.locked()),
                "provider_status": "CONNECTED" if (fx_view.get("total_scanned") or 0) > 0 else "UNAVAILABLE",
                "qualified_count": len(san_qual),
                "research_count": len(san_res),
                "rejected_count": len(san_rej),
                "last_scan_id": fx_view.get("scan_id"),
                "last_scan_utc": fx_view.get("completed_at_utc") or fx_view.get("timestamp_utc"),
                "last_update_utc": datetime.now(UTC).isoformat(),
            }

        if filt == "FOREX_MT5":
            return fx_view

        cf_view = build_crypto_futures_opportunity_view(
            self.services,
            min_rr=self.min_rr,
            min_calibrated_prob=self.hunter_config.min_calibrated_win_probability,
            include_history=include_crypto_history,
        )
        all_qual = list(cf_view.get("qualified_opportunities") or []) + list(fx_view.get("ranked_opportunities") or [])
        all_qual.sort(key=lambda x: float(x.get("score") or 0.0), reverse=True)
        for idx, q in enumerate(all_qual, start=1):
            q["rank"] = idx
        all_shadow = list(cf_view.get("shadow_signals") or [])
        all_research = list(cf_view.get("research_candidates") or []) + list(fx_view.get("research_candidates") or [])
        all_rejected = list(cf_view.get("rejected_candidates") or []) + list(fx_view.get("rejected_candidates") or [])
        best = all_qual[0] if len(all_qual) >= 1 else None
        return {
            "scan_id": f"{fx_view.get('scan_id', 'fx')}+{cf_view.get('scan_id', 'cf')}",
            "market_filter": "ALL",
            "timestamp_utc": datetime.now(UTC).isoformat(),
            "completed_at_utc": fx_view.get("completed_at_utc") or cf_view.get("completed_at_utc"),
            "total_discovered": int(fx_view.get("total_discovered") or 0) + int(cf_view.get("total_discovered") or 0),
            "total_scanned": int(fx_view.get("total_scanned") or 0) + int(cf_view.get("total_scanned") or 0),
            "eligible_count": len(all_qual),
            "qualified_count": len(all_qual),
            "rejected_count": int(fx_view.get("rejected_count") or 0) + int(cf_view.get("rejected_count") or 0),
            "failed_count": int(fx_view.get("failed_count") or 0) + int(cf_view.get("failed_count") or 0),
            "expired_signals_count": int(cf_view.get("expired_signals_count") or 0),
            "resolved_signals_count": int(cf_view.get("resolved_signals_count") or 0),
            "best_opportunity": best,
            "second_best": all_qual[1] if len(all_qual) >= 2 else None,
            "third_best": all_qual[2] if len(all_qual) >= 3 else None,
            "no_trade_reason": (
                None
                if best is not None
                else f"NO QUALIFIED TRADE OPPORTUNITY across ALL MARKETS ({len(all_shadow)} Crypto shadow, {len(all_research)} research, {int(fx_view.get('rejected_count') or 0) + int(cf_view.get('rejected_count') or 0)} rejected)."
            ),
            "ranked_opportunities": all_qual,
            "qualified_opportunities": all_qual,
            "active_long": cf_view.get("active_long") or [],
            "active_short": cf_view.get("active_short") or [],
            "shadow_signals": all_shadow,
            "research_candidates": all_research,
            "rejected_candidates": all_rejected[:250],
            "weights": fx_view.get("weights") or self.weights.model_dump(mode="json"),
            "market_diagnostics": {
                "CRYPTO_FUTURES": cf_view.get("diagnostics") or {},
                "FOREX_MT5": fx_view.get("market_diagnostics") or {},
            },
            "shadow_mode": True,
            "live_trading_enabled": False,
            "real_trading_authorized": False,
        }

    def _record_signal(self, cand: OpportunityCandidate) -> None:
        if cand.entry_price is None or cand.stop_loss is None or cand.take_profit_1 is None:
            return
        # Prevent duplicate active signal for same symbol+direction+timeframe
        for s in self.tracked_signals:
            if (
                s.lifecycle_state == SignalLifecycleState.ACTIVE
                and s.symbol == cand.symbol
                and s.direction == cand.direction
                and s.timeframe == cand.timeframe
            ):
                return
        self.tracked_signals.insert(
            0,
            TrackedSignalRecord(
                signal_id=f"sig-{uuid.uuid4().hex[:8]}",
                symbol=cand.symbol,
                category=cand.category,
                direction=cand.direction,
                signal_class=cand.signal_class,
                strategy=cand.selected_strategy,
                timeframe=cand.timeframe,
                entry_price=cand.entry_price,
                stop_loss=cand.stop_loss,
                take_profit_1=cand.take_profit_1,
                take_profit_2=cand.take_profit_2 or cand.take_profit_1,
                risk_reward=cand.risk_reward or 1.5,
                score=cand.score,
            ),
        )
        self.tracked_signals = self.tracked_signals[:200]

    def update_signal_lifecycle(self) -> None:
        now = datetime.now(UTC)
        mt5 = self.services.execution.mt5 if self.services.execution else None
        for sig in self.tracked_signals:
            if sig.outcome != "OPEN":
                continue
            if now - sig.generated_at_utc > timedelta(minutes=self.signal_ttl_minutes):
                sig.lifecycle_state = SignalLifecycleState.EXPIRED
                sig.outcome = "EXPIRED"
                sig.last_checked_utc = now
                continue
            if mt5 is None:
                continue
            tick = mt5.symbol_info_tick(sig.symbol)
            if tick is None:
                continue
            px = float(tick.bid if sig.direction == "BUY" else tick.ask)
            risk_dist = max(abs(sig.entry_price - sig.stop_loss), 1e-9)
            if sig.direction == "BUY":
                fav = px - sig.entry_price
                if px <= sig.stop_loss:
                    sig.lifecycle_state = SignalLifecycleState.SL_HIT
                    sig.outcome = "LOSS"
                    sig.pnl_r_multiple = -1.0
                elif px >= sig.take_profit_2:
                    sig.lifecycle_state = SignalLifecycleState.TP2_HIT
                    sig.outcome = "WIN"
                    sig.pnl_r_multiple = round((sig.take_profit_2 - sig.entry_price) / risk_dist, 2)
                elif px >= sig.take_profit_1:
                    sig.lifecycle_state = SignalLifecycleState.TP1_HIT
                    sig.entry_reached = True
            else:
                fav = sig.entry_price - px
                if px >= sig.stop_loss:
                    sig.lifecycle_state = SignalLifecycleState.SL_HIT
                    sig.outcome = "LOSS"
                    sig.pnl_r_multiple = -1.0
                elif px <= sig.take_profit_2:
                    sig.lifecycle_state = SignalLifecycleState.TP2_HIT
                    sig.outcome = "WIN"
                    sig.pnl_r_multiple = round((sig.entry_price - sig.take_profit_2) / risk_dist, 2)
                elif px <= sig.take_profit_1:
                    sig.lifecycle_state = SignalLifecycleState.TP1_HIT
                    sig.entry_reached = True

            sig.mfe_points = max(sig.mfe_points, round(fav, 6))
            sig.mae_points = min(sig.mae_points, round(fav, 6))
            sig.last_checked_utc = now

    def get_performance_report(self) -> dict[str, Any]:
        self.update_signal_lifecycle()
        by_symbol: dict[str, dict[str, Any]] = defaultdict(
            lambda: {"count": 0, "wins": 0, "losses": 0}
        )
        by_strategy: dict[str, dict[str, Any]] = defaultdict(
            lambda: {"count": 0, "wins": 0, "losses": 0}
        )
        by_timeframe: dict[str, dict[str, Any]] = defaultdict(
            lambda: {"count": 0, "wins": 0, "losses": 0}
        )
        for s in self.tracked_signals:
            for bucket, key in (
                (by_symbol, s.symbol),
                (by_strategy, s.strategy),
                (by_timeframe, s.timeframe),
            ):
                bucket[key]["count"] += 1
                if s.outcome == "WIN":
                    bucket[key]["wins"] += 1
                elif s.outcome == "LOSS":
                    bucket[key]["losses"] += 1
        return {
            "total_signals": len(self.tracked_signals),
            "open_signals": sum(1 for s in self.tracked_signals if s.outcome == "OPEN"),
            "wins": sum(1 for s in self.tracked_signals if s.outcome == "WIN"),
            "losses": sum(1 for s in self.tracked_signals if s.outcome == "LOSS"),
            "expired": sum(1 for s in self.tracked_signals if s.outcome == "EXPIRED"),
            "by_symbol": dict(by_symbol),
            "by_strategy": dict(by_strategy),
            "by_timeframe": dict(by_timeframe),
            "signals": [s.model_dump(mode="json") for s in self.tracked_signals[:50]],
        }

    async def start(self) -> None:
        self.load_hunter_config()
        self._running = True
        self._task = asyncio.create_task(self._background_loop(), name="global_opportunity_scanner")
        logger.info("GlobalOpportunityEngine started.")

    def _ensure_hunter_table(self) -> None:
        sqlite = getattr(self.services, "sqlite", None)
        if sqlite is None:
            return
        try:
            with sqlite.transaction() as conn:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS opportunity_hunter_config (id INTEGER PRIMARY KEY CHECK (id = 1), payload_json TEXT NOT NULL, updated_at_utc TEXT NOT NULL);"
                )
        except Exception:
            pass

    def load_hunter_config(self) -> None:
        import json as _json
        from app.opportunities.hunter import OpportunityHunterConfig
        self._ensure_hunter_table()
        sqlite = getattr(self.services, "sqlite", None)
        if sqlite is None:
            return
        try:
            conn = sqlite._connect()
            row = conn.execute("SELECT payload_json FROM opportunity_hunter_config WHERE id = 1;").fetchone()
            conn.close()
            if row:
                data = _json.loads(row["payload_json"])
                data["live_execution_enabled"] = False
                data["execution_mode"] = "MT5_DEMO"
                self.hunter_config = OpportunityHunterConfig(**data)
        except Exception:
            pass

    def save_hunter_config(self, updates: dict[str, Any]) -> dict[str, Any]:
        import json as _json
        from app.opportunities.hunter import OpportunityHunterConfig, OpportunityHunterState
        clean_updates = dict(updates)
        confirm_below_80 = bool(clean_updates.pop("confirm_below_80", False))
        if "min_calibrated_win_probability" in clean_updates:
            req_p = float(clean_updates["min_calibrated_win_probability"])
            if req_p < 0.50 or req_p > 0.95:
                raise ValueError("min_calibrated_win_probability must be between 0.50 (50%) and 0.95 (95%).")
            if req_p < 0.80 and not confirm_below_80:
                raise ValueError(
                    "Lowering the minimum calibrated probability may increase the frequency of trades "
                    "and the risk of losses. A lower probability does not guarantee profitability. "
                    "Other validation and risk controls remain mandatory."
                )
        merged = self.hunter_config.model_dump()
        merged.update(clean_updates)
        merged["live_execution_enabled"] = False
        merged["execution_mode"] = "MT5_DEMO"
        self.hunter_config = OpportunityHunterConfig(**merged)
        self._ensure_hunter_table()
        sqlite = getattr(self.services, "sqlite", None)
        if sqlite is not None:
            try:
                with sqlite.transaction() as conn:
                    conn.execute(
                        """
                        INSERT INTO opportunity_hunter_config (id, payload_json, updated_at_utc)
                        VALUES (1, ?, ?)
                        ON CONFLICT(id) DO UPDATE SET payload_json = excluded.payload_json, updated_at_utc = excluded.updated_at_utc;
                        """,
                        (_json.dumps(self.hunter_config.model_dump()), datetime.now(UTC).isoformat()),
                    )
            except Exception as exc:
                logger.warning("Failed to persist hunter config: {}", exc)
        if not self.hunter_config.hunter_enabled:
            self.hunter_state = OpportunityHunterState.PAUSED
        elif self.hunter_state == OpportunityHunterState.PAUSED:
            self.hunter_state = OpportunityHunterState.HUNTING_FOR_80_PERCENT_SETUP
        return self.get_hunter_status()

    def evaluate_hunter_candidates(
        self,
        candidates_override: list[OpportunityCandidate] | None = None,
    ) -> None:
        import json as _json
        from app.opportunities.hunter import (
            OpportunityHunterState,
            evaluate_80pct_gate,
        )
        now = datetime.now(UTC)
        self.hunter_heartbeat_utc = now.isoformat()
        self.last_hunter_scan_utc = now.isoformat()
        self.next_hunter_scan_utc = (now + timedelta(seconds=self.hunter_config.scan_interval_sec)).isoformat()
        if not self.hunter_config.hunter_enabled:
            self.hunter_state = OpportunityHunterState.PAUSED
            return

        scan = self.latest_scan
        evals: list[dict[str, Any]] = []
        seen_keys: set[str] = set()
        counts = {
            "scan_id": scan.scan_id if scan else "--",
            "scanned": scan.total_scanned if scan else 0,
            "submitted_to_hunter": 0,
            "analyzed": 0,
            "qualified": 0,
            "rejected": 0,
            "abstained": 0,
            "failed": 0,
            "skipped": 0,
            "duplicate": 0,
        }

        sqlite = getattr(self.services, "sqlite", None)
        if sqlite is not None:
            try:
                with sqlite.transaction() as conn:
                    conn.execute(
                        "CREATE TABLE IF NOT EXISTS hunter_candidate_evaluations (scan_id TEXT NOT NULL, candidate_id TEXT NOT NULL, symbol TEXT NOT NULL, decision TEXT NOT NULL, payload_json TEXT NOT NULL, evaluated_at_utc TEXT NOT NULL, PRIMARY KEY (scan_id, candidate_id));"
                    )
            except Exception as exc:
                logger.warning("Failed to ensure hunter table: {}", exc)

        if scan is not None or candidates_override is not None:
            if candidates_override is not None:
                all_cands = list(candidates_override)
            else:
                all_cands = list(scan.ranked_opportunities) + list(getattr(scan, "research_candidates", None) or [])
                if not all_cands:
                    for item in (scan.best_opportunity, scan.second_best, scan.third_best):
                        if item is not None:
                            all_cands.append(item)

            counts["submitted_to_hunter"] = len(all_cands)
            for cand in all_cands:
                cid = f"{cand.symbol}_{cand.direction}_{cand.timeframe}_{cand.selected_strategy}"
                if cid in seen_keys:
                    counts["duplicate"] += 1
                    continue
                seen_keys.add(cid)
                try:
                    ev = evaluate_80pct_gate(cand.model_dump(mode="json"), self.hunter_config).model_dump(mode="json")
                    ev["scan_id"] = scan.scan_id
                    ev["candidate_id"] = cid
                    ev["score"] = cand.score
                    ev["category"] = cand.category
                    ev["timeframe"] = cand.timeframe
                    ev["regime"] = cand.regime
                    ev["risk_amount_currency"] = cand.risk_amount_currency
                    ev["risk_reward"] = cand.risk_reward
                    counts["analyzed"] += 1
                    if ev["passed"]:
                        counts["qualified"] += 1
                        cand.hunter_status = "HUNTER_QUALIFIED"
                    elif ev["decision"] == "ABSTAIN":
                        counts["abstained"] += 1
                        cand.hunter_status = "HUNTER_ABSTAINED"
                    else:
                        counts["rejected"] += 1
                        cand.hunter_status = "HUNTER_REJECTED"
                    cand.hunter_evaluation = ev
                    evals.append(ev)

                    if not ev["passed"]:
                        lrn = getattr(self.services, "learning", None)
                        if lrn is not None and getattr(lrn, "shadow_tracker", None) is not None:
                            try:
                                sl_val = float(
                                    getattr(cand, "stop_loss", None)
                                    or getattr(cand, "sl", None)
                                    or 0.0
                                )
                                tp_val = float(
                                    getattr(cand, "take_profit_1", None)
                                    or getattr(cand, "tp1", None)
                                    or 0.0
                                )
                                lrn.shadow_tracker.record_rejected_candidate(
                                    candidate_id=f"{scan.scan_id}:{cid}",
                                    symbol=cand.symbol,
                                    timeframe=cand.timeframe,
                                    strategy_id=cand.selected_strategy,
                                    direction=cand.direction,
                                    entry_price=float(cand.entry_price or 0.0),
                                    hypothetical_sl=sl_val,
                                    hypothetical_tp=tp_val,
                                    regime=str(cand.regime or "UNKNOWN"),
                                    raw_probability=ev.get("raw_probability"),
                                    calibrated_probability=ev.get("calibrated_probability"),
                                    rejection_stage=ev["decision"],
                                    rejection_reason="; ".join(ev.get("gate_failures") or []),
                                    spread_points=float(cand.spread_points or 0.0),
                                )
                            except Exception:
                                pass

                    if sqlite is not None:
                        try:
                            with sqlite.transaction() as conn:
                                conn.execute(
                                    "INSERT OR IGNORE INTO hunter_candidate_evaluations (scan_id, candidate_id, symbol, decision, payload_json, evaluated_at_utc) VALUES (?, ?, ?, ?, ?, ?);",
                                    (scan.scan_id, cid, cand.symbol, ev["decision"], _json.dumps(ev, default=str), ev["evaluated_at_utc"]),
                                )
                        except Exception:
                            pass
                except Exception:
                    counts["failed"] += 1

        self.hunter_gate_evaluations = evals
        self._hunter_reconciliation = counts
        qualified = [e for e in evals if e["passed"]]
        if qualified:
            self.hunter_state = OpportunityHunterState.HIGH_CONFIDENCE_CANDIDATE_FOUND
            self.qualified_80pct_candidate = qualified[0]
            self.hunter_status_banner = (
                f"HIGH-CONFIDENCE 80%+ CANDIDATE FOUND: {qualified[0]['symbol']} {qualified[0]['direction']}"
            )
        else:
            self.hunter_state = OpportunityHunterState.HUNTING_FOR_80_PERCENT_SETUP
            self.qualified_80pct_candidate = None
            self.hunter_status_banner = "NO QUALIFYING 80%+ OPPORTUNITY — CONTINUOUSLY SEARCHING"

    def get_hunter_status(self) -> dict[str, Any]:
        from app.opportunities.hunter import compute_probability_band_cohorts
        cohort_records: list[dict[str, Any]] = []
        for s in self.tracked_signals:
            if s.outcome in ("WIN", "LOSS") and s.pnl_r_multiple is not None:
                cohort_records.append({"calibrated_probability": None, "net_r": s.pnl_r_multiple})
        raw_top = [
            c.model_dump(mode="json")
            for c in (self.latest_scan.ranked_opportunities[:5] if self.latest_scan else [])
        ]
        qual_top = [e for e in self.hunter_gate_evaluations if e.get("passed")]
        exe = getattr(self.services, "execution", None)
        fm = getattr(self.services, "fund_manager", None)
        at = getattr(self.services, "auto_trader", None)
        main_auto_on = bool(
            (fm and getattr(fm, "auto_enabled", False) and not getattr(fm, "paused", False))
            or (at and getattr(at, "config", None) and getattr(at.config, "auto_enabled", False))
        )
        mt5_ok = bool(exe and exe.mt5.health_check().get("status") == "connected")
        live_disabled = bool(
            exe
            and not exe.settings.allow_live_execution
            and exe.settings.execution_mode.value != "MT5_LIVE"
        )
        blockers: list[str] = []
        if not mt5_ok:
            blockers.append("MT5 DEMO terminal is disconnected.")
        if not live_disabled:
            blockers.append("MT5_LIVE must be disabled (MT5_DEMO only).")
        if not self.hunter_config.hunter_enabled:
            blockers.append("Opportunity Hunter is OFF.")
        if self.hunter_state.value == "PAUSED":
            blockers.append("Opportunity Hunter is PAUSED.")
        if not main_auto_on:
            blockers.append("Main Auto Trader is OFF — start Autonomous DEMO to enable execution.")
        if not self.hunter_config.auto_execute_demo:
            blockers.append("Hunter Auto-Execute DEMO is OFF.")
        return {
            "state": self.hunter_state.value,
            "status_banner": self.hunter_status_banner,
            "heartbeat_utc": self.hunter_heartbeat_utc,
            "last_scan_utc": self.last_hunter_scan_utc,
            "next_scan_utc": self.next_hunter_scan_utc,
            "config": self.hunter_config.model_dump(),
            "main_auto_active": main_auto_on,
            "effective_auto_execute": len(blockers) == 0,
            "execution_blockers": blockers,
            "reconciliation": getattr(self, "_hunter_reconciliation", {}),
            "qualified_candidate": self.qualified_80pct_candidate,
            "top_qualified_opportunities": qual_top,
            "top_raw_opportunities": raw_top,
            "gate_evaluations": self.hunter_gate_evaluations,
            "probability_bands": compute_probability_band_cohorts(cohort_records),
        }

    async def shutdown(self) -> None:
        from app.opportunities.hunter import OpportunityHunterState
        self.hunter_state = OpportunityHunterState.STOPPED
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _background_loop(self) -> None:
        from app.opportunities.hunter import OpportunityHunterState
        self.load_hunter_config()
        await asyncio.sleep(5.0)
        while self._running:
            self.hunter_heartbeat_utc = datetime.now(UTC).isoformat()
            if self.hunter_config.hunter_enabled:
                try:
                    self.hunter_state = OpportunityHunterState.SCANNING
                    await self.scan_all_markets(refresh_scanner=False)
                    self.evaluate_hunter_candidates()
                except Exception as exc:
                    logger.warning("GlobalOpportunityEngine cycle warning: %s", exc)
                    self.hunter_state = OpportunityHunterState.WAITING_FOR_SETUP
            else:
                self.hunter_state = OpportunityHunterState.PAUSED
            await asyncio.sleep(float(max(15, self.hunter_config.scan_interval_sec)))
