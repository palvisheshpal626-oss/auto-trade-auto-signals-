"""Phase 05 — Unified Causal Order Flow, Volume, Microstructure & Derivatives Engine.

Strict guarantees:
- Exact Binance USD-M Futures semantics:
  - aggTrade `m` (buyer_is_maker): `m=True` -> aggressor `SELL`, `m=False` -> aggressor `BUY`.
  - forceOrder liquidation `S`: `SELL` -> `LONG` position liquidated; `BUY` -> `SHORT` liquidated.
- Rejects crossed or empty order books (`best_bid >= best_ask`).
- Explicitly distinguishes `REAL_EXECUTED_TRADES` vs `APPROXIMATE_OHLCV_PROFILE`.
- Explicitly labels OI/absorption/liquidations as cautious inferred/sampled observations.
- Safety locks preserved: `is_win_probability = False`, `execution_allowed = False`.
"""
from __future__ import annotations

from typing import Any

import numpy as np

ORDERFLOW_VERSION = "cf-orderflow-v5.0.0"


def normalize_binance_agg_trade(raw: dict[str, Any], symbol: str, *, received_ms: int | None = None) -> dict[str, Any]:
    """Normalize a Binance USD-M Futures aggTrade payload with exact aggressor side."""
    price = float(raw["p"])
    qty = float(raw["q"])
    buyer_is_maker = bool(raw["m"])
    # Official Binance semantics: if buyer is maker, the taker (aggressor) is SELL.
    aggressor_side = "SELL" if buyer_is_maker else "BUY"
    ts_ms = int(raw["T"])
    return {
        "provider": "binance_futures_public",
        "symbol": symbol.upper(),
        "agg_trade_id": int(raw["a"]),
        "event_time_ms": ts_ms,
        "received_ms": int(received_ms if received_ms is not None else ts_ms),
        "price": price,
        "quantity": qty,
        "quote_notional": round(price * qty, 4),
        "buyer_is_maker": buyer_is_maker,
        "aggressor_side": aggressor_side,
        "schema_version": ORDERFLOW_VERSION,
    }


def map_liquidation_side(order_side: str) -> str:
    """Map Binance forced-order side to the liquidated position side."""
    s = (order_side or "").upper()
    if s == "SELL":
        return "LONG_LIQUIDATED"
    if s == "BUY":
        return "SHORT_LIQUIDATED"
    return "UNKNOWN"


def compute_orderbook_metrics(
    bids: list[list[Any]],
    asks: list[list[Any]],
    *,
    bands_bps: tuple[float, ...] = (5.0, 10.0, 25.0, 50.0, 100.0),
) -> dict[str, Any]:
    """Compute spread, microprice, and multi-band depth imbalance (rejects crossed books)."""
    clean_bids = sorted([(float(p), float(q)) for p, q in bids if float(q) > 0], key=lambda x: -x[0])
    clean_asks = sorted([(float(p), float(q)) for p, q in asks if float(q) > 0], key=lambda x: x[0])
    if not clean_bids or not clean_asks:
        return {"status": "INVALID_EMPTY_BOOK", "valid": False}

    bb_p, bb_q = clean_bids[0]
    ba_p, ba_q = clean_asks[0]
    if bb_p <= 0 or ba_p <= 0 or bb_p >= ba_p:
        return {"status": "INVALID_CROSSED_BOOK", "valid": False, "best_bid": bb_p, "best_ask": ba_p}

    mid = 0.5 * (bb_p + ba_p)
    abs_spread = ba_p - bb_p
    spread_bps = (abs_spread / mid) * 10_000.0
    microprice = (ba_p * bb_q + bb_p * ba_q) / max(bb_q + ba_q, 1e-12)
    touch_imb = (bb_q - ba_q) / max(bb_q + ba_q, 1e-12)

    bands: dict[str, dict[str, float]] = {}
    for bps in bands_bps:
        lo_p = mid * (1.0 - bps / 10_000.0)
        hi_p = mid * (1.0 + bps / 10_000.0)
        b_not = sum(p * q for p, q in clean_bids if p >= lo_p)
        a_not = sum(p * q for p, q in clean_asks if p <= hi_p)
        tot = b_not + a_not
        imb = (b_not - a_not) / tot if tot > 0 else 0.0
        bands[f"{int(bps)}bps"] = {
            "bid_notional": round(b_not, 2),
            "ask_notional": round(a_not, 2),
            "imbalance": round(imb, 4),
        }

    return {
        "status": "VALID",
        "valid": True,
        "best_bid": bb_p,
        "best_ask": ba_p,
        "mid_price": round(mid, 8),
        "abs_spread": round(abs_spread, 8),
        "spread_bps": round(spread_bps, 3),
        "microprice": round(microprice, 8),
        "microprice_dev_bps": round((microprice - mid) / mid * 10_000.0, 3),
        "touch_imbalance": round(touch_imb, 4),
        "depth_bands": bands,
    }


