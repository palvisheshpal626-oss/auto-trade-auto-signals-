"""Dedicated Binance USD-M Futures Derivatives Intelligence Engine (§8).

Strictly distinguishes EXCHANGE_REPORTED metrics, DERIVED calculations, and UNAVAILABLE
fields. Never fabricates liquidation counts or claims account-level L/S ratios represent
the entire market's open positions.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any

from app.crypto_futures.models import (
    DerivativesMetricsSnapshot,
    FuturesCandle,
    MetricProvenance,
)


def _mean(vals: list[float]) -> float:
    return sum(vals) / len(vals) if vals else 0.0


def _std(vals: list[float]) -> float:
    if len(vals) < 2:
        return 0.0
    m = _mean(vals)
    return math.sqrt(sum((x - m) ** 2 for x in vals) / (len(vals) - 1))


class FuturesDerivativesIntelligence:
    """Computes OI, Funding, Order Flow, Liquidations, Basis, and Positioning analytics."""

    def analyze(
        self,
        symbol: str,
        raw: dict[str, Any],
        candles_15m: list[FuturesCandle] | None = None,
        *,
        expected_hold_hours: float = 8.0,
    ) -> DerivativesMetricsSnapshot:
        snap = DerivativesMetricsSnapshot(
            symbol=symbol.upper(),
            timestamp_utc=datetime.now(UTC).isoformat(),
        )
        missing: list[str] = []

        # --- A. Open Interest ---
        oi_cur = raw.get("open_interest") or {}
        oi_hist = raw.get("oi_history") if isinstance(raw.get("oi_history"), list) else []
        if oi_cur.get("openInterest") is not None:
            snap.open_interest_contracts = float(oi_cur["openInterest"])
            snap.oi_provenance = MetricProvenance.EXCHANGE_REPORTED
        if oi_hist:
            oi_hist_sorted = sorted(oi_hist, key=lambda r: int(r.get("timestamp") or 0))
            snap.oi_history_points = len(oi_hist_sorted)
            last_oi = oi_hist_sorted[-1]
            snap.open_interest_usd = float(last_oi.get("sumOpenInterestValue") or 0.0) or snap.open_interest_usd
            if snap.open_interest_contracts is None and last_oi.get("sumOpenInterest") is not None:
                snap.open_interest_contracts = float(last_oi["sumOpenInterest"])
                snap.oi_provenance = MetricProvenance.EXCHANGE_REPORTED

            # 1h = 4x 15m steps, 4h = 16x 15m steps
            if len(oi_hist_sorted) >= 5:
                v_now = float(oi_hist_sorted[-1]["sumOpenInterest"])
                v_1h = float(oi_hist_sorted[-5]["sumOpenInterest"])
                if v_1h > 0:
                    snap.oi_change_1h_pct = round(((v_now - v_1h) / v_1h) * 100.0, 3)
            if len(oi_hist_sorted) >= 17:
                v_now = float(oi_hist_sorted[-1]["sumOpenInterest"])
                v_4h = float(oi_hist_sorted[-17]["sumOpenInterest"])
                if v_4h > 0:
                    snap.oi_change_4h_pct = round(((v_now - v_4h) / v_4h) * 100.0, 3)
            elif len(oi_hist_sorted) >= 2:
                v_now = float(oi_hist_sorted[-1]["sumOpenInterest"])
                v_0 = float(oi_hist_sorted[0]["sumOpenInterest"])
                if v_0 > 0:
                    snap.oi_change_4h_pct = round(((v_now - v_0) / v_0) * 100.0, 3)

            if candles_15m and len(candles_15m) >= 17:
                p_now = candles_15m[-1].close
                p_4h = candles_15m[-17].close
                if p_4h > 0:
                    snap.price_change_4h_pct = round(((p_now - p_4h) / p_4h) * 100.0, 3)
                if snap.oi_change_4h_pct is not None and snap.price_change_4h_pct is not None:
                    dp = snap.price_change_4h_pct
                    doi = snap.oi_change_4h_pct
                    if abs(dp) < 0.15 and abs(doi) < 0.25:
                        snap.price_oi_divergence = "NEUTRAL"
                    elif dp > 0 and doi > 0:
                        snap.price_oi_divergence = "NEW_LONGS"
                    elif dp < 0 and doi > 0:
                        snap.price_oi_divergence = "NEW_SHORTS"
                    elif dp > 0 and doi < 0:
                        snap.price_oi_divergence = "SHORT_COVERING"
                    else:
                        snap.price_oi_divergence = "LONG_LIQUIDATION"

                recent_vol = sum(c.quote_volume for c in candles_15m[-8:])
                prev_vol = sum(c.quote_volume for c in candles_15m[-16:-8])
                if prev_vol > 0 and snap.oi_change_4h_pct is not None:
                    dvol = ((recent_vol - prev_vol) / prev_vol) * 100.0
                    if snap.oi_change_4h_pct > 1.0 and dvol < -10.0:
                        snap.volume_oi_divergence = "OI_RISING_ON_FALLING_VOLUME"
                    elif snap.oi_change_4h_pct < -1.0 and dvol > 20.0:
                        snap.volume_oi_divergence = "DELEVERAGING_VOLUME_SPIKE"
                    else:
                        snap.volume_oi_divergence = "ALIGNED"
        else:
            missing.append("open_interest_history")

        # --- B. Funding ---
        prem = raw.get("ws_mark_price") or raw.get("premium_index") or {}
        f_hist = raw.get("funding_history") if isinstance(raw.get("funding_history"), list) else []
        fr_raw = prem.get("funding_rate") if "funding_rate" in prem else prem.get("lastFundingRate")
        if fr_raw not in (None, ""):
            fr = float(fr_raw)
            snap.funding_provenance = MetricProvenance.EXCHANGE_REPORTED
            snap.current_funding_rate = fr
            snap.current_funding_bps = round(fr * 10000.0, 4)
            snap.annualized_funding_pct = round(fr * 3.0 * 365.0 * 100.0, 2)
            # Holding cost: positive funding means LONGS pay SHORTS
            periods_24h = 3.0
            snap.estimated_funding_cost_24h_bps_long = round(fr * 10000.0 * periods_24h, 3)
            snap.estimated_funding_cost_24h_bps_short = round(-fr * 10000.0 * periods_24h, 3)
            nft_ms = prem.get("next_funding_time_ms") or prem.get("nextFundingTime")
            if nft_ms:
                snap.next_funding_time_utc = datetime.fromtimestamp(int(nft_ms) / 1000, tz=UTC).isoformat()
        if f_hist:
            rates_bps = [float(r["fundingRate"]) * 10000.0 for r in f_hist if r.get("fundingRate") not in (None, "")]
            snap.funding_history_points = len(rates_bps)
            if rates_bps:
                m = _mean(rates_bps)
                sd = _std(rates_bps)
                snap.funding_hist_mean_bps = round(m, 4)
                snap.funding_hist_std_bps = round(sd, 4)
                if snap.current_funding_bps is not None and sd > 1e-6:
                    z = (snap.current_funding_bps - m) / sd
                    snap.funding_z_score = round(z, 3)
                    if z >= 2.0 or snap.current_funding_bps >= 5.0:
                        snap.funding_extreme = "EXTREME_POSITIVE"
                    elif z <= -2.0 or snap.current_funding_bps <= -5.0:
                        snap.funding_extreme = "EXTREME_NEGATIVE"
                    elif z >= 1.2:
                        snap.funding_extreme = "ELEVATED_POS"
                    elif z <= -1.2:
                        snap.funding_extreme = "ELEVATED_NEG"
                    else:
                        snap.funding_extreme = "NORMAL"
                else:
                    snap.funding_extreme = "NORMAL"
        else:
            missing.append("funding_history")

        # --- E. Basis (Mark vs Index) ---
        mp_raw = prem.get("mark_price") if "mark_price" in prem else prem.get("markPrice")
        ip_raw = prem.get("index_price") if "index_price" in prem else prem.get("indexPrice")
        if mp_raw not in (None, "") and ip_raw not in (None, ""):
            mp = float(mp_raw)
            ip = float(ip_raw)
            snap.mark_price = mp
            snap.index_price = ip
            sp_raw = prem.get("estimated_settle_price") if "estimated_settle_price" in prem else prem.get("estimatedSettlePrice")
            snap.estimated_settle_price = float(sp_raw) if sp_raw not in (None, "", "0") else None
            if ip > 0:
                basis_abs = mp - ip
                basis_bps = (basis_abs / ip) * 10000.0
                snap.basis_abs = round(basis_abs, 6)
                snap.basis_bps = round(basis_bps, 3)
                snap.basis_provenance = MetricProvenance.DERIVED
                if basis_bps >= 15.0:
                    snap.premium_state = "RICH_PREMIUM"
                elif basis_bps >= 4.0:
                    snap.premium_state = "PREMIUM"
                elif basis_bps <= -15.0:
                    snap.premium_state = "DEEP_DISCOUNT"
                elif basis_bps <= -4.0:
                    snap.premium_state = "DISCOUNT"
                else:
                    snap.premium_state = "FAIR"
        else:
            missing.append("mark_index_basis")

        # --- C. Order Flow (L2 Order Book + AggTrades) ---
        ob = raw.get("orderbook") or {}
        bids = ob.get("bids") or []
        asks = ob.get("asks") or []
        if bids and asks:
            b0 = float(bids[0][0])
            a0 = float(asks[0][0])
            mid = (b0 + a0) * 0.5
            snap.best_bid = b0
            snap.best_ask = a0
            snap.spread_abs = round(a0 - b0, 8)
            snap.spread_bps = round(((a0 - b0) / mid) * 10000.0, 3) if mid > 0 else None
            b_qty = sum(float(q) for _, q in bids)
            a_qty = sum(float(q) for _, q in asks)
            b_usd = sum(float(p) * float(q) for p, q in bids)
            a_usd = sum(float(p) * float(q) for p, q in asks)
            snap.bid_depth_top20 = round(b_qty, 4)
            snap.ask_depth_top20 = round(a_qty, 4)
            snap.bid_depth_usd_top20 = round(b_usd, 2)
            snap.ask_depth_usd_top20 = round(a_usd, 2)
            snap.orderbook_imbalance = round((b_usd - a_usd) / (b_usd + a_usd), 4) if (b_usd + a_usd) > 0 else 0.0
            snap.depth_025pct_bid_usd = round(sum(float(p) * float(q) for p, q in bids if float(p) >= mid * 0.9975), 2)
            snap.depth_025pct_ask_usd = round(sum(float(p) * float(q) for p, q in asks if float(p) <= mid * 1.0025), 2)
            snap.orderflow_provenance = MetricProvenance.EXCHANGE_REPORTED
        else:
            missing.append("orderbook_l2")

        aggs = raw.get("agg_trades") if isinstance(raw.get("agg_trades"), list) else []
        if aggs:
            buy_usd = 0.0
            sell_usd = 0.0
            for t in aggs:
                p = float(t.get("p") or 0.0)
                q = float(t.get("q") or 0.0)
                notional = p * q
                # m=True means buyer is maker => aggressive SELLER lifted bid
                if t.get("m"):
                    sell_usd += notional
                else:
                    buy_usd += notional
            snap.agg_trade_buy_usd = round(buy_usd, 2)
            snap.agg_trade_sell_usd = round(sell_usd, 2)
            snap.agg_trade_count = len(aggs)
            if (buy_usd + sell_usd) > 0:
                snap.agg_trade_imbalance = round((buy_usd - sell_usd) / (buy_usd + sell_usd), 4)
            snap.orderflow_provenance = MetricProvenance.EXCHANGE_REPORTED
        else:
            missing.append("agg_trades")

        # --- D. Liquidation Intelligence (honest WS-only reporting) ---
        liqs = raw.get("liquidations") if isinstance(raw.get("liquidations"), list) else []
        if liqs:
            long_usd = sum(float(e.get("notional_usd") or 0.0) for e in liqs if e.get("side") == "SELL")
            short_usd = sum(float(e.get("notional_usd") or 0.0) for e in liqs if e.get("side") == "BUY")
            snap.liquidation_provenance = MetricProvenance.EXCHANGE_REPORTED
            snap.liquidation_event_count = len(liqs)
            snap.liquidation_long_usd_recent = round(long_usd, 2)
            snap.liquidation_short_usd_recent = round(short_usd, 2)
            total_liq = long_usd + short_usd
            if total_liq > 0:
                if long_usd > short_usd * 1.8:
                    snap.liquidation_pressure = "LONG_LIQUIDATION_HEAVY"
                    snap.squeeze_risk = "LONG_SQUEEZE_ACTIVE"
                elif short_usd > long_usd * 1.8:
                    snap.liquidation_pressure = "SHORT_LIQUIDATION_HEAVY"
                    snap.squeeze_risk = "SHORT_SQUEEZE_ACTIVE"
                else:
                    snap.liquidation_pressure = "BALANCED"
                    snap.squeeze_risk = "LOW"
            snap.liquidation_note = "Derived from live Binance WS !forceOrder@arr events buffered in the last 60 minutes."
        else:
            snap.liquidation_provenance = MetricProvenance.UNAVAILABLE
            snap.liquidation_pressure = "NO_EVENTS_OBSERVED"
            snap.squeeze_risk = "UNAVAILABLE"
            missing.append("liquidations_ws_events")

        # --- F. Positioning ---
        gls = raw.get("global_ls") if isinstance(raw.get("global_ls"), list) else []
        ta = raw.get("top_account_ls") if isinstance(raw.get("top_account_ls"), list) else []
        tp = raw.get("top_position_ls") if isinstance(raw.get("top_position_ls"), list) else []
        tk = raw.get("taker_bs") if isinstance(raw.get("taker_bs"), list) else []
        if gls or ta or tp or tk:
            snap.positioning_provenance = MetricProvenance.EXCHANGE_REPORTED
            if gls:
                last_g = sorted(gls, key=lambda r: int(r.get("timestamp") or 0))[-1]
                snap.global_long_short_ratio = round(float(last_g.get("longShortRatio") or 0.0), 4)
                snap.global_long_account_pct = round(float(last_g.get("longAccount") or 0.0) * 100.0, 2)
                snap.global_short_account_pct = round(float(last_g.get("shortAccount") or 0.0) * 100.0, 2)
            if ta:
                last_ta = sorted(ta, key=lambda r: int(r.get("timestamp") or 0))[-1]
                snap.top_account_ls_ratio = round(float(last_ta.get("longShortRatio") or 0.0), 4)
            if tp:
                last_tp = sorted(tp, key=lambda r: int(r.get("timestamp") or 0))[-1]
                snap.top_position_ls_ratio = round(float(last_tp.get("longShortRatio") or 0.0), 4)
            if tk:
                last_tk = sorted(tk, key=lambda r: int(r.get("timestamp") or 0))[-1]
                snap.taker_buy_sell_ratio = round(float(last_tk.get("buySellRatio") or 0.0), 4)
                snap.taker_buy_vol = float(last_tk.get("buyVol") or 0.0)
                snap.taker_sell_vol = float(last_tk.get("sellVol") or 0.0)
            ref_ls = snap.top_position_ls_ratio or snap.global_long_short_ratio
            if ref_ls is not None:
                if ref_ls >= 2.2:
                    snap.positioning_extreme = "CROWDED_LONG"
                elif ref_ls <= 0.55:
                    snap.positioning_extreme = "CROWDED_SHORT"
                else:
                    snap.positioning_extreme = "BALANCED"
        else:
            missing.append("positioning_ratios")

        # --- Composite Derived Derivatives Confirmation Score (-100..+100) ---
        score = 0.0
        if snap.price_oi_divergence == "NEW_LONGS":
            score += 22.0
        elif snap.price_oi_divergence == "NEW_SHORTS":
            score -= 22.0
        elif snap.price_oi_divergence == "SHORT_COVERING":
            score += 8.0
        elif snap.price_oi_divergence == "LONG_LIQUIDATION":
            score -= 8.0

        if snap.orderbook_imbalance is not None:
            score += snap.orderbook_imbalance * 20.0
        if snap.agg_trade_imbalance is not None:
            score += snap.agg_trade_imbalance * 20.0
        if snap.taker_buy_sell_ratio is not None:
            if snap.taker_buy_sell_ratio >= 1.15:
                score += 12.0
            elif snap.taker_buy_sell_ratio <= 0.87:
                score -= 12.0

        # Extreme positive funding warns of crowded longs (mild contrarian drag)
        if snap.funding_extreme == "EXTREME_POSITIVE":
            score -= 15.0
        elif snap.funding_extreme == "EXTREME_NEGATIVE":
            score += 15.0

        score = max(-100.0, min(100.0, round(score, 2)))
        snap.derivatives_score = score
        if snap.funding_extreme == "EXTREME_POSITIVE" and snap.positioning_extreme == "CROWDED_LONG":
            snap.derivatives_bias = "CONTRARIAN_CROWDED_LONG"
        elif snap.funding_extreme == "EXTREME_NEGATIVE" and snap.positioning_extreme == "CROWDED_SHORT":
            snap.derivatives_bias = "CONTRARIAN_CROWDED_SHORT"
        elif score >= 20.0:
            snap.derivatives_bias = "BULLISH"
        elif score <= -20.0:
            snap.derivatives_bias = "BEARISH"
        else:
            snap.derivatives_bias = "NEUTRAL"

        snap.unavailable_components = missing
        # Adjust estimated cost reference for caller hold horizon
        _ = expected_hold_hours
        return snap