def compute_trade_flow_metrics(trades: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute aggressive buy/sell volume, delta, CVD, large trades & absorption hypothesis."""
    if not trades:
        return {"status": "DATA_UNAVAILABLE", "trade_count": 0}
    ordered = sorted(trades, key=lambda t: (int(t["event_time_ms"]), int(t.get("agg_trade_id", 0))))
    buy_qty = sell_qty = buy_not = sell_not = 0.0
    cvd = 0.0
    cvd_series: list[float] = []
    notionals: list[float] = []
    for t in ordered:
        q = float(t["quantity"])
        n_usd = float(t["quote_notional"])
        notionals.append(n_usd)
        if t["aggressor_side"] == "BUY":
            buy_qty += q
            buy_not += n_usd
            cvd += q
        else:
            sell_qty += q
            sell_not += n_usd
            cvd -= q
        cvd_series.append(cvd)

    tot_qty = buy_qty + sell_qty
    tot_not = buy_not + sell_not
    delta_qty = buy_qty - sell_qty
    delta_not = buy_not - sell_not
    p95 = float(np.percentile(notionals, 95)) if len(notionals) >= 20 else max(notionals)
    large_buy = sum(1 for t in ordered if t["quote_notional"] >= p95 and t["aggressor_side"] == "BUY")
    large_sell = sum(1 for t in ordered if t["quote_notional"] >= p95 and t["aggressor_side"] == "SELL")

    p0 = float(ordered[0]["price"])
    p1 = float(ordered[-1]["price"])
    ret_bps = ((p1 - p0) / max(p0, 1e-12)) * 10_000.0
    delta_pct = (delta_not / max(tot_not, 1e-12)) * 100.0
    if delta_pct <= -20.0 and ret_bps >= -2.0:
        absorption = "POTENTIAL_BUY_ABSORPTION"
    elif delta_pct >= 20.0 and ret_bps <= 2.0:
        absorption = "POTENTIAL_SELL_ABSORPTION"
    else:
        absorption = "NONE_OBSERVED"

    return {
        "status": "OK",
        "source": "REAL_EXECUTED_TRADES",
        "trade_count": len(ordered),
        "buy_qty": round(buy_qty, 6),
        "sell_qty": round(sell_qty, 6),
        "buy_notional": round(buy_not, 2),
        "sell_notional": round(sell_not, 2),
        "buy_pct": round(buy_not / max(tot_not, 1e-12) * 100.0, 2),
        "sell_pct": round(sell_not / max(tot_not, 1e-12) * 100.0, 2),
        "delta_qty": round(delta_qty, 6),
        "delta_notional": round(delta_not, 2),
        "delta_pct": round(delta_pct, 2),
        "cvd_end_qty": round(cvd, 6),
        "price_return_bps": round(ret_bps, 2),
        "p95_notional_threshold": round(p95, 2),
        "large_buy_count": large_buy,
        "large_sell_count": large_sell,
        "absorption_hypothesis": absorption,
    }


def compute_volume_profile(
    prices: list[float],
    volumes: list[float],
    *,
    num_bins: int = 24,
    value_area_pct: float = 0.70,
    source_label: str = "REAL_EXECUTED_TRADES",
) -> dict[str, Any]:
    """Compute POC, VAH, VAL with configurable value-area percentage (default 70%)."""
    if not prices or not volumes or len(prices) != len(volumes):
        return {"status": "DATA_UNAVAILABLE", "source": source_label}
    p_arr = np.asarray(prices, dtype=np.float64)
    v_arr = np.asarray(volumes, dtype=np.float64)
    p_min, p_max = float(np.min(p_arr)), float(np.max(p_arr))
    if p_max <= p_min or float(np.sum(v_arr)) <= 0:
        return {"status": "FLAT_OR_ZERO_VOLUME", "source": source_label, "poc": round(p_min, 8)}

    edges = np.linspace(p_min, p_max, max(4, int(num_bins)) + 1)
    hist, _ = np.histogram(p_arr, bins=edges, weights=v_arr)
    centers = 0.5 * (edges[:-1] + edges[1:])
    poc_idx = int(np.argmax(hist))
    tot_v = float(np.sum(hist))
    target_v = tot_v * float(value_area_pct)
    lo_i = hi_i = poc_idx
    acc = float(hist[poc_idx])
    while acc < target_v and (lo_i > 0 or hi_i < len(hist) - 1):
        lv = float(hist[lo_i - 1]) if lo_i > 0 else -1.0
        rv = float(hist[hi_i + 1]) if hi_i < len(hist) - 1 else -1.0
        if rv >= lv and hi_i < len(hist) - 1:
            hi_i += 1
            acc += rv
        elif lo_i > 0:
            lo_i -= 1
            acc += lv
        else:
            break
    return {
        "status": "OK",
        "source": source_label,
        "poc": round(float(centers[poc_idx]), 8),
        "val": round(float(edges[lo_i]), 8),
        "vah": round(float(edges[hi_i + 1]), 8),
        "value_area_pct_actual": round(acc / tot_v * 100.0, 2),
        "total_volume": round(tot_v, 4),
    }


def classify_price_oi_matrix(price_change_pct: float, oi_change_pct: float) -> str:
    """Cautious Price x OI hypothesis matrix (never claims single-side OI initiation)."""
    if price_change_pct > 0 and oi_change_pct > 0:
        return "PRICE_UP_OI_UP_PARTICIPATION_RISING"
    if price_change_pct > 0 and oi_change_pct < 0:
        return "PRICE_UP_OI_DOWN_POSSIBLE_SHORT_COVERING"
    if price_change_pct < 0 and oi_change_pct > 0:
        return "PRICE_DOWN_OI_UP_PARTICIPATION_RISING"
    if price_change_pct < 0 and oi_change_pct < 0:
        return "PRICE_DOWN_OI_DOWN_POSSIBLE_DELEVERAGING"
    return "NEUTRAL_FLAT"


def compute_mark_index_basis_bps(mark_price: float, index_price: float) -> float:
    """Basis = (mark - index) / index in basis points."""
    if index_price <= 0:
        return 0.0
    return round((mark_price - index_price) / index_price * 10_000.0, 3)


def summarize_orderflow_state(
    *,
    symbol: str,
    trades: list[dict[str, Any]],
    bids: list[list[Any]],
    asks: list[list[Any]],
    mark_price: float | None = None,
    index_price: float | None = None,
    funding_rate: float | None = None,
    open_interest: float | None = None,
) -> dict[str, Any]:
    """Produce a single causal order-flow + microstructure + derivatives snapshot."""
    ob = compute_orderbook_metrics(bids, asks)
    tf = compute_trade_flow_metrics(trades)
    vp = compute_volume_profile(
        [t["price"] for t in trades],
        [t["quantity"] for t in trades],
        source_label="REAL_EXECUTED_TRADES",
    ) if trades else {"status": "DATA_UNAVAILABLE"}
    basis_bps = compute_mark_index_basis_bps(mark_price, index_price) if (mark_price and index_price) else None

    if tf.get("status") == "OK":
        dp = float(tf["delta_pct"])
        flow_state = "BUYING_PRESSURE" if dp >= 10.0 else ("SELLING_PRESSURE" if dp <= -10.0 else "BALANCED_FLOW")
    else:
        flow_state = "DATA_UNAVAILABLE"

    return {
        "version": ORDERFLOW_VERSION,
        "symbol": symbol.upper(),
        "order_flow_state": flow_state,
        "orderbook": ob,
        "trade_flow": tf,
        "volume_profile": vp,
        "derivatives": {
            "mark_price": mark_price,
            "index_price": index_price,
            "basis_bps": basis_bps,
            "funding_rate": funding_rate,
            "funding_bps": round(funding_rate * 10_000.0, 4) if funding_rate is not None else None,
            "open_interest": open_interest,
            "sampled_liquidation_note": "Public forceOrder streams may be sampled/incomplete.",
        },
        "is_win_probability": False,
        "execution_allowed": False,
    }
